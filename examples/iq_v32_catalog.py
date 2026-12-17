"""Compact append-only catalogs for the single-pass producer."""
from collections import Counter
from itertools import groupby
from pathlib import Path
import tempfile

import numpy as np

from iq_burst_filter import THRESHOLDS, coincidences

CHUNK = 32768
EPISODE = [(name, "<f8" if name == "peak_v" else "<i8")
           for name in "segment mode cut start stop peak peak_v".split()]
MATCHED = [(name, "<i8" if i < 3 else "<f8") for i, name in enumerate(
    "segment mode peak snr amplitude_real_v amplitude_imag_v phase_rad residual".split())]


class Rows:
    """Fixed-width rows buffered in bounded chunks and mapped for random access."""

    def __init__(self, directory, dtype):
        self.file = tempfile.NamedTemporaryFile(dir=directory, prefix="catalog-", delete=False)
        self.dtype = np.dtype(dtype)
        self.pending = []
        self.count = 0

    def append(self, row):
        self.pending.append(row)
        self.count += 1
        if len(self.pending) == CHUNK:
            self.flush()

    def extend(self, rows):
        for row in rows:
            self.append(row)

    def append_array(self, array):
        self.flush()
        self.file.seek(0, 2)
        np.asarray(array, dtype=self.dtype).tofile(self.file)
        self.count += len(array)

    def flush(self):
        if self.pending:
            self.file.seek(0, 2)
            np.asarray(self.pending, dtype=self.dtype).tofile(self.file)
            self.pending.clear()

    def array(self):
        self.flush()
        if not self.count:
            return np.empty(0, dtype=self.dtype)
        return np.memmap(self.file, dtype=self.dtype, mode="r", shape=(self.count,))

    def __len__(self):
        return self.count

    def __iter__(self):
        array = self.array()
        for start in range(0, len(array), CHUNK):
            yield from array[start:start+CHUNK].tolist()

    def close(self):
        self.file.close()
        Path(self.file.name).unlink(missing_ok=True)


class EpisodeRows:
    def __init__(self, directory, mode):
        self.rows = Rows(directory, EPISODE)
        self.mode = mode

    def append(self, row):
        self.rows.append((row[0], self.mode, *row[1:]))


def ints(width):
    return [(f"c{i}", "<i8") for i in range(width)]


def matrix(array, width):
    return array.view("<i8").reshape(-1, width)


def order(rows):
    return np.lexsort(tuple(rows[:, i] for i in reversed(range(rows.shape[1]))))


def stream(times, ids):
    ranked = np.lexsort((ids, times))
    return np.column_stack((times[ranked], ids[ranked]))


def shift(streams, start, stop, epoch, offset):
    result = []
    for mode, source in enumerate(streams):
        times, ids = source.T
        base = start + (times-start)//epoch*epoch
        span = np.minimum(epoch, stop-base)
        times = base + (times-base+offset*mode**2) % span
        result.append(np.column_stack((times, ids))[np.argsort(times)])
    return result


def association(directory, episodes, matched, bounds, fs, width):
    threshold = episodes.array()
    hits = matched.array()
    ids = np.flatnonzero(threshold["cut"] == 3)
    tags = np.empty((len(ids)+len(hits), 5), dtype=np.int64)
    for i, field in enumerate(("segment", "mode", "peak")):
        tags[:len(ids), i] = threshold[field][ids]
        tags[len(ids):, i] = hits[field]
    tags[:len(ids), 3] = 0
    tags[:len(ids), 4] = ids
    tags[len(ids):, 3] = 1
    tags[len(ids):, 4] = np.arange(len(hits))
    tags = tags[order(tags)]
    rows, background, cross = Rows(directory, ints(5)), [], Rows(directory, ints(5))
    methods = tags[:, 3]
    for segment, (start, stop) in bounds.items():
        first, last = np.searchsorted(tags[:, 0], [segment, segment+1])
        segment_tags = tags[first:last]
        streams = []
        for mode in range(3):
            local = np.flatnonzero(segment_tags[:, 1] == mode)
            streams.append(stream(segment_tags[local, 2], local+first))
        rows.extend((segment, a, b, c, span) for a,b,c,span in coincidences(streams, width))
        if not len(segment_tags):
            continue
        for trial in range(1, 9):
            counts = np.zeros((2, 3), dtype=np.int64)
            for a,b,c,_ in coincidences(shift(streams, start, stop, round(fs*.05),
                                               max(2*width+1, round(fs*.000137))*trial), width):
                method = methods[a]
                if methods[b] != method or (c >= 0 and methods[c] != method):
                    method = 2
                counts[int(c >= 0), method] += 1
            background.extend((segment, trial, i+2, j, count)
                              for i, line in enumerate(counts) for j, count in enumerate(line))
        for mode, records in enumerate(streams):
            times, indices = records.T
            lower = methods[indices] == 0
            peaks, peak_ids = times[lower], indices[lower]
            for t, j in zip(times[~lower], indices[~lower]):
                lo, hi = np.searchsorted(peaks, [t-width, t+width+1])
                cross.extend((segment, mode, i, j, t-u) for u,i in zip(peaks[lo:hi], peak_ids[lo:hi]))
    return tags, rows, background, cross


def direct_cross_method(directory, episodes, matched, width):
    """Return direct references between retained primary catalogs only."""
    threshold = episodes.array()
    hits = matched.array()
    rows = Rows(directory, [(name, "<i8") for name in
                            ("segment", "mode", "threshold_candidate",
                             "matched_candidate", "lag_samples")])
    for mode in range(3):
        for segment in np.unique(threshold["segment"]):
            tmask = (threshold["mode"] == mode) & (threshold["segment"] == segment)
            mmask = (hits["mode"] == mode) & (hits["segment"] == segment)
            tids = np.flatnonzero(tmask)
            mids = np.flatnonzero(mmask)
            if not len(tids) or not len(mids):
                continue
            order = mids[np.argsort(hits["peak"][mids], kind="stable")]
            times = hits["peak"][order]
            for tid in tids:
                lo = np.searchsorted(times, threshold["peak"][tid] - width)
                hi = np.searchsorted(times, threshold["peak"][tid] + width, side="right")
                rows.extend((int(segment), mode, int(tid), int(order[j]),
                             int(hits["peak"][order[j]] - threshold["peak"][tid]))
                            for j in range(lo, hi))
    return rows


def primary_coincidence_aggregate(episodes, matched, fs, windows_us):
    """Aggregate primary-catalog coincidences without mixing threshold tiers.

    Threshold-threshold rows are counted independently for each configured RMS
    multiple.  ``-1`` identifies matched-involving rows, for which no RMS tier
    applies.  No individual association records are materialized.
    """
    threshold = episodes.array(); hits = matched.array(); rows = []
    thresholds = tuple(sorted(set(int(x) for x in np.unique(threshold["cut"]))))
    sources = (("threshold", threshold), ("matched", hits))
    for left_index, (left_name, left) in enumerate(sources):
        for right_name, right in sources[left_index:]:
            if left_name == "threshold" and right_name == "threshold":
                tiers = thresholds
            else:
                tiers = (-1,)
            for tier in tiers:
                left_t = left if tier < 0 or left_name != "threshold" else left[left["cut"] == tier]
                right_t = right if tier < 0 or right_name != "threshold" else right[right["cut"] == tier]
                for window_us in windows_us:
                    width = max(1, round(float(window_us) * 1e-6 * fs))
                    for mode_a in range(3):
                        for mode_b in range(mode_a + 1, 3):
                            count = 0
                            for segment in np.intersect1d(np.unique(left_t["segment"]), np.unique(right_t["segment"])):
                                la = left_t[(left_t["mode"] == mode_a) & (left_t["segment"] == segment)]
                                rb = right_t[(right_t["mode"] == mode_b) & (right_t["segment"] == segment)]
                                if len(la) and len(rb):
                                    times = np.sort(rb["peak"])
                                    count += int(sum(np.searchsorted(times, peak + width, side="right") - np.searchsorted(times, peak - width) for peak in la["peak"]))
                            rows.append((mode_a, mode_b, tier, float(window_us),
                                         0 if left_name == "threshold" else 1,
                                         0 if right_name == "threshold" else 1, count))
    return rows

def threshold_association(directory, episodes, bounds, fs, primary_us=2):
    array = episodes.array()
    parents = np.arange(len(array), dtype=np.int64)
    tuples = Rows(directory, [("segment", "<i8"), ("window", "<f8"),
                              *[(f"c{i}", "<i8") for i in range(9)]])
    clusters, background = Rows(directory, [("segment", "<i8"), ("window", "<f8"),
                                             *[(f"c{i}", "<i8") for i in range(5)]]), []
    for segment in sorted(bounds):
        ids = np.flatnonzero(array["segment"] == segment)
        if not len(ids):
            continue
        modes, cuts = array["mode"][ids], array["cut"][ids]
        streams_by_cut = {}
        for cut in THRESHOLDS:
            streams_by_cut[cut] = []
            for mode in range(3):
                selected = ids[(modes == mode) & (cuts == cut)]
                streams_by_cut[cut].append(stream(array["peak"][selected], selected))
                if cut == 3:
                    continue
                low = streams_by_cut[3][mode][:, 1]
                # Stable identity on equal starts matches the legacy (start, stop, id) sort.
                low = low[np.lexsort((low, array["stop"][low], array["start"][low]))]
                index = np.searchsorted(array["start"][low], array["start"][selected], side="right")-1
                if np.any(index < 0) or np.any(array["stop"][low[index]] < array["stop"][selected]):
                    raise ValueError("higher threshold episode lacks a 3 RMS ancestor")
                parents[selected] = low[index]
        del modes, cuts, ids
        for window in sorted({1., 2., 3., float(primary_us)}):
            width = round(window*1e-6*fs)
            start, stop = bounds[segment]
            with_rows = Rows(directory, ints(9))
            for cut, streams in streams_by_cut.items():
                for trial in range(9):
                    trial_streams = (shift(streams, start, stop, max(1, round(.05*fs)),
                                           max(2*width+1, round(.000137*fs))*trial) if trial else streams)
                    counts, excluded = Counter(), Counter()
                    for a,b,c,span,mask,inside in coincidences(trial_streams, width, annotate=True):
                        counts[mask] += 1
                        excluded[mask] += not inside
                        if not trial:
                            ids = (a,b) if c < 0 else (a,b,c)
                            low = [array["peak"][i] for i in ids]
                            low.extend(array["peak"][parents[i]] for i in ids)
                            with_rows.append((min(low), max(low), cut, a,b,c,span,mask,int(inside)))
                    background.extend((segment, window, width, cut, trial, mask,
                                       counts[mask], excluded[mask]) for mask in (3,5,6,7))
            members = matrix(with_rows.array(), 9)
            ranked = order(members)
            first = last = None
            mask = tiers = 0
            for index in range(0, len(ranked), CHUNK):
                for lo,hi,cut,a,b,c,span,mode_mask,inside in members[ranked[index:index+CHUNK]].tolist():
                    if last is None or lo > last:
                        if last is not None:
                            clusters.append((segment, window, width, first, last, mask, tiers))
                        first, last, mask, tiers = lo, hi, 0, 0
                    last = max(last, hi)
                    mask |= mode_mask
                    tiers |= 1 << THRESHOLDS.index(cut)
                    tuples.append((segment, window, width, cut, a,b,c,span,mode_mask,inside,len(clusters)))
            if last is not None:
                clusters.append((segment, window, width, first, last, mask, tiers))
            del members, ranked
            with_rows.close()
    return parents, tuples, clusters, background


def retained_intervals(directory, threshold, matched, bounds, pre, post, retention, tags, coinc):
    episodes = threshold.array()
    hits = matched.array()
    ranges = Rows(directory, ints(5))
    retain = np.zeros(len(episodes), dtype=bool)
    if "threshold-coincidences" in retention:
        pairs = matrix(coinc.array(), 5)
        for start in range(0, len(pairs), CHUNK):
            indices = pairs[start:start+CHUNK, 1:4]
            methods = tags[np.maximum(indices, 0), 3]
            keep = np.all((indices < 0) | (methods == 0), axis=1)
            ids = indices[keep].ravel()
            retain[tags[ids[ids >= 0], 4]] = True
    if "all-threshold" in retention:
        retain[:] = True
    if "high-threshold" in retention:
        retain |= episodes["cut"] >= 5
    for method, array in enumerate((episodes, hits)):
        if method and "matched" not in retention:
            continue
        for start in range(0, len(array), CHUNK):
            ids = np.arange(start, min(start+CHUNK, len(array)))
            if not method:
                ids = ids[retain[ids]]
            values = array[ids]
            for segment in np.unique(values["segment"]):
                use = values["segment"] == segment
                peak = values["peak"][use]
                hi = (peak+1 if method else values["stop"][use])
                lo = np.maximum(bounds[segment][0], peak-pre)
                hi = np.minimum(bounds[segment][1], np.maximum(hi, peak+post+1))
                batch = np.column_stack((np.full(len(lo), segment), lo, hi,
                                         np.full(len(lo), method), ids[use]))
                ranges.append_array(batch.view(ranges.dtype).reshape(-1))
    refs = [np.full(len(x), -1, dtype=np.int64) for x in (episodes, hits)]
    values = matrix(ranges.array(), 5)
    ranked = order(values)
    merged = Rows(directory, ints(3))
    previous = None
    for start in range(0, len(ranked), CHUNK):
        for seg,lo,hi,method,i in values[ranked[start:start+CHUNK]].tolist():
            if previous and previous[0] == seg and previous[2] >= lo:
                previous = seg, previous[1], max(previous[2], hi)
            else:
                if previous:
                    merged.append(previous)
                previous = seg, lo, hi
            refs[method][i] = len(merged)
    if previous:
        merged.append(previous)
    del values, ranked
    ranges.close()
    return merged, refs

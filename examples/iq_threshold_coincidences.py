"""Threshold-specific coincidence diagnostics with stable threshold row references."""
from collections import Counter
from itertools import groupby

import numpy as np

from iq_burst_filter import THRESHOLDS, coincidences


def streams_for(rows, threshold):
    return [np.array(sorted((row[5], idx) for idx, row in rows
                            if row[1] == mode and row[2] == threshold),
                     dtype=np.int64).reshape(-1, 2) for mode in range(3)]


def threshold_coincidences(episodes, bounds, fs, primary_us=2):
    """Return parent IDs, observed tuples, temporal clusters and shifted counts."""
    parents = np.arange(len(episodes), dtype=np.int64)
    tuples, clusters, background = [], [], []
    windows = sorted({1., 2., 3., float(primary_us)})
    ordered = sorted(enumerate(episodes), key=lambda item: item[1][0])
    for segment, group in groupby(ordered, key=lambda item: item[1][0]):
        rows = list(group)
        for mode in range(3):
            low = sorted((row[3], row[4], idx) for idx, row in rows
                         if row[1] == mode and row[2] == 3)
            high = [(idx, row) for idx, row in rows if row[1] == mode and row[2] > 3]
            if high:
                starts = [row[0] for row in low]
                indices = np.searchsorted(starts, [row[3] for _, row in high], side="right")-1
                for (idx, row), index in zip(high, indices):
                    if index < 0 or low[index][1] < row[4]:
                        raise ValueError("higher threshold episode lacks a 3 RMS ancestor")
                    parents[idx] = low[index][2]
        for window in windows:
            width = round(window*1e-6*fs)
            start, stop = bounds[segment]
            epoch = max(1, round(0.05*fs))
            base_shift = max(2*width+1, round(0.000137*fs))
            members = []
            for threshold in THRESHOLDS:
                streams = streams_for(rows, threshold)
                for trial in range(9):
                    shifted = streams
                    if trial:
                        shifted = []
                        for mode, stream in enumerate(streams):
                            times, ids = stream.T
                            base = start+(times-start)//epoch*epoch
                            length = np.minimum(epoch, stop-base)
                            times = base+(times-base+base_shift*trial*mode**2) % length
                            shifted.append(np.column_stack((times, ids))[np.argsort(times)])
                    found = list(coincidences(shifted, width))
                    triple_pairs = {pair for a,b,c,_ in found if c >= 0
                                    for pair in ((a,b), (a,c), (b,c))}
                    counts, excluded = Counter(), Counter()
                    for a,b,c,span in found:
                        pair = c < 0
                        mode_mask = (1 << episodes[a][1]) | (1 << episodes[b][1])
                        if not pair:
                            mode_mask |= 1 << episodes[c][1]
                        inside = pair and (a,b) in triple_pairs
                        counts[mode_mask] += 1
                        excluded[mode_mask] += not inside
                        if not trial:
                            ids = (a,b) if pair else (a,b,c)
                            peaks = [episodes[i][5] for i in ids]
                            peaks.extend(episodes[parents[i]][5] for i in ids)
                            members.append((min(peaks), max(peaks), threshold,
                                            a,b,c,span,mode_mask,int(inside)))
                    background.extend((segment, window, width, threshold, trial, mask,
                                       counts[mask], excluded[mask]) for mask in (3,5,6,7))
            first = last = None
            mask = tiers = 0
            for lo, hi, threshold, a,b,c,span,mode_mask,inside in sorted(members):
                if last is None or lo > last:
                    if last is not None:
                        clusters.append((segment, window, width, first, last, mask, tiers))
                    first, last, mask, tiers = lo, hi, 0, 0
                last = max(last, hi)
                mask |= mode_mask
                tiers |= 1 << THRESHOLDS.index(threshold)
                tuples.append((segment, window, width, threshold, a,b,c,span,mode_mask,
                               inside,len(clusters)))
            if last is not None:
                clusters.append((segment, window, width, first, last, mask, tiers))
    return parents, tuples, clusters, background

"""Compare optimized catalog and waveforms with the initial v3.2 prototype."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import uproot

from iq_root import assert_equal_datasets, load_root
from read_iq_burst_v32 import read_snippet
from reconstruct_iq_v32 import NO_SNIPPET, blocks, segment_bounds, snippets


CATALOGS = ("threshold", "matched", "tags", "coincidences", "cross_method", "accidentals")
CHANNELS = [f"ch{i}" for i in range(6)]


def same_catalog(first, second, name):
    a, b = first[name], second[name]
    fields = [field for field in a.keys() if field != "snippet"]
    if a.num_entries != b.num_entries or a.keys() != b.keys():
        raise ValueError(f"different catalog schema or row count at {name}")
    for start in range(0, a.num_entries, 131072):
        options = dict(entry_start=start, entry_stop=start+131072, library="np")
        old, new = a.arrays(fields, **options), b.arrays(fields, **options)
        for field in fields:
            if old[field].dtype != new[field].dtype or old[field].tobytes() != new[field].tobytes():
                raise ValueError(f"different science at {name}/{field}")


def same_adc(first, second, intervals):
    """Check every retained sample against the original all-candidate product."""
    old = first["snippets"].arrays(["start", "stop", "segment", "adc_offset"], library="np")
    old_row = np.searchsorted(old["start"], intervals["start"], side="right")-1
    if len(old_row) and (
        np.any(old_row < 0)
        or np.any(old["segment"][old_row] != intervals["segment"])
        or np.any(old["stop"][old_row] < intervals["stop"])
    ):
        raise ValueError("new snippet is outside the original retained interval")
    offsets = old["adc_offset"][old_row] + intervals["start"]-old["start"][old_row]
    lengths = intervals["stop"]-intervals["start"]
    source = np.concatenate([np.arange(offset, offset+length)
                             for offset, length in zip(offsets, lengths)]) if len(offsets) else np.empty(0, "i8")
    if second["adc"].num_entries != len(source):
        raise ValueError("ADC sample count differs from the merged intervals")
    destination, old_start = 0, 0
    new = second["adc"].arrays(CHANNELS, library="np")
    for chunk in first["adc"].iterate(CHANNELS, step_size=1048576, library="np"):
        old_stop = old_start+len(chunk[CHANNELS[0]])
        stop = np.searchsorted(source, old_stop)
        if stop > destination:
            indices = source[destination:stop]-old_start
            for channel in CHANNELS:
                np.testing.assert_array_equal(chunk[channel][indices], new[channel][destination:stop])
        destination, old_start = stop, old_stop
        if destination == len(source):
            break
    if destination != len(source):
        raise ValueError("original waveform tree is truncated")
    return int(destination)


def check_midas(source, root, adc, waveform):
    """Independently verify all retained words against the staged MIDAS banks."""
    starts, stops = waveform["start"], waveform["stop"]
    timing = root["timing/digitizer_events"][:]
    count = 0
    profile = dict(raw_read_s=0., decode_s=0.)
    for segment, start, raw in blocks(source, timing, dict(root["metadata"].attrs), profile):
        stop = start+raw.shape[1]
        lo = np.searchsorted(stops, start, side="right")
        hi = np.searchsorted(starts, stop)
        if lo == hi:
            continue
        offsets = waveform["adc_offset"]
        first = int(offsets[lo] + max(start, starts[lo]) - starts[lo])
        last = int(offsets[hi-1] + min(stop, stops[hi-1]) - starts[hi-1])
        data = adc.arrays(CHANNELS, entry_start=first, entry_stop=last,
                          library="np", array_cache=None)
        for row in range(lo, hi):
            if waveform["segment"][row] != segment:
                raise ValueError("snippet crosses a continuity boundary")
            a, b = max(start, starts[row]), min(stop, stops[row])
            offset = offsets[row]+a-starts[row]-first
            length = b - a
            for i, key in enumerate(CHANNELS):
                np.testing.assert_array_equal(raw[i, a-start:b-start], data[key][offset:offset+length])
            count += length
    if count != adc.num_entries:
        raise ValueError("MIDAS readback did not check all stored samples")
    return int(count)


def rows(tree, fields):
    cols = tree.arrays(fields, library="np")
    return zip(*(cols[k] for k in fields))


def check_threshold_coincidences(burst, threshold, tags, coinc, primary):
    """Compare the new primary 3 RMS tuples to the legacy threshold-only tuples."""
    data = burst["threshold_coincidences"].arrays(library="np")
    observed = Counter()
    for record in zip(*(data[k] for k in ("window_us", "rms_multiple", "first",
                                         "second", "third", "span"))):
        window, cut, a, b, c, span = record
        ids = (a, b) if c < 0 else (a, b, c)
        if any(threshold[i][2] != cut for i in ids):
            raise ValueError("coincidence row fails its threshold criterion")
        if c < 0:
            observed[(window, cut, "pair")] += 1
        else:
            observed[(window, cut, "triple")] += 1
    primary_three = (data["window_us"] == primary) & (data["rms_multiple"] == 3)
    new = Counter(zip(*(data[k][primary_three] for k in ("first", "second", "third", "span"))))
    legacy = Counter()
    for _, a, b, c, span in coinc:
        ids = (a, b) if c < 0 else (a, b, c)
        if all(tags[i][3] == 0 for i in ids):
            legacy[tuple(tags[i][4] for i in ids) + ((-1,) if c < 0 else ()) + (span,)] += 1
    if legacy != new:
        raise ValueError("new 3 RMS coincidence tuples differ from the legacy catalog")
    return {f"{window:g}/{cut}/{kind}": count for (window, cut, kind), count in observed.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("initial", "optimized"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--source", type=Path, help="independently verify words against staged MIDAS")
    parser.add_argument("--rebuilt-baseline", action="store_true",
                        help="allow provenance attributes to reflect a fresh baseline reconstruction")
    args = parser.parse_args()
    with uproot.open(args.initial) as original, uproot.open(args.optimized) as optimized:
        a, b = original["BurstV32"], optimized["BurstV32"]
        old, new = load_root(original), load_root(optimized)
        if args.rebuilt_baseline:
            if old.objects.keys() != new.objects.keys():
                raise ValueError("baseline object inventory changed")
            for path, attrs in {
                "metadata": ("fs_hz", "pairs_json", "iq_convention", "bor_settings_json", "bor_lo_json",
                             "run_number", "midas_layout"),
                "timing": ("continuity_basis", "index_reference", "utc_quality", "pps_source"),
            }.items():
                for field in attrs:
                    if old[path].attrs.get(field) != new[path].attrs.get(field):
                        raise ValueError(f"baseline metadata differs at {path}/{field}")
        elif str(original["__iq_schema__"]) != str(optimized["__iq_schema__"]):
            raise ValueError("baseline manifest changed")
        datasets = assert_equal_datasets(old, new, (p for p, obj in old.objects.items() if "dtype" in obj))
        for name in CATALOGS:
            same_catalog(a, b, name)

        schema = json.loads(str(b["schema"]))
        prior_schema = json.loads(str(a["schema"]))
        if any(schema[key] != value for key, value in prior_schema.items() if key != "waveform_source"):
            raise ValueError("original scientific provenance changed")
        noise_paths = a["noise"].classnames(recursive=True, cycle=False)
        if noise_paths != b["noise"].classnames(recursive=True, cycle=False):
            raise ValueError("noise diagnostics inventory changed")
        for name, kind in noise_paths.items():
            if kind == "TTree":
                same_catalog(a["noise"], b["noise"], name)
            elif kind == "TObjString" and str(a["noise"][name]) != str(b["noise"][name]):
                raise ValueError(f"noise model provenance changed at {name}")
        fs = schema["fs_hz"]
        bounds = segment_bounds(new["timing/digitizer_events"][:])
        threshold = list(rows(b["threshold"], ["segment", "mode", "rms_multiple",
                                              "start", "stop", "peak", "peak_v"]))
        matched = list(rows(b["matched"], ["segment", "mode", "arrival"]))
        tags = list(rows(b["tags"], ["segment", "mode", "sample", "method", "candidate"]))
        coinc = list(rows(b["coincidences"], ["segment", "first", "second", "third", "span"]))
        intervals, refs = snippets(threshold, matched, bounds, round(schema["pre_us"]*1e-6*fs),
                                   round(schema["post_us"]*1e-6*fs), schema["retention"], tags, coinc)
        for name, wanted in zip(("threshold", "matched"), refs):
            np.testing.assert_array_equal(b[name]["snippet"].array(library="np"), wanted)
        waveform = b["snippets"].arrays(library="np")
        if list(zip(waveform["segment"], waveform["start"], waveform["stop"])) != intervals:
            raise ValueError("stored snippet intervals differ from the retention plan")
        lengths = waveform["stop"]-waveform["start"]
        np.testing.assert_array_equal(waveform["adc_offset"], np.cumsum(lengths)-lengths)
        count = same_adc(a, b, waveform)
        for name in ("threshold_parents", "threshold_coincidences", "threshold_clusters", "threshold_background"):
            if name in a:
                same_catalog(a, b, name)
        levels = (check_threshold_coincidences(b, threshold, tags, coinc, schema["coincidence_us"])
                  if "threshold_coincidences" in b else None)
        direct = check_midas(args.source, new, b["adc"], waveform) if args.source else None
        assert read_snippet(optimized, NO_SNIPPET, "TM010") is None
        print(json.dumps(dict(
            baseline_datasets=datasets, catalog_rows={name: b[name].num_entries for name in CATALOGS},
            snippets=len(intervals), adc_samples=count, raw_verified_samples=direct, threshold_coincidences=levels,
            missing_threshold_snippets=refs[0].count(NO_SNIPPET),
            threshold_populations={f"{m}/{cut}": n for (m, cut), n in
                                   Counter((int(row[1]), int(row[2])) for row in threshold).items()},
            coincidence_populations={str(k): v for k, v in
                                     Counter(2 if row[3] < 0 else 3 for row in coinc).items()}),
            indent=2))


if __name__ == "__main__":
    main()

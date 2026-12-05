"""Measure dropping ADC coverage selected only by primary 3 RMS coincidences."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import uproot

from iq_root import assert_equal_datasets, load_root
from reconstruct_iq_v32 import segment_bounds
from validate_iq_v32_exact import compare_branch
from validate_iq_v32_retention import CHANNELS, check_midas


def plan(episodes, matched, bounds, pre, post, eligible):
    selections = []
    references = []
    for method, (table, peak_field, keep) in enumerate((
        (episodes, "peak", eligible), (matched, "arrival", np.ones(len(matched["arrival"]), dtype=bool))
    )):
        references.append(np.full(len(keep), -1, dtype="i8"))
        for segment, (first, last) in bounds.items():
            ids = np.flatnonzero(keep & (table["segment"] == segment))
            peak = table[peak_field][ids]
            stop = peak + 1 if method else table["stop"][ids]
            lo = np.maximum(first, peak - pre)
            hi = np.minimum(last, np.maximum(stop, peak + post + 1))
            selections.append(np.column_stack((np.full(len(ids), segment), lo, hi,
                                               np.full(len(ids), method), ids)))
    requests = np.concatenate(selections)
    order = np.lexsort((requests[:, 2], requests[:, 1], requests[:, 0]))
    requests = requests[order]
    segment, lo, hi, method, ids = requests.T
    merged = []
    offset = 0
    for value in np.unique(segment):
        use = segment == value
        starts, stops = lo[use], hi[use]
        ends = np.maximum.accumulate(stops)
        first = np.r_[True, starts[1:] > ends[:-1]]
        last = np.r_[first[1:], True]
        groups = np.cumsum(first) - 1 + offset
        methods, selected = method[use], ids[use]
        for kind, ref in enumerate(references):
            take = methods == kind
            ref[selected[take]] = groups[take]
        merged.append(np.column_stack((segment[use][first], starts[first], ends[last])))
        offset += int(first.sum())
    values = np.concatenate(merged)
    lengths = values[:, 2] - values[:, 1]
    return dict(zip(("segment", "start", "stop", "adc_offset"),
                    (*values.T, np.cumsum(lengths) - lengths))), references


def sample_count(waveform):
    return int(np.sum(waveform["stop"] - waveform["start"]))


def compressed(file):
    groups = dict(native_v31=0, burst_catalogs_and_diagnostics=0, snippet_index=0, adc=0)
    for name, kind in file.classnames(cycle=False).items():
        if kind != "TTree":
            continue
        category = {"BurstV32/adc": "adc", "BurstV32/snippets": "snippet_index"}.get(
            name, "burst_catalogs_and_diagnostics" if name.startswith("BurstV32/") else "native_v31")
        groups[category] += file[name].compressed_bytes
    return groups


def populations(burst, episodes, primary):
    cuts = episodes["rms_multiple"]
    parent = burst["threshold_parents"].arrays(library="np")
    np.testing.assert_array_equal(parent["candidate"], np.arange(len(cuts)))
    parents = parent["parent_3rms"]
    low = np.flatnonzero(cuts == 3)
    np.testing.assert_array_equal(parents[low], low)
    tiers = np.zeros(len(cuts), dtype="u1")
    for cut, bit in ((3, 1), (5, 2), (7, 4)):
        rows = np.flatnonzero(cuts == cut)
        ancestor = parents[rows]
        if (np.any(cuts[ancestor] != 3)
                or any(np.any(episodes[k][rows] != episodes[k][ancestor]) for k in ("segment", "mode"))
                or np.any(episodes["start"][rows] < episodes["start"][ancestor])
                or np.any(episodes["stop"][rows] > episodes["stop"][ancestor])):
            raise ValueError("Invalid 3 RMS episode ancestry")
        tiers[ancestor] |= bit
    coincidences = {}
    primary_ids = np.zeros(len(cuts), dtype=bool)
    for data in burst["threshold_coincidences"].iterate(
        ["window_us", "rms_multiple", "first", "second", "third", "pair_in_triple"],
        library="np", step_size=262144,
    ):
        for window in np.unique(data["window_us"]):
            for cut in (3, 5, 7):
                use = (data["window_us"] == window) & (data["rms_multiple"] == cut)
                triple = data["third"][use] >= 0
                embedded = data["pair_in_triple"][use] != 0
                values = np.array([(~triple).sum(), triple.sum(), ((~triple) & embedded).sum()])
                key = f"{window:g} us / {cut} RMS"
                coincidences[key] = coincidences.get(key, np.zeros(3, dtype="i8")) + values
                if window == primary and cut == 3:
                    for member in ("first", "second", "third"):
                        ids = data[member][use]
                        ids = ids[ids >= 0]
                        if np.any(cuts[ids] != 3):
                            raise ValueError("Primary 3 RMS tuple contains a different threshold")
                        primary_ids[ids] = True
    clusters = burst["threshold_clusters"].arrays(["window_us", "threshold_mask"], library="np")
    nested = {
        f"{window:g} us": {str(bit): int(np.count_nonzero(
            (clusters["window_us"] == window) & (clusters["threshold_mask"] == bit)))
            for bit in range(1, 8)}
        for window in np.unique(clusters["window_us"])
    }
    return primary_ids, dict(
        episodes={str(cut): int(np.count_nonzero(cuts == cut)) for cut in (3, 5, 7)},
        episode_3rms_families_by_mask={str(bit): int(np.count_nonzero(tiers[low] == bit)) for bit in range(1, 8)},
        tuple_counts={k: dict(zip(("pairs", "triples", "pairs_in_triples"), map(int, v)))
                      for k, v in coincidences.items()},
        cluster_counts_by_threshold_mask=nested,
    )


def adc_slices(tree, offsets, lengths):
    stops = offsets + lengths
    boundaries = tree[CHANNELS[0]].entry_offsets
    for lo, hi in zip(boundaries, boundaries[1:]):
        first = np.searchsorted(stops, lo, side="right")
        last = np.searchsorted(offsets, hi)
        if first < last:
            indices = np.concatenate([np.arange(max(lo, a)-lo, min(hi, b)-lo)
                                      for a, b in zip(offsets[first:last], stops[first:last])])
            original = tree.arrays(CHANNELS, entry_start=lo, entry_stop=hi, library="np")
            yield {name: original[name][indices] for name in CHANNELS}


def write_compact(source, target, waveform, refs, offsets, lengths, schema):
    replacements = dict(zip(("BurstV32/threshold", "BurstV32/matched"), refs))
    with uproot.create(target, compression=source.file.compression, initial_directory_bytes=65536) as out:
        for name, kind in source.classnames(cycle=False).items():
            if kind == "TDirectory":
                out.mkdir(name, initial_directory_bytes=4096)
            elif kind == "TObjString":
                out[name] = json.dumps(schema) if name == "BurstV32/schema" else str(source[name])
            elif kind == "TTree":
                tree = source[name]
                dest = out.mktree(name, {b.name: b.interpretation.numpy_dtype for b in tree.branches})
                if name == "BurstV32/adc":
                    for data in adc_slices(tree, offsets, lengths):
                        dest.extend(data)
                elif name == "BurstV32/snippets":
                    for start in range(0, len(waveform["start"]), 65536):
                        dest.extend({key: value[start:start+65536] for key, value in waveform.items()})
                else:
                    boundaries = tree.branches[0].entry_offsets
                    for lo, hi in zip(boundaries, boundaries[1:]):
                        data = tree.arrays(entry_start=lo, entry_stop=hi, library="np")
                        if name in replacements:
                            data["snippet"] = replacements[name][lo:hi]
                        dest.extend(data)
            else:
                raise ValueError(f"Unsupported ROOT object {name}: {kind}")


def verify(source, compact, waveform, refs, offsets, lengths, schema):
    old, new = load_root(source), load_root(compact)
    if source.classnames(cycle=False) != compact.classnames(cycle=False):
        raise ValueError("ROOT object inventory changed")
    if old.objects != new.objects:
        raise ValueError("Native ROOT manifest changed")
    native = assert_equal_datasets(old, new, [p for p, obj in old.objects.items() if "dtype" in obj])
    if native != 67 or json.loads(str(compact["BurstV32/schema"])) != schema:
        raise ValueError("Native dataset count or compact retention schema differs")
    for name, kind in source.classnames(cycle=False).items():
        if kind == "TObjString" and name != "BurstV32/schema" and str(source[name]) != str(compact[name]):
            raise ValueError(f"Metadata changed at {name}")
        if kind != "TTree" or not name.startswith("BurstV32/"):
            continue
        a, b = source[name], compact[name]
        if a.typenames() != b.typenames() or a.keys() != b.keys():
            raise ValueError(f"Tree schema changed at {name}")
        if name in ("BurstV32/snippets", "BurstV32/adc"):
            continue
        if a.num_entries != b.num_entries:
            raise ValueError(f"Catalog row count changed at {name}")
        for field in a.keys():
            if field == "snippet":
                ref = refs[0] if name.endswith("/threshold") else refs[1]
                np.testing.assert_array_equal(b[field].array(library="np"), ref)
            else:
                compare_branch(a[field], b[field], f"{name}/{field}")
    actual = compact["BurstV32/snippets"].arrays(library="np")
    for key in waveform:
        np.testing.assert_array_equal(actual[key], waveform[key])
    position = 0
    for expected in adc_slices(source["BurstV32/adc"], offsets, lengths):
        end = position + len(expected[CHANNELS[0]])
        data = compact["BurstV32/adc"].arrays(CHANNELS, entry_start=position, entry_stop=end, library="np")
        for channel in CHANNELS:
            np.testing.assert_array_equal(data[channel], expected[channel])
        position = end
    if position != compact["BurstV32/adc"].num_entries or position != sample_count(waveform):
        raise ValueError("Wrong number of retained ADC samples")
    return native, position


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 << 20), b""):
            checksum.update(block)
    return checksum.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--raw", type=Path, help="independently verify retained ADC against staged MIDAS")
    args = parser.parse_args()
    receipt = json.loads(args.source.with_name("publication.json").read_text())
    source_bytes = args.source.stat().st_size
    if receipt["run"] != 5001 or receipt["output"] != dict(bytes=source_bytes, sha256=digest(args.source)):
        raise ValueError("Source differs from published Run 05001 receipt")
    with uproot.open(args.source, array_cache=None) as source:
        burst = source["BurstV32"]
        schema = json.loads(str(burst["schema"]))
        if set(schema["retention"]) != {"matched", "high-threshold", "threshold-coincidences"}:
            raise ValueError("Unexpected original retention rules")
        bounds = segment_bounds(load_root(source)["timing/digitizer_events"][:])
        pre, post = (round(schema[k]*1e-6*schema["fs_hz"]) for k in ("pre_us", "post_us"))
        episodes = burst["threshold"].arrays(["segment", "mode", "rms_multiple", "start", "stop", "peak"], library="np")
        matched = burst["matched"].arrays(["segment", "arrival"], library="np")
        primary_ids, counts = populations(burst, episodes, schema["coincidence_us"])
        keep = episodes["rms_multiple"] >= 5
        original, original_refs = plan(episodes, matched, bounds, pre, post, primary_ids | keep)
        published = burst["snippets"].arrays(library="np")
        for key in original:
            np.testing.assert_array_equal(original[key], published[key])
        for name, ref in zip(("threshold", "matched"), original_refs):
            np.testing.assert_array_equal(ref, burst[name]["snippet"].array(library="np"))
        del original_refs
        waveform, refs = plan(episodes, matched, bounds, pre, post, keep)
        old_id = np.searchsorted(published["start"], waveform["start"], side="right") - 1
        if (np.any(old_id < 0) or np.any(published["stop"][old_id] < waveform["stop"])
                or np.any(published["segment"][old_id] != waveform["segment"])):
            raise ValueError("Compact selection falls outside the published ADC")
        offsets = published["adc_offset"][old_id] + waveform["start"] - published["start"][old_id]
        lengths = waveform["stop"] - waveform["start"]
        schema["retention"] = [rule for rule in schema["retention"] if rule != "threshold-coincidences"]
        counts.update(source_bytes=source_bytes, source_compressed=compressed(source),
                      original_snippets=len(original["start"]), compact_snippets=len(waveform["start"]),
                      original_positions=sample_count(original), compact_positions=sample_count(waveform),
                      three_rms_coincidence_selected_episodes=int(primary_ids.sum()),
                      removed_positions=sample_count(original)-sample_count(waveform),
                      retained_high_threshold_episodes=int(keep.sum()), retained_matched=len(matched["arrival"]))
        print(json.dumps(counts, indent=2), flush=True)
        write_compact(source, args.target, waveform, refs, offsets, lengths, schema)
        with uproot.open(args.target, array_cache=None) as compact:
            native, positions = verify(source, compact, waveform, refs, offsets, lengths, schema)
            result = dict(validated_native_datasets=native, verified_retained_positions=positions,
                          compact_bytes=args.target.stat().st_size, compact_sha256=digest(args.target),
                          compact_compressed=compressed(compact))
            if args.raw:
                result["raw_verified_positions"] = check_midas(args.raw, load_root(compact),
                                                              compact["BurstV32/adc"], waveform)
            print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()

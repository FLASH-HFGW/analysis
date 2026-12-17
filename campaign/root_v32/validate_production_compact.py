#!/usr/bin/env python3
"""Independent bounded-memory validator for production compact ROOTs."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import uproot

POLICY = "3.2-production-revision4-adaptive-causal-v1"
POLICY_R5 = "3.2-production-revision5-configurable"
SCHEMA_R5 = "root-v32-production-5"
HISTORICAL_POLICY = "3.2-production-revision3-compact-v3-no-native-anomalies"
STEP = 131072
NATIVE_ANOMALIES = {
    "TM010/Anomalies/episodes", "TM011/Anomalies/episodes",
    "TM012/Anomalies/episodes",
    "TM010/Anomalies/population", "TM011/Anomalies/population",
    "TM012/Anomalies/population",
}
SPECIAL = {
    "BurstV32/schema", "BurstV32/policy", "BurstV32/3rms_aggregate",
    "BurstV32/threshold", "BurstV32/tags", "BurstV32/coincidences",
    "BurstV32/cross_method", "BurstV32/threshold_parents",
    "BurstV32/threshold_coincidences", "BurstV32/threshold_clusters",
    "BurstV32/matched", "BurstV32/snippets", "BurstV32/adc",
    "revision3/Attributes", "revision3/random_noise_catalog",
    "revision3/random_noise_adc",
}

def dtypes(tree):
    return {key: tree[key].interpretation.numpy_dtype for key in tree.keys()}

def bitwise_equal(left, right):
    left = np.asarray(left)
    right = np.asarray(right)
    if left.shape != right.shape or left.dtype != right.dtype:
        return False
    if left.dtype.kind in "biufcmMV":
        return (np.ascontiguousarray(left).view(np.uint8).tobytes()
                == np.ascontiguousarray(right).view(np.uint8).tobytes())
    if left.dtype.kind == "O":
        return all(bitwise_equal(np.asarray(x), np.asarray(y))
                   if isinstance(x, np.ndarray) or isinstance(y, np.ndarray)
                   else x == y for x, y in zip(left.flat, right.flat))
    return np.array_equal(left, right)

def same(left, right):
    if (list(left.keys()) != list(right.keys())
            or dtypes(left) != dtypes(right)
            or left.num_entries != right.num_entries):
        return False
    for start in range(0, left.num_entries, STEP):
        stop = min(start + STEP, left.num_entries)
        x = left.arrays(entry_start=start, entry_stop=stop, library="np")
        y = right.arrays(entry_start=start, entry_stop=stop, library="np")
        if any(not bitwise_equal(x[key], y[key]) for key in x):
            return False
    return True

def remap(values, mapping):
    result = np.full(values.shape, -1, dtype=np.int64)
    valid = values >= 0
    result[valid] = mapping[values[valid]]
    return result

def make_maps(source, keep_all_thresholds=False):
    threshold = source["BurstV32/threshold"]
    keep_parts = []
    for data in threshold.iterate(["rms_multiple"], library="np",
                                  step_size=STEP):
        keep_parts.append(np.ones(len(data["rms_multiple"]), dtype=bool) if keep_all_thresholds
                         else data["rms_multiple"] >= 5)
    keep = np.concatenate(keep_parts)
    episode_map = np.full(len(keep), -1, dtype=np.int64)
    episode_map[keep] = np.arange(keep.sum())

    tags = source["BurstV32/tags"]
    tag_map = np.full(tags.num_entries, -1, dtype=np.int64)
    source_pos = next_tag = 0
    for data in tags.iterate(["method", "candidate"], library="np",
                             step_size=STEP):
        use = np.ones(len(data["method"]), dtype=bool)
        threshold_tag = data["method"] == 0
        use[threshold_tag] = keep[data["candidate"][threshold_tag]]
        mapped = np.full(len(use), -1, dtype=np.int64)
        n_kept = int(use.sum())
        mapped[use] = np.arange(next_tag, next_tag + n_kept)
        tag_map[source_pos:source_pos + len(use)] = mapped
        source_pos += len(use)
        next_tag += n_kept

    clusters = source["BurstV32/threshold_clusters"]
    mask_parts = []
    for data in clusters.iterate(["threshold_mask"], library="np",
                                 step_size=STEP):
        mask_parts.append(data["threshold_mask"] if keep_all_thresholds
                         else data["threshold_mask"] & 6)
    cluster_mask = np.concatenate(mask_parts)
    cluster_map = np.full(len(cluster_mask), -1, dtype=np.int64)
    good = cluster_mask != 0
    cluster_map[good] = np.arange(good.sum())
    return keep, episode_map, tag_map, cluster_map, cluster_mask

def snippet_map(source, retain_threshold_waveforms=True):
    used = np.zeros(source["BurstV32/snippets"].num_entries, dtype=bool)
    for data in source["BurstV32/threshold"].iterate(
            ["rms_multiple", "snippet"], library="np", step_size=STEP):
        use = ((data["rms_multiple"] >= 5) & (data["snippet"] >= 0)
               if retain_threshold_waveforms else np.zeros(len(data["snippet"]), dtype=bool))
        used[data["snippet"][use]] = True
    for data in source["BurstV32/matched"].iterate(
            ["snippet"], library="np", step_size=STEP):
        use = data["snippet"] >= 0
        used[data["snippet"][use]] = True
    mapping = np.full(len(used), -1, dtype=np.int64)
    mapping[used] = np.arange(used.sum())
    return mapping

def expected(source_tree, filter_fn=None, mappings=()):
    for data in source_tree.iterate(library="np", step_size=STEP):
        result = {key: value.copy() for key, value in data.items()}
        if filter_fn is not None:
            use = filter_fn(result)
            result = {key: value[use] for key, value in result.items()}
        for field, mapping in mappings:
            result[field] = remap(result[field], mapping)
        if len(next(iter(result.values()))):
            yield result

def expected_snippets(source, snippet_mapping):
    """Yield retained snippets with contiguous output ADC offsets."""
    snippets = source["BurstV32/snippets"]
    source_pos = output_offset = 0
    for data in snippets.iterate(library="np", step_size=STEP):
        use = snippet_mapping[source_pos:source_pos + len(data["start"])] >= 0
        result = {key: value[use].copy() for key, value in data.items()}
        lengths = (result["stop"] - result["start"]).astype(np.int64)
        result["adc_offset"] = (
            output_offset + np.concatenate(([0], np.cumsum(lengths[:-1], dtype=np.int64)))
            if len(lengths) else lengths
        )
        output_offset += int(lengths.sum())
        source_pos += len(data["start"])
        if len(lengths):
            yield result

def expected_adc(source, snippet_mapping):
    """Yield exact retained six-channel ADC data with bounded source reads."""
    max_input_rows = 1_000_000
    snippets = source["BurstV32/snippets"].arrays(library="np")
    selected = np.flatnonzero(snippet_mapping >= 0)
    if not len(selected):
        return
    adc = source["BurstV32/adc"]
    batch = []
    lo = hi = None
    for index in selected:
        start = int(snippets["adc_offset"][index])
        stop = start + int(snippets["stop"][index] - snippets["start"][index])
        if batch and max(hi, stop) - min(lo, start) > max_input_rows:
            yield from _expected_adc_batch(adc, snippets, batch, lo, hi)
            batch, lo, hi = [], None, None
        batch.append(int(index))
        lo = start if lo is None else min(lo, start)
        hi = stop if hi is None else max(hi, stop)
    if batch:
        yield from _expected_adc_batch(adc, snippets, batch, lo, hi)

def _expected_adc_batch(adc, snippets, indices, lo, hi):
    source_rows = adc.arrays(entry_start=lo, entry_stop=hi, library="np")
    result = {f"ch{i}": [] for i in range(6)}
    for index in indices:
        left = int(snippets["adc_offset"][index]) - lo
        length = int(snippets["stop"][index] - snippets["start"][index])
        for i in range(6):
            result[f"ch{i}"].append(source_rows[f"ch{i}"][left:left + length])
    yield {key: np.concatenate(value) for key, value in result.items()}

def expected_coincidences(source_tree, tag_map):
    fields = ("first", "second", "third")
    for data in source_tree.iterate(library="np", step_size=STEP):
        use = np.ones(len(data["first"]), dtype=bool)
        for field in fields:
            values = data[field]
            if field == "third":
                invalid = (values < -1) | (values >= len(tag_map))
            else:
                invalid = (values < 0) | (values >= len(tag_map))
            if np.any(invalid):
                raise ValueError(
                    f"invalid {field} reference in {source_tree.name}"
                )
            referenced = values >= 0
            retained = np.zeros(len(values), dtype=bool)
            retained[referenced] = tag_map[values[referenced]] >= 0
            use &= ~referenced | retained
        result = {key: value[use].copy() for key, value in data.items()}
        for field in fields:
            result[field] = remap(result[field], tag_map)
        if len(result["first"]):
            yield result

def expected_cross_method(source_tree, tag_map):
    fields = ("threshold_tag", "matched_tag")
    for data in source_tree.iterate(library="np", step_size=STEP):
        use = np.ones(len(data[fields[0]]), dtype=bool)
        for field in fields:
            values = data[field]
            invalid = (values < 0) | (values >= len(tag_map))
            if np.any(invalid):
                raise ValueError(
                    f"invalid {field} reference in {source_tree.name}"
                )
            use &= tag_map[values] >= 0
        result = {key: value[use].copy() for key, value in data.items()}
        for field in fields:
            result[field] = remap(result[field], tag_map)
        if len(result[fields[0]]):
            yield result

_END = object()

def _next_nonempty(rows):
    for chunk in rows:
        if chunk and len(next(iter(chunk.values()))) == 0:
            continue
        return chunk
    return _END

def compare_stream(expected_rows, actual_tree):
    left = iter(expected_rows)
    right = iter(actual_tree.iterate(library="np", step_size=STEP))
    expected_chunk = actual_chunk = None
    expected_pos = actual_pos = 0
    while True:
        if expected_chunk is None:
            expected_chunk = _next_nonempty(left)
            expected_pos = 0
        if actual_chunk is None:
            actual_chunk = _next_nonempty(right)
            actual_pos = 0
        if expected_chunk is _END or actual_chunk is _END:
            if expected_chunk is not actual_chunk:
                raise ValueError(f"row count mismatch in {actual_tree.name}")
            return
        if list(expected_chunk) != list(actual_chunk):
            raise ValueError(f"schema mismatch in {actual_tree.name}")
        if any(expected_chunk[key].dtype != actual_chunk[key].dtype
               for key in expected_chunk):
            raise ValueError(f"dtype mismatch in {actual_tree.name}")
        left_remaining = len(next(iter(expected_chunk.values()))) - expected_pos
        right_remaining = len(next(iter(actual_chunk.values()))) - actual_pos
        count = min(left_remaining, right_remaining)
        if any(not bitwise_equal(
                expected_chunk[key][expected_pos:expected_pos + count],
                actual_chunk[key][actual_pos:actual_pos + count])
               for key in expected_chunk):
            raise ValueError(f"sequence mismatch in {actual_tree.name}")
        expected_pos += count
        actual_pos += count
        if expected_pos == len(next(iter(expected_chunk.values()))):
            expected_chunk = None
        if actual_pos == len(next(iter(actual_chunk.values()))):
            actual_chunk = None

def expected_tags(source, keep, episode_map):
    for data in source["BurstV32/tags"].iterate(library="np", step_size=STEP):
        use = (data["method"] != 0) | keep[data["candidate"]]
        result = {key: value[use].copy() for key, value in data.items()}
        threshold_tag = result["method"] == 0
        result["candidate"][threshold_tag] = episode_map[
            result["candidate"][threshold_tag]
        ]
        yield result

def expected_parents(source, keep, episode_map, preserve_parent_refs=False):
    threshold = source["BurstV32/threshold"]
    threshold_count = threshold.num_entries
    threshold_parts = {key: [] for key in ("mode", "segment", "rms_multiple")}
    for chunk in threshold.iterate(tuple(threshold_parts), library="np", step_size=STEP):
        for key in threshold_parts:
            threshold_parts[key].append(chunk[key])
    threshold_mode = np.concatenate(threshold_parts["mode"])
    threshold_segment = np.concatenate(threshold_parts["segment"])
    threshold_rms = np.concatenate(threshold_parts["rms_multiple"])
    for data in source["BurstV32/threshold_parents"].iterate(
            library="np", step_size=STEP):
        candidates = data["candidate"]
        parents = data["parent_3rms"]
        if np.any((candidates < 0) | (candidates >= threshold_count)):
            raise ValueError("threshold_parents candidate reference out of bounds")
        valid_parent = parents >= 0
        if np.any(parents[valid_parent] >= threshold_count):
            raise ValueError("threshold_parents parent_3rms reference out of bounds")
        if np.any(parents < -1):
            raise ValueError("threshold_parents parent_3rms contains invalid negative reference")
        if preserve_parent_refs and np.any(valid_parent):
            parent_index = parents[valid_parent]
            candidate_index = candidates[valid_parent]
            if np.any(threshold_rms[parent_index] != 3):
                raise ValueError("threshold_parents parent is not a 3-RMS episode")
            if np.any(threshold_mode[parent_index] != threshold_mode[candidate_index]):
                raise ValueError("threshold_parents parent mode mismatch")
            if np.any(threshold_segment[parent_index] != threshold_segment[candidate_index]):
                raise ValueError("threshold_parents parent segment mismatch")
        use = keep[candidates]
        result = {key: value[use].copy() for key, value in data.items()}
        result["candidate"] = episode_map[result["candidate"]]
        result["parent_3rms"] = (
            remap(result["parent_3rms"], episode_map)
            if preserve_parent_refs else
            np.full(len(result["candidate"]), -1, dtype=np.int64)
        )
        yield result

def expected_clusters(source, cluster_mask):
    position = 0
    for data in source["BurstV32/threshold_clusters"].iterate(
            library="np", step_size=STEP):
        end = position + len(data["threshold_mask"])
        use = cluster_mask[position:end] != 0
        result = {key: value[use].copy() for key, value in data.items()}
        result["threshold_mask"] = cluster_mask[position:end][use]
        position = end
        if len(result["threshold_mask"]):
            yield result

def expected_aggregate(source, live_time):
    singles = np.zeros(3, dtype=np.int64)
    for data in source["BurstV32/threshold"].iterate(
            ["mode", "rms_multiple"], library="np", step_size=STEP):
        use = data["rms_multiple"] == 3
        singles += np.bincount(data["mode"][use], minlength=3)[:3]

    counts = {}
    windows = set()
    for data in source["BurstV32/threshold_coincidences"].iterate(
            ["window_us", "rms_multiple", "third", "mode_mask"],
            library="np", step_size=STEP):
        windows.update(map(float, np.unique(data["window_us"])))
        use = data["rms_multiple"] == 3
        if not np.any(use):
            continue
        window = data["window_us"][use]
        multiplicity = np.where(data["third"][use] < 0, 2, 3)
        mask = data["mode_mask"][use]
        for mode in range(3):
            selected = (mask & (1 << mode)) != 0
            if not np.any(selected):
                continue
            keys, values = np.unique(
                np.rec.fromarrays(
                    [window[selected], multiplicity[selected]],
                    names="window,multiplicity"
                ),
                return_counts=True
            )
            for key, value in zip(keys, values):
                aggregate_key = (
                    mode, float(key["window"]), int(key["multiplicity"])
                )
                counts[aggregate_key] = (
                    counts.get(aggregate_key, 0) + int(value)
                )

    rows = []
    for mode in range(3):
        count = int(singles[mode])
        rows.append((mode, -1.0, 0, count, count / live_time, live_time))
        for window in sorted(windows):
            for multiplicity in (2, 3):
                count = int(counts.get((mode, window, multiplicity), 0))
                rows.append((
                    mode, window, multiplicity, count,
                    count / live_time, live_time
                ))
    return np.asarray(rows, dtype=[
        ("mode", "i8"), ("window_us", "f8"), ("multiplicity", "i8"),
        ("count", "i8"), ("rate_hz", "f8"), ("live_time_s", "f8")
    ])

def expected_output_objects(source_objects, output_objects):
    source_objects = set(source_objects)
    output_objects = set(output_objects)
    if output_objects & NATIVE_ANOMALIES:
        raise ValueError("excluded native anomaly catalog is present")
    required = (source_objects - NATIVE_ANOMALIES) | {
        "BurstV32/3rms_aggregate", "BurstV32/policy"
    }
    if output_objects != required:
        raise ValueError(
            f"inventory mismatch missing={required-output_objects} "
            f"extra={output_objects-required}"
        )
    return required

def complete_random_mask(timing, catalog, fs_hz, interval_samples):
    """Accept intervals spanning contiguous callbacks, reject real gaps."""
    segments = np.asarray(timing["segment"]); received = np.asarray(timing["received_index"]); samples = np.asarray(timing["samples"])
    bases = {}; complete = {}
    for segment in np.unique(segments):
        use = segments == segment; order = np.argsort(received[use], kind="stable")
        starts = received[use][order]; lengths = samples[use][order]
        if len(starts) > 1 and np.any(starts[1:] != starts[:-1] + lengths[:-1]):
            raise ValueError(f"acquisition gap inside segment {int(segment)}")
        base = int(starts.min()); bases[int(segment)] = base
        complete[int(segment)] = (int(np.max(starts + lengths)) - base) // int(round(fs_hz))
    keep = np.zeros(len(catalog["start"]), dtype=bool)
    for i, (segment, start, stop) in enumerate(zip(catalog["segment"], catalog["start"], catalog["stop"])):
        if int(stop) - int(start) != int(interval_samples):
            raise ValueError("random interval length is not configured")
        local = int(start) - bases[int(segment)]
        keep[i] = 0 <= local and local // int(round(fs_hz)) < complete[int(segment)]
    return keep

def validate_revision5(source, output, run):
    source_objects = set(source.classnames(cycle=False))
    output_objects = set(output.classnames(cycle=False))
    omitted = {"BurstV32/tags", "BurstV32/threshold_coincidences",
               "BurstV32/threshold_clusters", "BurstV32/threshold_parents",
               "BurstV32/coincidences", "BurstV32/cross_method",
               "BurstV32/threshold_background", "BurstV32/coincidence_aggregate"}
    if output_objects & omitted:
        raise ValueError("Revision 5 derived catalog is present")
    expected_objects = (source_objects - omitted - NATIVE_ANOMALIES) | {"BurstV32/policy"}
    if output_objects != expected_objects:
        raise ValueError(f"Revision 5 inventory mismatch missing={expected_objects-output_objects} extra={output_objects-expected_objects}")
    schema = json.loads(str(output["BurstV32/schema"]))
    if schema.get("version") != POLICY_R5 or schema.get("derived_catalogs") is not False:
        raise ValueError("Revision 5 schema/policy mismatch")
    if schema.get("threshold_waveform_requests") is not False:
        raise ValueError("Revision 5 threshold waveform policy mismatch")
    thresholds = schema.get("threshold_rms_multiples")
    if (not isinstance(thresholds, list) or thresholds != sorted(set(thresholds))
            or any(type(value) is not int or value <= 0 for value in thresholds)):
        raise ValueError("Revision 5 threshold list is missing or invalid")
    for data in source["BurstV32/threshold"].iterate(["rms_multiple"], library="np", step_size=STEP):
        if np.any(~np.isin(data["rms_multiple"], thresholds)):
            raise ValueError("source threshold catalog contains an unconfigured threshold")
    policy = json.loads(str(output["BurstV32/policy"]))
    if (policy.get("policy") != POLICY_R5
            or policy.get("online_coincidence_analysis") != "not computed in production"
            or policy.get("threshold_rms_multiples") != thresholds
            or policy.get("derived_catalogs") is not None and not str(policy.get("derived_catalogs")).startswith("not retained")):
        raise ValueError("Revision 5 provenance mismatch")
    # Every non-retention object is part of the scientific preservation
    # contract.  This covers PSD axes/values, Timing/PPS, statistics and
    # calibration metadata instead of treating inventory equality as enough.
    r5_special = {
        "BurstV32/threshold", "BurstV32/matched", "BurstV32/snippets",
        "BurstV32/adc", "BurstV32/cross_method",
        "BurstV32/threshold_background", "BurstV32/threshold_aggregate",
        "BurstV32/coincidence_aggregate", "BurstV32/schema", "BurstV32/policy",
        "revision3/random_noise_catalog", "revision3/random_noise_adc",
        "revision3/Attributes",
    } | omitted | NATIVE_ANOMALIES
    for name, kind in source.classnames(cycle=False).items():
        if name in r5_special or name == "BurstV32":
            continue
        if kind == "TTree" and not same(source[name], output[name]):
            raise ValueError(f"Revision 5 scientific object differs: {name}")
        if kind == "TObjString" and str(source[name]) != str(output[name]):
            raise ValueError(f"Revision 5 metadata differs: {name}")

    snippet_mapping = snippet_map(source, retain_threshold_waveforms=False)
    compare_stream(expected(source["BurstV32/threshold"], mappings=(("snippet", snippet_mapping),)), output["BurstV32/threshold"])
    compare_stream(expected(source["BurstV32/matched"], mappings=(("snippet", snippet_mapping),)), output["BurstV32/matched"])
    compare_stream(expected_snippets(source, snippet_mapping), output["BurstV32/snippets"])
    compare_stream(expected_adc(source, snippet_mapping), output["BurstV32/adc"])
    # Random ADC is re-packed after complete-second filtering; verify payload
    # and offsets, not merely the catalog row count.
    random_cat = source["revision3/random_noise_catalog"].arrays(library="np")
    random_out = output["revision3/random_noise_catalog"].arrays(library="np")
    random_samples = int(json.loads(str(source["revision3/Attributes"]))["random_interval_samples"])
    timing = source["Timing/digitizer_events"].arrays(library="np")
    complete = complete_random_mask(timing, random_cat, 5_000_000, random_samples)
    if len(random_out["segment"]) != int(complete.sum()):
        raise ValueError("random complete-second retention mismatch")
    for key in random_cat:
        expected_values = random_cat[key][complete].copy()
        if key == "adc_offset": expected_values = np.arange(len(expected_values), dtype=np.int64) * random_samples
        if not np.array_equal(random_out[key], expected_values):
            raise ValueError(f"random catalog mismatch: {key}")
    source_adc = source["revision3/random_noise_adc"].arrays(library="np")["value"]
    output_adc = output["revision3/random_noise_adc"].arrays(library="np")["value"]
    selected = np.concatenate([source_adc[i*random_samples:(i+1)*random_samples] for i, keep in enumerate(complete) if keep], axis=0) if complete.any() else source_adc[:0]
    if not np.array_equal(output_adc, selected):
        raise ValueError("random ADC payload mismatch")
    if "BurstV32/threshold_aggregate" in source_objects and not same(source["BurstV32/threshold_aggregate"], output["BurstV32/threshold_aggregate"]):
        raise ValueError("Revision 5 threshold aggregate differs")
    for name in ("BurstV32/cross_method", "BurstV32/threshold_background", "BurstV32/coincidence_aggregate"):
        if name in output_objects:
            raise ValueError(f"Revision 5 online coincidence product is present: {name}")
    matched_n = output["BurstV32/matched"].num_entries
    threshold_n = output["BurstV32/threshold"].num_entries
    if "BurstV32/cross_method" in output_objects:
        for data in output["BurstV32/cross_method"].iterate(library="np", step_size=STEP):
            if np.any((data["threshold_candidate"] < 0) | (data["threshold_candidate"] >= threshold_n)):
                raise ValueError("cross_method threshold reference out of bounds")
            if np.any((data["matched_candidate"] < 0) | (data["matched_candidate"] >= matched_n)):
                raise ValueError("cross_method matched reference out of bounds")
    return {"policy": POLICY_R5, "objects": len(output_objects),
            "threshold": threshold_n, "matched": matched_n,
            "snippets": output["BurstV32/snippets"].num_entries,
            "adc": output["BurstV32/adc"].num_entries,
            "threshold_aggregates": output["BurstV32/threshold_aggregate"].num_entries if "BurstV32/threshold_aggregate" in output_objects else 0,
            "online_coincidence_products": 0}


def validate(source_path, output_path, official, run):
    with uproot.open(source_path) as source, uproot.open(output_path) as output:
        source_objects = set(source.classnames(cycle=False))
        output_objects = set(output.classnames(cycle=False))
        old_schema = json.loads(str(source["BurstV32/schema"]))
        if old_schema.get("version") in (POLICY_R5, SCHEMA_R5):
            return validate_revision5(source, output, run)
        expected_output_objects(source_objects, output_objects)
        r4 = old_schema.get("version") == "root-v32-production-4"
        keep, episode_map, tag_map, cluster_map, cluster_mask = make_maps(
            source, keep_all_thresholds=r4
        )
        snippet_mapping = snippet_map(source, retain_threshold_waveforms=not r4)

        for name, kind in source.classnames(cycle=False).items():
            if name in SPECIAL or name in NATIVE_ANOMALIES:
                continue
            if kind == "TTree" and not same(source[name], output[name]):
                raise ValueError(f"unchanged tree differs: {name}")
            if kind == "TObjString" and str(source[name]) != str(output[name]):
                raise ValueError(f"unchanged object differs: {name}")

        schema = json.loads(str(output["BurstV32/schema"]))
        expected_policy = POLICY if r4 else HISTORICAL_POLICY
        if schema.get("version") != expected_policy:
            raise ValueError("policy version mismatch")
        if r4 and schema.get("threshold_waveform_requests") is not False:
            raise ValueError("Revision 4 threshold waveform policy mismatch")
        if schema.get("three_rms_policy") is None:
            raise ValueError("three_rms_policy missing")
        if schema.get("native_v31_population_policy") != "excluded_stage2":
            raise ValueError("native_v31 population policy mismatch")
        if schema.get("native_v31_episode_policy") != "excluded_stage2":
            raise ValueError("native_v31 episode policy mismatch")
        if schema.get("native_anomaly_computation") != "disabled_revision3":
            raise ValueError("native anomaly computation policy mismatch")
        if schema.get("adaptive_selection_policy") != "adaptive-causal-v1":
            raise ValueError("adaptive selection policy mismatch")
        policy_doc = json.loads(str(output["BurstV32/policy"]))
        native_v31 = policy_doc.get("native_v31", {})
        if native_v31.get("population_trees") != "excluded_stage2":
            raise ValueError("policy provenance population mismatch")
        if native_v31.get("episode_trees") != "excluded_stage2":
            raise ValueError("policy provenance episodes mismatch")
        if native_v31.get("computation") != "disabled_revision3":
            raise ValueError("policy provenance computation mismatch")
        adaptive = policy_doc.get("adaptive_selection", {})
        if adaptive.get("policy") != "adaptive-causal-v1":
            raise ValueError("adaptive selection provenance mismatch")
        if float(schema["fs_hz"]) != float(old_schema["fs_hz"]):
            raise ValueError("fs_hz changed")

        threshold_filter = (lambda x: np.ones(len(x["rms_multiple"]), dtype=bool)
                            if r4 else lambda x: x["rms_multiple"] >= 5)
        compare_stream(
            expected(
                source["BurstV32/threshold"], threshold_filter,
                (("snippet", snippet_mapping),),
            ),
            output["BurstV32/threshold"],
        )
        compare_stream(expected_tags(source, keep, episode_map),
                       output["BurstV32/tags"])
        compare_stream(
            expected_coincidences(source["BurstV32/coincidences"], tag_map),
            output["BurstV32/coincidences"],
        )
        compare_stream(
            expected_cross_method(source["BurstV32/cross_method"], tag_map),
            output["BurstV32/cross_method"],
        )
        compare_stream(
            expected(
                source["BurstV32/threshold_coincidences"],
                lambda x: (
                    ((np.ones(len(x["rms_multiple"]), dtype=bool) if r4
                      else x["rms_multiple"] >= 5)
                     & (remap(x["cluster"], cluster_map) >= 0))
                ),
                (("first", episode_map), ("second", episode_map),
                 ("third", episode_map), ("cluster", cluster_map)),
            ),
            output["BurstV32/threshold_coincidences"],
        )
        compare_stream(
            expected_parents(source, keep, episode_map, preserve_parent_refs=r4),
            output["BurstV32/threshold_parents"],
        )
        compare_stream(
            expected_clusters(source, cluster_mask),
            output["BurstV32/threshold_clusters"],
        )

        if not same(source["BurstV32/threshold_background"],
                    output["BurstV32/threshold_background"]):
            raise ValueError("retained tree differs: threshold_background")
        compare_stream(
            expected(source["BurstV32/matched"],
                     mappings=(("snippet", snippet_mapping),)),
            output["BurstV32/matched"],
        )
        compare_stream(expected_snippets(source, snippet_mapping),
                       output["BurstV32/snippets"])
        compare_stream(expected_adc(source, snippet_mapping),
                       output["BurstV32/adc"])

        actual = output["BurstV32/3rms_aggregate"].arrays(library="np")
        live_time = float(actual["live_time_s"][0])
        expected_aggregate_rows = expected_aggregate(source, live_time)
        if list(actual) != list(expected_aggregate_rows.dtype.names):
            raise ValueError("aggregate schema mismatch")
        if any(actual[key].dtype != expected_aggregate_rows.dtype[key]
               for key in expected_aggregate_rows.dtype.names):
            raise ValueError("aggregate dtype mismatch")
        actual_keys = list(zip(actual["mode"], actual["window_us"],
                               actual["multiplicity"]))
        if len(actual_keys) != len(set(actual_keys)):
            raise ValueError("duplicate aggregate keys")
        expected_keys = list(zip(expected_aggregate_rows["mode"],
                                 expected_aggregate_rows["window_us"],
                                 expected_aggregate_rows["multiplicity"]))
        if set(actual_keys) != set(expected_keys):
            raise ValueError("aggregate key set mismatch")
        actual_by_key = {
            key: (int(count), float(rate), float(live))
            for key, count, rate, live in zip(
                actual_keys, actual["count"], actual["rate_hz"],
                actual["live_time_s"]
            )
        }
        expected_by_key = {
            key: (int(count), float(rate), float(live))
            for key, count, rate, live in zip(
                expected_keys, expected_aggregate_rows["count"],
                expected_aggregate_rows["rate_hz"],
                expected_aggregate_rows["live_time_s"]
            )
        }
        if actual_by_key != expected_by_key:
            raise ValueError("aggregate values mismatch")
        if not np.all(
            actual["rate_hz"] == actual["count"] / actual["live_time_s"]
        ):
            raise ValueError("aggregate rate mismatch")

        native = None
        if official:
            sys.path.insert(0, str(Path(__file__).parents[2]))
            from campaign.root_v32.compare_recovery import compare
            native = compare(output_path, run, reference=official)

        return {
            "policy": schema["version"],
            "objects": len(output_objects),
            "native": native,
            "threshold": output["BurstV32/threshold"].num_entries,
            "matched": output["BurstV32/matched"].num_entries,
            "snippets": output["BurstV32/snippets"].num_entries,
            "adc": output["BurstV32/adc"].num_entries,
            "aggregates": output["BurstV32/3rms_aggregate"].num_entries,
            "live_time_s": live_time,
        }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--official", type=Path)
    parser.add_argument("--run", type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(validate(args.source, args.output, args.official, args.run),
                     indent=2))

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Chunked, lossless projection to production compact v3.2."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import uproot

POLICY = "3.2-production-revision4-adaptive-causal-v1"
POLICY_R5 = "3.2-production-revision5-configurable"
HISTORICAL_POLICY = "3.2-production-revision3-compact-v3-no-native-anomalies"
STEP = 131072
SPECIAL = {"BurstV32/threshold_aggregate", "BurstV32/coincidence_aggregate", "BurstV32/threshold", "BurstV32/tags", "BurstV32/coincidences",
           "BurstV32/cross_method", "BurstV32/threshold_parents",
           "BurstV32/threshold_coincidences", "BurstV32/threshold_clusters",
           "BurstV32/threshold_background", "BurstV32/schema", "BurstV32/matched", "BurstV32/snippets", "BurstV32/adc"}
R3_RANDOM = {"revision3/random_noise_catalog", "revision3/random_noise_adc",
             "revision3/Attributes"}
NATIVE_ANOMALIES = {
    "TM010/Anomalies/episodes", "TM011/Anomalies/episodes",
    "TM012/Anomalies/episodes",
    "TM010/Anomalies/population", "TM011/Anomalies/population",
    "TM012/Anomalies/population",
}

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 << 20), b""): h.update(block)
    return h.hexdigest()

def dtypes(tree):
    return {key: tree[key].interpretation.numpy_dtype for key in tree.keys()}

def remap(values, mapping):
    out = np.full(values.shape, -1, dtype=np.int64)
    valid = values >= 0
    out[valid] = mapping[values[valid]]
    return out

def scan_snippet_refs(src, retain_threshold_waveforms=True):
    n = src["BurstV32/snippets"].num_entries
    three = np.zeros(n, dtype=bool)
    retained = np.zeros(n, dtype=bool)
    counts = {3: 0, 5: 0, 7: 0}
    refs = {3: 0, 5: 0, 7: 0}
    threshold = src["BurstV32/threshold"]
    for data in threshold.iterate(["rms_multiple", "snippet"], library="np", step_size=STEP):
        for cut in (3, 5, 7):
            use = data["rms_multiple"] == cut
            valid = use & (data["snippet"] >= 0)
            counts[cut] += int(use.sum())
            refs[cut] += int(valid.sum())
            if cut == 3:
                three[data["snippet"][valid]] = True
            elif retain_threshold_waveforms:
                retained[data["snippet"][valid]] = True
    matched_refs = 0
    for data in src["BurstV32/matched"].iterate(["snippet"], library="np", step_size=STEP):
        valid = data["snippet"] >= 0
        matched_refs += int(valid.sum())
        retained[data["snippet"][valid]] = True
    shared = int(np.count_nonzero(three & retained))
    keep = retained | (three & retained) if retain_threshold_waveforms else retained
    mapping = np.full(n, -1, dtype=np.int64)
    mapping[keep] = np.arange(keep.sum())
    return {"keep": keep, "map": mapping, "counts": counts, "refs": refs,
            "matched_refs": matched_refs, "shared_3sigma": shared}

def build_maps(src, keep_all_thresholds=False):
    threshold = src["BurstV32/threshold"]
    keep_episode = np.zeros(threshold.num_entries, dtype=bool)
    pos = 0
    for data in threshold.iterate(["rms_multiple"], library="np", step_size=STEP):
        end = pos + len(data["rms_multiple"])
        keep_episode[pos:end] = (np.ones(end-pos, dtype=bool) if keep_all_thresholds
                                 else data["rms_multiple"] >= 5)
        pos = end
    episode_map = np.full(len(keep_episode), -1, dtype=np.int64)
    episode_map[keep_episode] = np.arange(keep_episode.sum())
    tags = src["BurstV32/tags"]
    tag_map = np.full(tags.num_entries, -1, dtype=np.int64)
    source_pos = 0
    next_tag = 0
    for data in tags.iterate(["method", "candidate"], library="np", step_size=STEP):
        keep = np.ones(len(data["method"]), dtype=bool)
        threshold_tag = data["method"] == 0
        keep[threshold_tag] = keep_episode[data["candidate"][threshold_tag]]
        n_kept = int(np.count_nonzero(keep))
        mapped = np.full(len(keep), -1, dtype=np.int64)
        mapped[keep] = np.arange(next_tag, next_tag + n_kept, dtype=np.int64)
        tag_map[source_pos:source_pos + len(keep)] = mapped
        source_pos += len(keep)
        next_tag += n_kept
    if next_tag and not np.array_equal(np.sort(tag_map[tag_map >= 0]), np.arange(next_tag)):
        raise ValueError("tag map is not dense")
    return keep_episode, episode_map, tag_map

def write_copy(src_tree, out_tree):
    for data in src_tree.iterate(library="np", step_size=STEP):
        out_tree.extend(data)

def write_tree(directory, name, arrays):
    tree = directory.mktree(name, {key: value.dtype for key, value in arrays.items()})
    tree.extend(arrays)

def write_array_tree(directory, name, branch, array):
    """Write a fixed-shape array branch without collapsing its trailing shape."""
    array = np.asarray(array)
    if array.ndim < 2:
        raise ValueError("fixed-shape array tree requires at least one trailing dimension")
    dtype = np.dtype((array.dtype, array.shape[1:]))
    tree = directory.mktree(name, {branch: dtype})
    tree.extend({branch: array})

def select_random_payload(catalog, adc, keep, interval_samples=5000):
    """Select native random ADC rows stored in catalog-row order.

    The Revision 3 producer stores one fixed-shape ADC row per sample and
    concatenates intervals in catalog order.  Its historical adc_offset field
    is zero for every row, so it is not a usable source reference here.
    """
    catalog = {key: np.asarray(value) for key, value in catalog.items()}
    adc = np.asarray(adc)
    keep = np.asarray(keep, dtype=bool)
    if adc.ndim != 2 or adc.shape[1] != 6:
        raise ValueError("random ADC payload must have shape (N, 6)")
    if len(keep) != len(catalog["start"]):
        raise ValueError("random catalog and keep mask length mismatch")
    lengths = catalog["stop"] - catalog["start"]
    if np.any(lengths != interval_samples):
        raise ValueError("random catalog contains a non-1-ms interval")
    if len(adc) != len(keep) * interval_samples:
        raise ValueError("random ADC payload length does not match catalog rows")
    selected = np.flatnonzero(keep)
    pieces = [adc[int(row) * interval_samples:(int(row) + 1) * interval_samples]
              for row in selected]
    return np.concatenate(pieces, axis=0) if pieces else adc[:0].copy()

def build_3rms_aggregate(threshold_src, tuple_src, live_time):
    """Derive all 3-RMS statistics in one bounded pass per source tree."""
    singles = np.zeros(3, dtype=np.int64)
    windows = set()
    coincidences = {}
    for data in threshold_src.iterate(["mode", "rms_multiple"], library="np", step_size=STEP):
        use = data["rms_multiple"] == 3
        if np.any(use):
            singles += np.bincount(data["mode"][use], minlength=3)[:3]
    for data in tuple_src.iterate(
        ["window_us", "rms_multiple", "third", "mode_mask"],
        library="np", step_size=STEP):
        windows.update(map(float, np.unique(data["window_us"])))
        use = data["rms_multiple"] == 3
        if not np.any(use):
            continue
        window = data["window_us"][use]
        multiplicity = np.where(data["third"][use] < 0, 2, 3)
        masks = data["mode_mask"][use]
        for mode in range(3):
            selected = (masks & (1 << mode)) != 0
            if not np.any(selected):
                continue
            keys, counts = np.unique(
                np.rec.fromarrays([window[selected], multiplicity[selected]],
                                  names="window,multiplicity"),
                return_counts=True)
            for key, count in zip(keys, counts):
                aggregate_key = (float(key["window"]), int(key["multiplicity"]), mode)
                coincidences[aggregate_key] = coincidences.get(aggregate_key, 0) + int(count)
    aggregate = []
    for mode in range(3):
        count = int(singles[mode])
        aggregate.append((mode, -1., 0, count, count / live_time, live_time))
        for window in sorted(windows):
            for multiplicity in (2, 3):
                count = int(coincidences.get((window, multiplicity, mode), 0))
                aggregate.append((mode, window, multiplicity, count,
                                  count / live_time, live_time))
    return np.asarray(aggregate, dtype=[
        ("mode", "i8"), ("window_us", "f8"), ("multiplicity", "i8"),
        ("count", "i8"), ("rate_hz", "f8"), ("live_time_s", "f8")])

def complete_random_selection(timing, catalog, fs_hz, interval_samples=5000):
    """Select catalog rows belonging to complete, gap-free segment seconds."""
    segments = np.asarray(timing["segment"])
    received = np.asarray(timing["received_index"])
    samples = np.asarray(timing["samples"])
    bases, complete = {}, {}
    for segment in np.unique(segments):
        selected = segments == segment
        order = np.argsort(received[selected], kind="stable")
        starts = received[selected][order]
        lengths = samples[selected][order]
        if len(starts) > 1 and np.any(starts[1:] != starts[:-1] + lengths[:-1]):
            raise ValueError(f"acquisition gap inside segment {int(segment)}")
        base = int(starts.min())
        stop = int(np.max(starts + lengths))
        bases[int(segment)] = base
        complete[int(segment)] = (stop-base)//int(round(fs_hz))
    keep = np.zeros(len(catalog["start"]), dtype=bool)
    for i, (segment, start, stop) in enumerate(zip(catalog["segment"], catalog["start"], catalog["stop"])):
        segment = int(segment); base = bases[segment]
        if int(stop)-int(start) != int(interval_samples):
            raise ValueError("random interval length is not 1 ms")
        local = int(start)-base
        keep[i] = 0 <= local and local//int(round(fs_hz)) < complete[segment]
    return keep, bases, complete

def select_snippet_payload(snippets, adc, keep):
    """Return selected merged intervals and rebased, bitwise ADC payload."""
    snippets = {key: np.asarray(value) for key, value in snippets.items()}
    adc = np.asarray(adc)
    selected = np.flatnonzero(keep)
    output = {key: value[selected].copy() for key, value in snippets.items()}
    pieces = []
    offset = 0
    for position, source_index in enumerate(selected):
        start = int(snippets["adc_offset"][source_index])
        length = int(snippets["stop"][source_index] - snippets["start"][source_index])
        if start < 0 or start+length > len(adc):
            raise ValueError("snippet ADC reference is out of bounds")
        output["adc_offset"][position] = offset
        pieces.append(adc[start:start+length])
        offset += length
    payload = np.concatenate(pieces, axis=0) if pieces else adc[:0].copy()
    return output, payload

def write_selected_snippets(src, dirs, keep):
    """Project selected intervals with bounded reads and exact ADC values."""
    snippets_src = src["BurstV32/snippets"]
    snippets = snippets_src.arrays(library="np")
    selected = np.flatnonzero(keep)
    tree = dirs["BurstV32"].mktree("snippets", dtypes(snippets_src))
    adc_src = src["BurstV32/adc"]
    adc_tree = dirs["BurstV32"].mktree("adc", dtypes(adc_src))
    output_offset = 0
    for first in range(0, len(selected), 2048):
        ids = selected[first:first+2048]
        if not len(ids):
            continue
        source_starts = snippets["adc_offset"][ids].astype(np.int64)
        lengths = (snippets["stop"][ids] - snippets["start"][ids]).astype(np.int64)
        source_lo = int(source_starts.min())
        source_hi = int(np.max(source_starts + lengths))
        source = adc_src.arrays(entry_start=source_lo, entry_stop=source_hi,
                                library="np")
        block = np.column_stack([source[f"ch{i}"] for i in range(6)])
        pieces = []
        for position, (start, length) in enumerate(zip(source_starts, lengths)):
            left = int(start) - source_lo
            right = left + int(length)
            pieces.append(block[left:right])
            snippets["adc_offset"][ids[position]] = output_offset
            output_offset += int(length)
        snippet_rows = {key: value[ids].copy() for key, value in snippets.items()}
        adc_rows = np.concatenate(pieces, axis=0) if pieces else block[:0]
        tree.extend(snippet_rows)
        adc_tree.extend({f"ch{i}": adc_rows[:, i] for i in range(6)})
    return int(tree.num_entries), int(adc_tree.num_entries)


def project_revision5(src, target, classes, schema, run):
    """Project a native Revision 5 file without materializing derived catalogs."""
    omitted = {"BurstV32/tags", "BurstV32/threshold_coincidences",
               "BurstV32/threshold_clusters", "BurstV32/threshold_parents",
               "BurstV32/coincidences", "BurstV32/cross_method",
               "BurstV32/threshold_background", "BurstV32/coincidence_aggregate"}
    with uproot.recreate(target, compression=src.file.compression) as out:
        dirs = {"": out}
        if "BurstV32" in classes:
            dirs["BurstV32"] = out.mkdir("BurstV32")
        for name, kind in sorted(classes.items(), key=lambda item: item[0].count("/")):
            if kind == "TDirectory" and name != "BurstV32":
                parent, _, leaf = name.rpartition("/")
                if parent not in dirs:
                    raise ValueError(f"directory parent is missing: {parent}")
                dirs[name] = dirs[parent].mkdir(leaf)
        def new_tree(path, source_tree):
            parent, _, leaf = path.rpartition("/")
            return dirs[parent].mktree(leaf, dtypes(source_tree))
        for name, kind in classes.items():
            if name in omitted or name in SPECIAL or name in R3_RANDOM or name in NATIVE_ANOMALIES or name == "BurstV32":
                continue
            if kind == "TObjString":
                parent, _, leaf = name.rpartition("/"); dirs[parent][leaf] = str(src[name])
            elif kind == "TTree":
                write_copy(src[name], new_tree(name, src[name]))
        refs = scan_snippet_refs(src, retain_threshold_waveforms=False)
        threshold_src = src["BurstV32/threshold"]
        threshold_out = new_tree("BurstV32/threshold", threshold_src)
        for data in threshold_src.iterate(library="np", step_size=STEP):
            data = {k: v.copy() for k, v in data.items()}
            data["snippet"] = remap(data["snippet"], refs["map"])
            threshold_out.extend(data)
        matched_src = src["BurstV32/matched"]
        matched_out = new_tree("BurstV32/matched", matched_src)
        for data in matched_src.iterate(library="np", step_size=STEP):
            data = {k: v.copy() for k, v in data.items()}
            data["snippet"] = remap(data["snippet"], refs["map"])
            matched_out.extend(data)
        write_selected_snippets(src, dirs, refs["keep"])
        # Revision 5 stores no online coincidence/association products.
        if "BurstV32/threshold_aggregate" in classes:
            write_copy(src["BurstV32/threshold_aggregate"], new_tree("BurstV32/threshold_aggregate", src["BurstV32/threshold_aggregate"]))
        random_catalog = src["revision3/random_noise_catalog"].arrays(library="np")
        timing = src["Timing/digitizer_events"].arrays(library="np")
        sample_rate = float(schema.get("fs_hz", 5_000_000))
        random_samples = int(json.loads(str(src["revision3/Attributes"])).get("random_interval_samples", round(sample_rate * 0.001)))
        random_keep, _, complete = complete_random_selection(timing, random_catalog, int(sample_rate), interval_samples=random_samples)
        if int(random_keep.sum()) != sum(complete.values()):
            raise ValueError("invalid Revision 5 random interval selection")
        random_adc = src["revision3/random_noise_adc"].arrays(library="np")["value"]
        random_out = {k: v[random_keep].copy() for k, v in random_catalog.items()}
        random_out["adc_offset"] = np.arange(int(random_keep.sum()), dtype=np.int64) * random_samples
        write_tree(dirs["revision3"], "random_noise_catalog", random_out)
        write_array_tree(dirs["revision3"], "random_noise_adc", "value",
                         select_random_payload(random_catalog, random_adc, random_keep, interval_samples=random_samples))
        attrs = json.loads(str(src["revision3/Attributes"]))
        attrs["random_valid_intervals"] = int(random_keep.sum())
        attrs["random_partial_intervals_excluded"] = int((~random_keep).sum())
        dirs["revision3"]["Attributes"] = json.dumps(attrs, sort_keys=True)
        dirs["BurstV32"]["schema"] = json.dumps(dict(schema, version=POLICY_R5,
            source_policy=schema.get("version"), derived_catalogs=False,
            threshold_waveform_requests=False, retention=["matched-only", "configured-threshold-catalogs", "offline-coincidence-analysis"],
            online_coincidence_analysis="not computed in production"))
        dirs["BurstV32"]["policy"] = json.dumps({"policy": POLICY_R5, "run": run,
            "derived_catalogs": "not retained; reconstructable offline from primary catalogs",
            "online_coincidence_analysis": "not computed in production",
            "threshold_rms_multiples": schema["threshold_rms_multiples"]}, sort_keys=True)
    return {"policy": POLICY_R5, "source": str(src)}


def project(source, target, run):
    if target.exists():
        raise FileExistsError(target)
    with uproot.open(source) as src:
        classes = src.classnames(cycle=False)
        unsupported = {n:k for n,k in classes.items() if k not in ("TDirectory", "TTree", "TObjString")}
        if unsupported: raise ValueError(f"unsupported ROOT objects: {unsupported}")
        schema = json.loads(str(src["BurstV32/schema"]))
        fs_hz = float(schema["fs_hz"])
        if not np.isfinite(fs_hz) or fs_hz <= 0: raise ValueError("invalid schema fs_hz")
        r5 = schema.get("version") == "root-v32-production-5"
        if r5:
            return project_revision5(src, target, classes, schema, run)
        r4 = schema.get("version") == "root-v32-production-4"
        output_policy = POLICY if r4 else HISTORICAL_POLICY
        refs = scan_snippet_refs(src, retain_threshold_waveforms=not r4)
        keep_episode, episode_map, tag_map = build_maps(src, keep_all_thresholds=r4)
        snippet_keep = refs["keep"]
        timing = src["Timing/digitizer_events"].arrays(library="np")
        random_catalog = src["revision3/random_noise_catalog"].arrays(library="np")
        random_samples = int(round(fs_hz * 0.001))
        random_keep, random_bases, random_complete = complete_random_selection(
            timing, random_catalog, fs_hz=fs_hz, interval_samples=random_samples)
        if int(random_keep.sum()) != sum(random_complete.values()):
            raise ValueError("random catalog is not one deterministic interval per complete second")
        cluster_src = src["BurstV32/threshold_clusters"]
        cluster_mask = np.empty(cluster_src.num_entries, dtype=np.int64)
        pos = 0
        for data in cluster_src.iterate(["threshold_mask"], library="np", step_size=STEP):
            end = pos + len(data["threshold_mask"])
            cluster_mask[pos:end] = data["threshold_mask"] if r4 else data["threshold_mask"] & 6
            pos = end
        keep_cluster = cluster_mask != 0
        cluster_map = np.full(len(cluster_mask), -1, dtype=np.int64)
        cluster_map[keep_cluster] = np.arange(keep_cluster.sum())
        live_samples = 0
        for data in src["Timing/digitizer_events"].iterate(["samples"], library="np", step_size=STEP):
            live_samples += int(data["samples"].sum())
        live_time = live_samples / fs_hz
        policy = {"policy": output_policy, "run": run,
                  "source": {"bytes": source.stat().st_size, "sha256": sha256(source)},
                  "three_rms": {"individual_episode_catalog": bool(r4),
                                "waveform_snippets": False,
                                "shared_snippets_retained": refs["shared_3sigma"],
                                "aggregate_tree": "BurstV32/3rms_aggregate"},
                  "random_snippets": {"source_intervals": int(len(random_keep)),
                                      "retained_intervals": int(random_keep.sum()),
                                      "complete_seconds": int(sum(random_complete.values())),
                                      "partial_intervals_excluded": int((~random_keep).sum()),
                                      "policy": "one 1 ms interval per complete segment second"},
                  "live_time_s": live_time, "fs_hz": fs_hz,
                  "adaptive_selection": {"policy": "adaptive-causal-v1", "normalization": "causal EWMA/Welford after bounded training", "waveform_source": "adaptive retained-interval store"},
                  "native_v31": {"population_trees": "excluded_stage2",
                                  "episode_trees": "excluded_stage2",
                                  "computation": "disabled_revision3"}}
        new_schema = dict(schema, version=output_policy,
                          retention=["matched", "5rms", "7rms", "threshold-coincidences-high", "3rms-aggregates"],
                          three_rms_policy=("full individual threshold catalog; no threshold waveform snippets" if r4 else "aggregate-only; no individual episodes or waveform snippets"),
                          source_policy=schema.get("version"),
                          native_v31_population_policy="excluded_stage2",
                          native_v31_episode_policy="excluded_stage2",
                          native_anomaly_computation="disabled_revision3",
                          adaptive_selection_policy="adaptive-causal-v1",
                          threshold_waveform_requests=False if r4 else True,
                          spectral_archive="native 1 Hz run-averaged rectangular PSD" if r4 else "Revision 3 archived PSD")
        with uproot.recreate(target, compression=src.file.compression) as out:
            dirs = {"": out}
            dirs["BurstV32"] = out.mkdir("BurstV32")
            for name, kind in sorted(classes.items(), key=lambda item: item[0].count("/")):
                if kind == "TDirectory" and name != "BurstV32":
                    parent, _, leaf = name.rpartition("/")
                    dirs[name] = dirs[parent].mkdir(leaf)
            def new_tree(path, source_tree):
                parent, _, leaf = path.rpartition("/")
                return dirs[parent].mktree(leaf, dtypes(source_tree))
            for name, kind in classes.items():
                if (name == "BurstV32" or name in SPECIAL or name in R3_RANDOM
                        or name in NATIVE_ANOMALIES): continue
                if kind == "TObjString":
                    parent, _, leaf = name.rpartition("/")
                    dirs[parent][leaf] = str(src[name])
                elif kind == "TTree":
                    write_copy(src[name], new_tree(name, src[name]))
            threshold_src = src["BurstV32/threshold"]
            threshold_out = new_tree("BurstV32/threshold", threshold_src)
            pos = 0
            for data in threshold_src.iterate(library="np", step_size=STEP):
                use = np.ones(len(data["rms_multiple"]), dtype=bool) if r4 else data["rms_multiple"] >= 5
                result = {k:v[use].copy() for k,v in data.items()}
                result["snippet"] = remap(result["snippet"], refs["map"])
                threshold_out.extend(result); pos += len(data["rms_multiple"])
            matched_src = src["BurstV32/matched"]
            matched_out = new_tree("BurstV32/matched", matched_src)
            for data in matched_src.iterate(library="np", step_size=STEP):
                data["snippet"] = remap(data["snippet"], refs["map"]); matched_out.extend(data)
            write_selected_snippets(src, dirs, snippet_keep)
            tags_src = src["BurstV32/tags"]; tags_out = new_tree("BurstV32/tags", tags_src)
            pos = 0
            for data in tags_src.iterate(library="np", step_size=STEP):
                threshold_tag = data["method"] == 0
                keep = np.ones(len(data["method"]), dtype=bool)
                keep[threshold_tag] = keep_episode[data["candidate"][threshold_tag]]
                result = {k:v[keep].copy() for k,v in data.items()}
                result["candidate"][result["method"] == 0] = episode_map[result["candidate"][result["method"] == 0]]
                tags_out.extend(result); pos += len(data["method"])
            def tag_remap_tree(name, fields):
                src_tree = src[name]; out_tree = new_tree(name, src_tree)
                for data in src_tree.iterate(library="np", step_size=STEP):
                    keep = np.ones(len(next(iter(data.values()))), dtype=bool)
                    for field in fields:
                        old = data[field]; new = remap(old, tag_map)
                        keep &= (old < 0) | (new >= 0); data[field] = new
                    out_tree.extend({k:v[keep] for k,v in data.items()})
            tag_remap_tree("BurstV32/coincidences", ("first", "second", "third"))
            tag_remap_tree("BurstV32/cross_method", ("threshold_tag", "matched_tag"))
            parent_src = src["BurstV32/threshold_parents"]; parent_out = new_tree("BurstV32/threshold_parents", parent_src)
            for data in parent_src.iterate(library="np", step_size=STEP):
                keep = keep_episode[data["candidate"]]
                result = {k:v[keep].copy() for k,v in data.items()}
                result["candidate"] = episode_map[result["candidate"]]
                if r4:
                    result["parent_3rms"] = remap(result["parent_3rms"], episode_map)
                else:
                    result["parent_3rms"] = np.full(len(result["candidate"]), -1, dtype=np.int64)
                parent_out.extend(result)
            tuple_src = src["BurstV32/threshold_coincidences"]; tuple_out = new_tree("BurstV32/threshold_coincidences", tuple_src)
            for data in tuple_src.iterate(library="np", step_size=STEP):
                keep = np.ones(len(data["rms_multiple"]), dtype=bool) if r4 else data["rms_multiple"] >= 5
                result = {k:v[keep].copy() for k,v in data.items()}
                for field in ("first", "second", "third"): result[field] = remap(result[field], episode_map)
                result["cluster"] = remap(result["cluster"], cluster_map)
                keep2 = result["cluster"] >= 0
                tuple_out.extend({k:v[keep2] for k,v in result.items()})
            cluster_out = new_tree("BurstV32/threshold_clusters", cluster_src); pos = 0
            for data in cluster_src.iterate(library="np", step_size=STEP):
                end = pos + len(data["threshold_mask"]); keep = keep_cluster[pos:end]
                result = {k:v[keep].copy() for k,v in data.items()}
                result["threshold_mask"] = cluster_mask[pos:end][keep]
                cluster_out.extend(result); pos = end
            background_src = src["BurstV32/threshold_background"]
            write_copy(background_src, new_tree("BurstV32/threshold_background", background_src))
            agg = build_3rms_aggregate(threshold_src, tuple_src, live_time)
            write_tree(dirs["BurstV32"], "3rms_aggregate", {k:agg[k] for k in agg.dtype.names})
            random_catalog_out = {k: v[random_keep].copy() for k, v in random_catalog.items()}
            random_adc = src["revision3/random_noise_adc"].arrays(library="np")["value"]
            selected_adc = select_random_payload(random_catalog, random_adc, random_keep, interval_samples=random_samples)
            random_catalog_out["adc_offset"] = np.arange(int(random_keep.sum()), dtype=np.int64)*random_samples
            write_tree(dirs["revision3"], "random_noise_catalog", random_catalog_out)
            write_array_tree(dirs["revision3"], "random_noise_adc", "value", selected_adc)
            attrs = json.loads(str(src["revision3/Attributes"]))
            attrs["random_source_intervals"] = int(len(random_keep))
            attrs["random_valid_intervals"] = int(random_keep.sum())
            attrs["random_partial_intervals_excluded"] = int((~random_keep).sum())
            attrs["random_normalization_policy"] = "one 1 ms interval per complete segment second; source partial intervals excluded"
            dirs["revision3"]["Attributes"] = json.dumps(attrs, sort_keys=True)
            dirs["BurstV32"]["schema"] = json.dumps(new_schema, sort_keys=True)
            dirs["BurstV32"]["policy"] = json.dumps(policy, sort_keys=True)
    return policy

def main():
    p = argparse.ArgumentParser(); p.add_argument("source", type=Path); p.add_argument("target", type=Path); p.add_argument("--run", type=int, required=True)
    a = p.parse_args(); print(json.dumps({"policy": project(a.source, a.target, a.run), "output": {"bytes": a.target.stat().st_size, "sha256": sha256(a.target)}}, indent=2))
if __name__ == "__main__": main()

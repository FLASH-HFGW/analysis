"""Build an isolated experimental ROOT extension from staged MIDAS and ROOT v3.1."""
import argparse
from itertools import groupby, islice
import json
import os
from pathlib import Path
import resource
import shutil
import tempfile
import time

import numpy as np

from analyze_midas_iq_v3 import decode
from iq_candidate_spool import CandidateSpool
from iq_burst_filter import Episodes, ImpulseFilter, MODES, coincidences
from iq_threshold_coincidences import threshold_coincidences
from iq_root import assert_equal_datasets, load_root

NO_SNIPPET = -1
RETENTION = ("matched", "high-threshold", "threshold-coincidences")
RETENTION_CHOICES = (*RETENTION, "all-threshold")
WAVEFORM_POLICIES = {"FULL": RETENTION, "COMPACT": ("matched", "high-threshold")}


def blocks(source, timing, metadata, profile):
    from midas.file_reader import MidasFile

    with MidasFile(str(source), use_numpy=True) as reader:
        odb = reader.get_bor_odb_dump().data
        adc = odb["Equipment"]["NetBox"]["Settings"]
        lo = odb["Equipment"]["LocalOscill"]["Variables"]
        if (adc != json.loads(metadata["bor_settings_json"]) or
            lo != json.loads(metadata["bor_lo_json"]) or
            int(odb["Runinfo"]["Run number"]) != metadata["run_number"]):
            raise ValueError("MIDAS BOR differs from v3.1")
        events = iter(reader)
        for row in timing:
            started = time.perf_counter()
            event = next(events, None)
            while event is not None and event.header.event_id != 1:
                event = next(events, None)
            profile["raw_read_s"] += time.perf_counter() - started
            if event is None or event.header.serial_number != row["serial"]:
                raise ValueError("digitizer event inventory differs from v3.1")
            started = time.perf_counter()
            layout, channels = decode(event.banks)
            if layout != metadata["midas_layout"] or len(channels[0]) != row["samples"]:
                raise ValueError("digitizer layout differs from v3.1")
            words = np.stack(channels[:6])
            profile["decode_s"] += time.perf_counter() - started
            yield int(row["segment"]), int(row["received_index"]), words


def extend(file, path, columns):
    started = time.perf_counter()
    tree = file.mktree(path, {name: data.dtype for name, data in columns.items()})
    if len(next(iter(columns.values()))):
        tree.extend(columns)
    return time.perf_counter() - started


def columns(rows, fields):
    array = np.array(rows, dtype=fields)
    return {name: array[name] for name in array.dtype.names}


def segment_bounds(timing):
    return {int(seg): (int(rows[0]["received_index"]),
                       int(rows[-1]["received_index"] + rows[-1]["samples"]))
            for seg, group in groupby(timing, lambda row: row["segment"])
            for rows in [list(group)]}


def scan(source, timing, meta, stats, config, fs, args, profile, decoded=None, candidate_spool=None,
         inherited=None, measured=None, catalog_dir=None):
    pairs = json.loads(meta["pairs_json"])
    scale = np.array(json.loads(meta["bor_settings_json"])["Channel_range_mV"]) * (0.002 / 65535)
    if catalog_dir is None:
        sinks = [None] * len(MODES)
        matched = []
    else:
        from iq_v32_catalog import EPISODE, MATCHED, EpisodeRows, Rows
        sinks = [EpisodeRows(catalog_dir, mode) for mode in range(len(MODES))]
        matched = Rows(catalog_dir, MATCHED)
    detectors = [Episodes(stats[m]["ac_rms_V"], sink) for m,sink in zip(MODES,sinks)]
    filters = {}
    diagnostics = {}
    distance = max(1, round(args.dead_us * 1e-6 * fs))
    retain = getattr(args, "retain", RETENTION)
    spool_cut = (3 if "threshold-coincidences" in retain or "all-threshold" in retain
                 else 5 if "high-threshold" in retain else None)

    def voltage(words, mode):
        i, q = pairs[mode]
        mean = complex(stats[mode]["mean_I_V"], -stats[mode]["mean_Qhardware_V"])
        return (words[i] * scale[i] - 1j * words[q] * scale[q] - mean).astype(np.complex64)

    revision3 = bool(getattr(args, "revision3", False))
    if revision3:
        required = ("template_decay_multiples", "psd_floor_relative_to_median", "welch_nfft")
        missing = [name for name in required if name not in vars(args)]
        if missing:
            raise ValueError("Revision 3 matched-filter configuration missing: " + ", ".join(missing))
        if (not np.isfinite(float(args.template_decay_multiples))
                or float(args.template_decay_multiples) <= 0
                or not np.isfinite(float(args.psd_floor_relative_to_median))
                or float(args.psd_floor_relative_to_median) <= 0
                or int(args.welch_nfft) != args.welch_nfft
                or int(args.welch_nfft) <= 0):
            raise ValueError("Revision 3 matched-filter configuration has invalid type or range")
        filter_options = dict(
            template_decay_multiples=float(args.template_decay_multiples),
            psd_floor_relative_to_median=float(args.psd_floor_relative_to_median),
            welch_nfft=int(args.welch_nfft))
    else:
        filter_options = {}
    stream = blocks(source, timing, meta, profile) if decoded is None else decoded
    for segment_number, (segment, seq) in enumerate(groupby(stream, key=lambda row: row[0])):
        warm = inherited if segment_number == 0 and inherited else {}
        _, start, current = next(seq)
        previous = current[:, :0]
        first_index = start
        training = current.shape[1] // 2
        def fit(mode):
            train = voltage(current[:, :training], mode)
            model = ImpulseFilter(train, fs, *config[mode], **filter_options)
            if measured is not None:
                model.training_peak_rms = float(np.max(abs(train))/detectors[MODES.index(mode)].rms)
                measured[segment, mode] = (first_index, training, model)
            return model

        for mode in MODES:
            begin = time.perf_counter()
            cpu = time.thread_time()
            filters[mode] = warm[mode] if mode in warm else fit(mode)
            diagnostics[segment, mode] = (first_index, 0 if mode in warm else training, filters[mode])
            profile["filter_s"] += time.perf_counter() - begin
            profile["filter_cpu_s"] = profile.get("filter_cpu_s", 0.) + time.thread_time() - cpu
        halo = max(f.radius for f in filters.values()) + distance + 1
        if training < halo:
            raise ValueError("digitizer block shorter than filter halo")

        def process(following):
            eligible = []
            for mode_index, mode in enumerate(MODES):
                begin = time.perf_counter()
                z = voltage(current, mode)
                amp = abs(z)
                detectors[mode_index].feed(amp, start, segment)
                if candidate_spool is not None and spool_cut is not None:
                    eligible.append(np.flatnonzero(amp > spool_cut * detectors[mode_index].rms))
                profile["threshold_s"] += time.perf_counter() - begin
                begin = time.perf_counter()
                cpu = time.thread_time()
                joined = np.concatenate((voltage(previous, mode), z, voltage(following, mode)))
                left = previous.shape[1]
                lo = max(left, halo, first_index + (0 if mode in warm else training) - start + left + halo)
                hi = min(left + len(z), len(joined) - halo)
                matched_indices = []
                if lo < hi:
                    for index, snr, amplitude, residual in filters[mode].search(
                            joined, lo, hi, args.trigger, distance):
                        matched_indices.append(index-left)
                        matched.append((segment, mode_index, start + index-left, snr,
                                        amplitude.real, amplitude.imag, np.angle(amplitude), residual))
                profile["filter_s"] += time.perf_counter() - begin
                profile["filter_cpu_s"] += time.thread_time() - cpu
                if candidate_spool is not None and "matched" in retain:
                    eligible.append(np.asarray(matched_indices, dtype=np.int64))
            if warm and start == first_index and measured is not None:
                begin, cpu = time.perf_counter(), time.thread_time()
                for mode in warm:
                    fit(mode)
                profile["filter_s"] += time.perf_counter()-begin
                profile["filter_cpu_s"] += time.thread_time()-cpu
            if candidate_spool is not None:
                candidate_spool.feed(segment, start, current, eligible or (np.empty(0, dtype=np.int64),))

        for _, next_start, following in seq:
            if next_start != start + current.shape[1] or following.shape[1] < halo:
                raise ValueError("invalid contiguous digitizer block")
            process(following[:, :halo])
            previous = current[:, -halo:]
            start, current = next_start, following
        process(current[:, :0])

    if candidate_spool is not None:
        candidate_spool.finish()
    if catalog_dir is None:
        threshold = [(row[0], mi, *row[1:]) for mi, detector in enumerate(detectors)
                     for row in detector.finish()]
    else:
        threshold = Rows(catalog_dir, EPISODE)
        for detector, sink in zip(detectors, sinks):
            for row in detector.pending.values():
                sink.append(row)
            threshold.append_array(sink.rows.array())
            sink.rows.close()
    return threshold, matched, diagnostics, scale


def associations(threshold, matched, width, bounds, fs):
    tags = [(seg, mode, peak, 0, i) for i, (seg, mode, cut, _, _, peak, _) in enumerate(threshold)
            if cut == 3]
    tags += [(seg, mode, peak, 1, i) for i, (seg, mode, peak, *_) in enumerate(matched)]
    tags.sort()
    rows, background = [], []
    # Retain local activity and within-mode correlations across methods.
    shift_base = max(2*width+1, round(fs * 0.000137))
    epoch = round(fs * 0.05)
    for segment, group in groupby(enumerate(tags), key=lambda item: item[1][0]):
        records = list(group)
        streams = [np.array(sorted((t, i) for i, (_, m, t, _, _) in records if m == mode),
                            dtype=np.int64).reshape(-1, 2) for mode in range(3)]
        rows.extend((segment, a, b, c, span) for a,b,c,span in coincidences(streams, width))
        start, stop = bounds[segment]
        for trial in range(1, 9):
            shifted = []
            for mode, stream in enumerate(streams):
                times, ids = stream.T
                base = start + (times-start)//epoch*epoch
                span = np.minimum(epoch, stop-base)
                times = base + (times-base + shift_base * trial * (mode**2)) % span
                shifted.append(np.column_stack((times, ids))[np.argsort(times)])
            counts = np.zeros((2, 3), dtype=np.int64)
            for a, b, c, _ in coincidences(shifted, width):
                methods = {tags[i][3] for i in (a,b,c) if i >= 0}
                counts[int(c >= 0), 2 if len(methods) > 1 else methods.pop()] += 1
            background.extend((segment, trial, i+2, j, count)
                              for i, line in enumerate(counts) for j, count in enumerate(line))
    cross = []
    for (segment, mode), group in groupby(enumerate(tags), key=lambda entry: entry[1][:2]):
        records = list(group)
        peaks = [(t, i) for i, (_, _, t, method, _) in records if method == 0]
        peaks = np.array(peaks, dtype=np.int64).reshape(-1, 2)
        for j, (_, _, t, method, _) in records:
            if method == 1:
                lo = np.searchsorted(peaks[:, 0], t-width)
                hi = np.searchsorted(peaks[:, 0], t+width, side="right")
                cross.extend((segment, mode, i, j, t-u) for u, i in peaks[lo:hi])
    return tags, rows, background, cross


def snippets(threshold, matched, bounds, pre, post, retention=RETENTION, tags=(), coincidences=()):
    retained = set()
    if "threshold-coincidences" in retention:
        for _, first, second, third, _ in coincidences:
            members = [tags[index] for index in (first, second, third) if index >= 0]
            if all(tag[3] == 0 for tag in members):
                retained.update(tag[4] for tag in members)
    requested = [(seg, peak, hi, 0, i) for i, (seg, _, cut, _, hi, peak, _) in enumerate(threshold)
                 if i in retained or "all-threshold" in retention
                 or ("high-threshold" in retention and cut >= 5)]
    if "matched" in retention:
        requested.extend((seg, peak, peak+1, 1, i) for i, (seg, _, peak, *_) in enumerate(matched))
    intervals = []
    references = [[NO_SNIPPET]*len(threshold), [NO_SNIPPET]*len(matched)]
    intervals_requested = [(seg, max(bounds[seg][0], peak-pre),
                            min(bounds[seg][1], max(hi, peak+post+1)), method, i)
                           for seg, peak, hi, method, i in requested]
    for seg, lo, hi, method, i in sorted(intervals_requested):
        if intervals and intervals[-1][0] == seg and intervals[-1][2] >= lo:
            _, first, last = intervals[-1]
            intervals[-1] = (seg, first, max(last, hi))
        else:
            intervals.append((seg, lo, hi))
        references[method][i] = len(intervals)-1
    return intervals, references


def spool_blocks(stream, spool, profile):
    """Cache native decoded words once and forward unchanged event-sized blocks."""
    for segment, start, words in stream:
        begin = time.perf_counter()
        if spool.tell() != start * 12:
            raise ValueError("decoded ADC spool is out of received-sample order")
        np.ascontiguousarray(words.T).tofile(spool)
        profile["spool_write_s"] += time.perf_counter()-begin
        yield segment, start, words


def snippets_from_spool(spool, intervals, profile):
    """Fetch only merged intervals, batching adjacent requests for ROOT."""
    pending = []
    size = 0
    for _, lo, hi in intervals:
        started = time.perf_counter()
        spool.seek(lo * 12)
        words = np.fromfile(spool, dtype=np.int16, count=(hi-lo)*6)
        if size + len(words) > 6 * 262144 and pending:
            # Exclude batch construction and ROOT writes from fetch timing.
            profile["spool_fetch_s"] += time.perf_counter()-started
            yield np.concatenate(pending).reshape(-1, 6).T
            started = time.perf_counter()
            pending, size = [], 0
        if len(words) != (hi-lo)*6:
            raise ValueError("incomplete decoded ADC spool")
        pending.append(words)
        size += len(words)
        profile["spool_fetch_s"] += time.perf_counter()-started
    if pending:
        yield np.concatenate(pending).reshape(-1, 6).T


def write_extension(path, source, timing, meta, scale, models, args, catalogs, profile, spool=None, by_threshold=None):
    import uproot

    threshold, matched, diagnostics, tags, coinc, background, cross, intervals, refs = catalogs
    def interval_rows():
        offset = 0
        for segment, lo, hi in intervals:
            yield segment, lo, hi, offset
            offset += hi-lo

    def with_refs(rows, references):
        for row, ref in zip(rows, references):
            yield (*row, ref)

    def write_rows(directory, name, rows, dtype):
        started = time.perf_counter()
        tree = directory.mktree(name, dict(dtype))
        rows = iter(rows)
        while True:
            batch = list(islice(rows, 65536))
            if not batch:
                break
            tree.extend(columns([tuple(row) for row in batch], dtype))
        profile["serialization_s"] += time.perf_counter()-started
        return tree.num_entries

    r5 = bool(getattr(args, "revision5", False))
    tables = [
        ("threshold", with_refs(threshold, refs[0]),
         "segment mode rms_multiple start stop peak peak_v snippet", 6, 1),
        ("matched", with_refs(matched, refs[1]),
         "segment mode arrival snr amplitude_real_v amplitude_imag_v phase_rad neighbor_residual snippet", 3, 5),
        ("cross_method", cross, ("segment mode threshold_candidate matched_candidate lag_samples"
                                  if r5 else "segment mode threshold_tag matched_tag lag_samples"), 5, 0),
        ("snippets", interval_rows(), "segment start stop adc_offset", 4, 0),
    ]
    if not r5:
        tables[2:2] = [("tags", tags, "segment mode sample method candidate", 5, 0),
                       ("coincidences", coinc, "segment first second third span", 5, 0),
                       ("accidentals", background, "segment trial multiplicity method count", 5, 0)]
    else:
        aggregate_rows = getattr(args, "aggregate_rows", ())
        tables.insert(2, ("threshold_aggregate", aggregate_rows,
                          "mode rms_multiple episodes above_samples duration_samples peak_sum_v peak_max_v live_time_s", 5, 3))
        tables.insert(3, ("coincidence_aggregate", getattr(args, "coincidence_aggregate", ()),
                          "mode_a mode_b rms_multiple window_us left_method right_method count", 3, 1))
    counts = {}
    with uproot.update(path) as file:
        out_cfg = getattr(args, "resolved_config", {}).get("output", {})
        codec = out_cfg.get("compression", "zstd"); level = int(out_cfg.get("compression_level", 4))
        compressors = {"none": None, "zlib": uproot.ZLIB(level), "zstd": uproot.ZSTD(level), "lz4": uproot.LZ4(level)}
        if codec not in compressors: raise ValueError(f"unsupported ROOT compression codec: {codec}")
        file.file.compression = compressors[codec]
        burst = file.mkdir("BurstV32")
        noise = burst.mkdir("noise")
        segments = {}
        for name, rows, fields, ints, floats in tables:
            fields = fields.split()
            dtype = ["i8"]*ints + ["f8"]*floats + ["i8"]*(len(fields)-ints-floats)
            counts[name] = write_rows(burst, name, rows, list(zip(fields, dtype)))
        if by_threshold is not None:
            parents, tuples, clusters, shifted = by_threshold
            diagnostics_tables = (
                ("threshold_parents", enumerate(parents), "candidate parent_3rms"),
                ("threshold_coincidences", tuples,
                 "segment window_us window_samples rms_multiple first second third span mode_mask pair_in_triple cluster"),
                ("threshold_clusters", clusters, "segment window_us window_samples first_peak last_peak mode_mask threshold_mask"),
                ("threshold_background", shifted,
                 "segment window_us window_samples rms_multiple trial mode_mask count excluding_pairs_in_triples"),
            )
            for name, rows, fields in diagnostics_tables:
                dtype = [(field, "f8" if field == "window_us" else "i8") for field in fields.split()]
                counts[name] = write_rows(burst, name, rows, dtype)
        begin = time.perf_counter()
        for (segment, mode), (start, length, model) in diagnostics.items():
            if segment not in segments:
                segments[segment] = noise.mkdir(str(segment))
            directory = segments[segment].mkdir(mode)
            extend(directory, "psd", {"v2_per_hz": model.psd})
            extend(directory, "kernel", {"real": model.kernel.real, "imag": model.kernel.imag})
            directory["model"] = json.dumps(dict(
                center_hz=models[mode][0], decay_s=models[mode][1], training_start=start,
                training_samples=length, psd_floor=model.floor, sigma_v=model.sigma,
                radius=model.radius, kind="provisional causal exponential ringdown",
                template_decay_multiples=float(args.template_decay_multiples),
                psd_floor_relative_to_median=float(args.psd_floor_relative_to_median),
                welch_nfft=int(args.welch_nfft)))
        r4 = bool(getattr(args, "revision4", False))
        schema_version = args.resolved_config.get("schema", "root-v32-production-3")
        policy_id = args.resolved_config.get("output", {}).get("policy",
                                                               "3.2-production-revision3")
        archive_bin_hz = float(args.resolved_config.get("spectra", {}).get(
            "archive_bin_hz", args.resolved_config.get("spectra", {}).get("mean_bin_hz", 10)))
        burst["schema"] = json.dumps(dict(
            version=schema_version, policy=policy_id, fs_hz=float(meta["fs_hz"]), modes=MODES,
            iq_convention=meta["iq_convention"], scale_v_per_count=scale.tolist(),
            channel_pairs=json.loads(meta["pairs_json"]), timing="received sample ordinal",
            spectral_psd=dict(
                kind="mean_incoherent_bilateral_psd", unit="V^2/Hz",
                input_grid_hz=float(args.revision3_psd_coverage["input_bin_hz"]),
                bin_width_hz=archive_bin_hz,
                complete_windows=int(args.revision3_psd_coverage["complete_windows"]),
                samples_used=int(args.revision3_psd_coverage["samples_used"]),
                samples_per_window=int(args.revision3_psd_coverage["samples_per_window"]),
                frequency_first_hz=-float(meta["fs_hz"])/2,
                frequency_last_hz=float(meta["fs_hz"])/2-archive_bin_hz,
                bin_count=int(round(float(meta["fs_hz"]) / archive_bin_hz)),
                normalization=dict(
                    fft="complex FFT divided by input window sample count",
                    power="absolute square before incoherent window mean",
                    rebin="width-weighted mean of input PSD densities",
                    accumulation_dtype="float64",
                    storage_dtype=args.resolved_config["spectra"]["storage_dtype"])),
            raw_adler32=args.raw_adler32, trigger=args.trigger, dead_us=args.dead_us,
            pre_us=args.pre_us, post_us=args.post_us, coincidence_us=args.coincidence_us,
            retention=(["matched", "matched-only-waveforms", "threshold-catalogs-all"]
                       if r4 else list(getattr(args, "retain", RETENTION))),
            threshold_waveform_requests=False if r4 else True, missing_snippet=NO_SNIPPET,
            waveform_source=("adaptive retained-interval store" if getattr(args, "adaptive_streaming", False)
                             else "candidate-adjacent decoded spool" if isinstance(spool, CandidateSpool)
                             else "decoded scratch spool" if spool is not None else "MIDAS replay"),
            threshold_rms_multiples=list(getattr(args, "rms_multiples", getattr(args, "catalog_thresholds", (3, 5, 7)))),
            adaptive_noise_rejection_rms=float(getattr(args, "adaptive_noise_rejection_rms", 3)),
            adaptive_selection_policy=("adaptive-causal-v1" if getattr(args, "adaptive_streaming", False) else None),
            spectral_archive=("native 1 Hz run-averaged rectangular PSD; 10 Hz and 305.17578125 Hz products are derived offline"
                             if r4 else "Revision 3 archived PSD")))
        tree = burst.mktree("adc", {f"ch{i}": np.dtype("int16") for i in range(6)})
        profile["serialization_s"] += time.perf_counter()-begin
        if spool is not None:
            for words in (spool.fetch(intervals) if hasattr(spool, "fetch")
                          else snippets_from_spool(spool, intervals, profile)):
                begin = time.perf_counter()
                tree.extend({f"ch{i}": words[i] for i in range(6)})
                profile["snippet_write_s"] += time.perf_counter()-begin
        elif intervals:
            starts = np.array([lo for _, lo, _ in intervals])
            ends = np.array([hi for _, _, hi in intervals])
            for _, start, words in blocks(source, timing, meta, profile):
                begin = time.perf_counter()
                stop = start + words.shape[1]
                lo = np.searchsorted(ends, start, side="right")
                hi = np.searchsorted(starts, stop)
                if lo < hi:
                    selection = np.concatenate([np.arange(max(start, a)-start, min(stop, b)-start)
                                                for a, b in zip(starts[lo:hi], ends[lo:hi])])
                    tree.extend({f"ch{i}": words[i, selection] for i in range(6)})
                profile["snippet_write_s"] += time.perf_counter()-begin
    return counts | {"adc": tree.num_entries}


def main():
    import uproot

    p = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "baseline", "output", "config"):
        p.add_argument(key, type=Path)
    p.add_argument("--raw-adler32", required=True, help="independently verified staged MIDAS checksum")
    for name, default in (("trigger", 6), ("dead-us", 8), ("pre-us", 16),
                          ("post-us", 24), ("coincidence-us", 2)):
        p.add_argument("--"+name, type=float, default=default)
    p.add_argument("--retain", nargs="*", choices=RETENTION_CHOICES, default=RETENTION,
                   help="waveform rules, or pass without values to omit all waveforms")
    p.add_argument("--replay-snippets", action="store_true",
                   help="reread MIDAS for waveforms instead of using decoded scratch space")
    p.add_argument("--full-spool", action="store_true", help="use the reference full decoded spool")
    args = p.parse_args()
    numeric = np.array([args.trigger, args.dead_us, args.pre_us, args.post_us, args.coincidence_us])
    if args.output.exists() or not np.all(np.isfinite(numeric) & (numeric > 0)):
        p.error("require a new output and finite positive parameters")
    wall, cpu = time.perf_counter(), time.process_time()
    identity = args.source.stat()
    with uproot.open(args.baseline) as file:
        root = load_root(file)
        meta = dict(root["metadata"].attrs)
        stats = {mode: dict(root["statistics/"+mode].attrs) for mode in MODES}
        timing = root["timing/digitizer_events"][:]
        coords = (json.loads(root["calibration"].attrs["nominal_coordinates_json"])
                  if "calibration" in root.objects else None)
    fs = meta["fs_hz"]
    config = json.loads(args.config.read_text())
    lo = json.loads(meta["bor_lo_json"])
    for key, value in config["lo"].items():
        if lo[key] != value:
            raise ValueError(f"template configuration differs from BOR at {key}")
    models = config["modes"]
    if (meta["run_number"] != config["run"] or fs != config["fs_hz"] or
        meta["iq_convention"] != "I-iQhardware" or identity.st_size != meta["source_size_bytes"] or
        set(models) != set(MODES) or any(8*model[1]*1e6 > args.post_us for model in models.values())):
        raise ValueError("template, snippets or RAW incompatible with baseline configuration")
    if coords and any(models[m][0] != coords["modes"][m]["center_digital_IQ_hz"] for m in MODES):
        raise ValueError("template center differs from BOR nominal coordinate")
    profile = dict.fromkeys(("raw_read_s", "decode_s", "threshold_s", "filter_s",
                            "coincidence_s", "snippet_plan_s", "snippet_write_s",
                            "serialization_s", "baseline_copy_s", "validation_s", "filter_cpu_s",
                            "spool_write_s", "spool_fetch_s"), 0.)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as directory:
        with tempfile.TemporaryFile(dir=directory) as scratch:
            spool = scratch if args.retain and not args.replay_snippets else None
            pre, post = round(args.pre_us*1e-6*fs), round(args.post_us*1e-6*fs)
            use_tiles = (spool is not None and not args.full_spool and len(timing)
                         and max(pre, post)+CandidateSpool.tile <= min(timing["samples"]))
            candidate_spool = CandidateSpool(spool, pre, post, profile) if use_tiles else None
            decoded = (spool_blocks(blocks(args.source, timing, meta, profile), spool, profile)
                       if spool is not None and not use_tiles else None)
            threshold, matched, diagnostic, scale = scan(args.source, timing, meta, stats, models, fs,
                                                         args, profile, decoded, candidate_spool)
            spool_bytes = spool.tell() if spool is not None else 0
            if candidate_spool is not None:
                spool = candidate_spool
            bounds = segment_bounds(timing)
            started = time.perf_counter()
            tags, coinc, bg, cross = associations(threshold, matched, round(args.coincidence_us * 1e-6 * fs), bounds, fs)
            by_threshold = threshold_coincidences(threshold, bounds, fs, args.coincidence_us)
            profile["coincidence_s"] = time.perf_counter() - started
            started = time.perf_counter()
            intervals, refs = snippets(threshold, matched, bounds, round(args.pre_us*1e-6*fs),
                                       round(args.post_us*1e-6*fs), args.retain, tags, coinc)
            if sum(hi-lo for _, lo, hi in intervals) >= sum(hi-lo for lo, hi in bounds.values()):
                raise ValueError("waveform requests cover the entire acquisition")
            profile["snippet_plan_s"] = time.perf_counter() - started
            path = Path(directory)/args.output.name
            started = time.perf_counter()
            shutil.copyfile(args.baseline, path)
            profile["baseline_copy_s"] = time.perf_counter() - started
            counts = write_extension(path, args.source, timing, meta, scale, models, args,
                                     (threshold, matched, diagnostic, tags, coinc, bg, cross, intervals, refs), profile, spool=spool, by_threshold=by_threshold)
            started = time.perf_counter()
            with uproot.open(args.baseline) as first, uproot.open(path) as second:
                original, product = load_root(first), load_root(second)
                if str(first["__iq_schema__"]) != str(second["__iq_schema__"]):
                    raise ValueError("baseline ROOT manifest changed")
                datasets = assert_equal_datasets(original, product,
                                                (p for p, obj in original.objects.items() if "dtype" in obj))
                sizes = {}
                for name, count in counts.items():
                    tree = second["BurstV32/"+name]
                    if tree.num_entries != count:
                        raise ValueError(f"extension row count differs at {name}")
                    sizes[name] = int(tree.compressed_bytes)
            after = args.source.stat()
            if (identity.st_ino, identity.st_size, identity.st_mtime_ns) != (
                    after.st_ino, after.st_size, after.st_mtime_ns):
                raise ValueError("RAW changed during reconstruction")
            os.link(path, args.output)
            profile["validation_s"] = time.perf_counter() - started
    print(json.dumps(dict(profile, extension_wall_s=time.perf_counter()-wall,
                          extension_cpu_s=time.process_time()-cpu,
                          extension_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          datasets_equal=datasets, counts=counts, tree_compressed_bytes=sizes, spool_bytes=spool_bytes,
                          file_bytes=args.output.stat().st_size), indent=2), flush=True)


if __name__ == "__main__":
    main()

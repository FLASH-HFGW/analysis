"""Experimental native ROOT reconstruction with one MIDAS decoding pass."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from queue import Full, Queue
from argparse import Namespace
import json
import os
from pathlib import Path
import resource
import subprocess
import tempfile
import time

import cramjam
import h5py
import numpy as np
import uproot

from analyze_midas_iq_v3 import process
from iq_burst_filter import MODES
from iq_candidate_spool import CandidateSpool
from iq_midas_aux import Archive, CapturingReader
from iq_noise_warm import chain_state, discover_predecessor, load_predecessor, record
from iq_root import assert_equal_datasets, convert, load_root, validate_roundtrip
from iq_v32_catalog import (association, direct_cross_method, primary_coincidence_aggregate, retained_intervals, threshold_association)
from iq_adaptive_stream import AdaptiveStreamer
from root_v32_config import load as load_config, resolved as resolve_config, POLICY
from root_v32_revision3 import Revision3Accumulator
from reconstruct_iq_v32 import WAVEFORM_POLICIES, scan, segment_bounds, write_extension


class DeferredADC:
    """Size-capped lossless frames containing only the six accepted ADC lanes."""

    frames_per_file = 16

    def __init__(self, path, limit, codec="byte-plane"):
        self.path = path
        self.path.mkdir()
        self.file = None
        self.limit = limit
        self.codec = codec
        self.frames = []
        self.bytes = 0
        self.peak = 0
        self.write_s = self.read_s = 0.

    def group_path(self, frame_index):
        return self.path/str(frame_index//self.frames_per_file)

    def append(self, segment, start, channels):
        begin = time.perf_counter()
        words = np.stack(channels).astype("<i2", copy=False)
        encoded_words = words
        if self.codec == "byte-plane":
            encoded_words = np.ascontiguousarray(words.view("u1").reshape(6, -1, 2).transpose(0, 2, 1))
        encoded = cramjam.zstd.compress(encoded_words, level=1)
        if self.bytes + len(encoded) > self.limit:
            raise ValueError(f"exact ADC scratch would exceed the {self.limit:,}-byte limit")
        if len(self.frames) % self.frames_per_file == 0:
            if self.file is not None:
                self.file.close()
            self.file = self.group_path(len(self.frames)).open("xb")
        self.file.write(memoryview(encoded))
        self.frames.append((segment, start, words.shape[1], len(encoded)))
        self.bytes += len(encoded)
        self.peak = self.bytes
        self.write_s += time.perf_counter()-begin

    def replay(self, candidate_bytes=lambda: 0):
        if self.file is not None:
            self.file.close()
            self.file = None
        remaining = self.bytes
        for first in range(0, len(self.frames), self.frames_per_file):
            path = self.group_path(first)
            with path.open("rb") as file:
                size_read = 0
                for segment, start, length, size in self.frames[first:first+self.frames_per_file]:
                    begin = time.perf_counter()
                    packed = file.read(size)
                    if len(packed) != size:
                        raise ValueError("truncated deferred ADC frame")
                    decoded = cramjam.zstd.decompress(packed, output_len=12*length)
                    if self.codec == "byte-plane":
                        planes = np.frombuffer(decoded, dtype="u1").reshape(6, 2, length)
                        words = np.ascontiguousarray(planes.transpose(0, 2, 1)).view("<i2").reshape(6, length)
                    else:
                        words = np.frombuffer(decoded, dtype="<i2").reshape(6, length)
                    size_read += size
                    self.read_s += time.perf_counter()-begin
                    yield segment, start, words
                    self.peak = max(self.peak, remaining + candidate_bytes())
            path.unlink()
            remaining -= size_read

    def close(self):
        if self.file is not None:
            self.file.close()
        for path in self.path.iterdir():
            path.unlink()
        self.path.rmdir()


def _write_r3_provenance(burst, config_json, resolved_config, config_digest,
                         run_number, first_expected_vna_run):
    """Write Revision 3 provenance through a live Uproot directory handle."""
    burst["config_input_json"] = config_json
    burst["config_resolved_json"] = json.dumps(resolved_config, sort_keys=True, separators=(",", ":"))
    burst["config_sha256"] = config_digest
    burst["vna_diagnostics"] = json.dumps({
        "policy": "diagnostic_only", "status": "not_applicable", "run": int(run_number),
        "reason": ("Run precedes configured first expected VNA run"
                    if int(run_number) < first_expected_vna_run
                    else "not extracted in this pilot")}, sort_keys=True)


def reference_state(reference):
    return (dict(reference["metadata"].attrs),
            {m: dict(reference["statistics/"+m].attrs) for m in MODES},
            reference["timing/digitizer_events"][:])


def certified_baseline(source, hdf, args, reference, models, profile, spool, inherited, measured):
    """Run the two scientific consumers with a two-block handoff and a final certificate check."""
    meta, stats, timing = reference_state(reference)
    queue = Queue(maxsize=2)
    accepted = 0

    def stream():
        yield from iter(queue.get, None)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(scan, None, timing, meta, stats, models, meta["fs_hz"],
                             args, profile, stream(), spool, inherited, measured, hdf.parent)

        def put(item):
            while not future.done():
                try:
                    queue.put(item, timeout=.1)
                    return
                except Full:
                    continue
            future.result()
            raise ValueError("burst consumer finished before MIDAS decoding")

        def consume(segment, start, channels):
            nonlocal accepted
            if accepted >= len(timing):
                raise ValueError("reference timing misses an accepted ADC event")
            row = timing[accepted]
            if (segment, start, len(channels[0])) != (
                    row["segment"], row["received_index"], row["samples"]):
                raise ValueError("reference timing differs from accepted ADC event")
            put((segment, start, np.stack(channels)))
            accepted += 1

        try:
            quality = baseline(source, hdf, args, consume, reference)
        finally:
            if not future.done():
                put(None)
        catalog = future.result()
    if accepted != len(timing):
        raise ValueError("reference ADC inventory differs from acquisition")
    with h5py.File(hdf) as file:
        for key in ("fs_hz", "iq_convention", "pairs_json", "bor_settings_json", "bor_lo_json"):
            if file["metadata"].attrs[key] != meta[key]:
                raise ValueError(f"reference certificate differs at {key}")
        for mode in MODES:
            for field in ("mean_I_V", "mean_Qhardware_V", "ac_rms_V"):
                current = np.asarray(file["statistics/"+mode].attrs[field], dtype="<f8")
                certified = np.asarray(stats[mode][field], dtype="<f8")
                if current.tobytes() != certified.tobytes():
                    raise ValueError(f"reference certificate differs for {mode}/{field}")
    return quality, catalog


def baseline(source, path, args, callback, reference, *, on_adc_config=None):
    options = Namespace(source=source, output=path, split_pairs=args.split_pairs,
                        product="compact", bin_hz=args.revision3_bin_hz, max_psd=False, band=[],
                        band_product="psd", compression=None, thresholds=list(getattr(args, "rms_multiples", getattr(args, "aggregate_thresholds", (3, 5, 7)))),
                        max_events=args.max_events, software_commit=args.software_commit,
                        archive_midas_aux=args.max_events is None, workers=1, revision3=True, revision4=getattr(args, "revision4", False))
    with h5py.File(path, "w") as out:
        archive = Archive(out) if options.archive_midas_aux else None
        if archive is None:
            from midas.file_reader import MidasFile
            reader = MidasFile(str(source), use_numpy=True)
        else:
            reader = CapturingReader(str(source), archive)
        with reader:
            odb = reader.get_bor_odb_dump().data
            process(reader, odb, out, options, on_adc=callback, on_adc_config=on_adc_config)
        meta = out["metadata"].attrs
        meta.update(source=str(source.resolve()), source_size_bytes=source.stat().st_size,
                    source_mtime_ns=source.stat().st_mtime_ns, software_commit=args.software_commit)
        quality = out["quality"].attrs
        count = len(out["timing/windows"])
        if not count or quality["aggregation_max_relative_error"] > 1e-6 or any(
                (not options.revision3 and len(out["spectra"][mode].get("window_psd", [])) != count)
                or len(out["statistics"][mode]) != count
                or not np.all(out["statistics"][mode]["parseval_relative_error"] < 1e-5)
                for mode in MODES):
            raise ValueError("baseline failed window-count or Parseval validation")
        if archive is not None:
            archive.finish(meta, quality["saw_eor"])
            from iq_root_worker import group_complete
            group_complete(out)
            calibration = out["calibration"].attrs
            unresolved = "External calibration references unresolved in isolated reconstruction"
            calibration["external_references_json"] = (
                reference["calibration"].attrs.get("external_references_json", "[]") if reference is not None else "[]")
            calibration["external_reference_policy"] = (
                reference["calibration"].attrs.get("external_reference_policy", unresolved)
                if reference is not None else unresolved)
            provenance = out.create_group("provenance")
            provenance.attrs.update(raw_url=args.raw_url, raw_size=meta["source_size_bytes"],
                                    root_schema_version=str(getattr(args, "resolved_config", {}).get("schema", "root-v32-production-3")), software_commit=args.software_commit)
        return dict(quality)


R3_MODES = ("TM010", "TM011", "TM012")


def _r3_removed(name):
    return name.startswith("short_psd/") or (
        name.startswith("spectra/") and name.endswith("/window_psd")
    )


def _r3_transformed(name):
    return name in {
        "spectra/window_bin_edges_hz", "spectra/window_bin_width_hz",
        *(f"spectra/{mode}/mean_psd" for mode in R3_MODES),
    }


def _validate_r3_spectra(reference, current, bin_hz):
    """Check the sole native spectral reduction authorized by Revision 3."""
    old_edges = np.asarray(reference["spectra/window_bin_edges_hz"][:])
    edges = np.asarray(current["spectra/window_bin_edges_hz"][:])
    old_widths = np.asarray(reference["spectra/window_bin_width_hz"][:])
    widths = np.asarray(current["spectra/window_bin_width_hz"][:])
    input_bin_hz = float(reference["spectra"].attrs["frequency_spacing_hz"])
    ratio = float(bin_hz) / input_bin_hz
    factor = int(round(ratio))
    fs = float(reference["metadata"].attrs["fs_hz"])
    if (old_edges.ndim != edges.ndim or old_edges.size != old_widths.size + 1
            or not np.isclose(ratio, factor) or factor < 1
            or edges.size != (old_widths.size // factor) + 1):
        raise ValueError("Revision 3 PSD edge coverage is incompatible with configured rebinning")
    expected_edges = old_edges[::factor]
    if expected_edges[-1] != old_edges[-1]:
        expected_edges = np.r_[expected_edges, old_edges[-1]]
    if expected_edges.size != edges.size or not np.array_equal(edges, expected_edges):
        raise ValueError("Revision 3 PSD bin edges changed unexpectedly")
    if not np.all(widths == bin_hz) or not np.all(old_widths == input_bin_hz):
        raise ValueError("Revision 3 PSD bin widths are inconsistent with the configured grids")
    if not np.isclose(edges[-1] - edges[0], fs):
        raise ValueError("Revision 3 PSD does not cover the complete bilateral Nyquist band")
    for mode in R3_MODES:
        name = f"spectra/{mode}/mean_psd"
        old = np.asarray(reference[name][:])
        new = np.asarray(current[name][:])
        if old.ndim != 1 or old.size % factor or new.shape != (old.size // factor,):
            raise ValueError(f"Revision 3 mean PSD shape invalid for {mode}")
        if new.dtype != np.dtype("<f4"):
            raise ValueError(f"Revision 3 mean PSD dtype invalid for {mode}")
        expected = old.reshape(-1, factor).mean(axis=1, dtype=np.float64)
        np.testing.assert_allclose(new, expected, rtol=3e-6, atol=1e-12,
                                   err_msg=f"Revision 3 mean PSD rebin differs for {mode}")
        if not np.all(np.isfinite(new)) or np.any(new < 0):
            raise ValueError(f"Revision 3 mean PSD values invalid for {mode}")
        old_power = np.sum(old.astype(np.float64) * old_widths)
        new_power = np.sum(new.astype(np.float64) * widths)
        if not np.isclose(old_power, new_power, rtol=3e-6, atol=1e-18):
            raise ValueError(f"Revision 3 PSD power is not conserved for {mode}")
        if current[name].attrs.get("unit") != "V^2/Hz":
            raise ValueError(f"Revision 3 PSD unit missing for {mode}")


def _r3_inventory_contract(reference_names, current_names):
    allowed = {p for p in reference_names if not _r3_removed(p)}
    if set(current_names) != allowed:
        raise ValueError(
            "Revision 3 baseline dataset inventory changed: "
            f"missing={sorted(allowed - set(current_names))} "
            f"extra={sorted(set(current_names) - allowed)}"
        )
    return sorted(p for p in allowed if not _r3_transformed(p))


def validate_baseline(path, reference, bin_hz):
    with uproot.open(path) as file:
        current = load_root(file)
        names = {p for p, obj in current.objects.items() if "dtype" in obj}
        if reference is not None:
            reference_names = {p for p, obj in reference.objects.items() if "dtype" in obj}
            unchanged = _r3_inventory_contract(reference_names, names)
            count = assert_equal_datasets(reference, current, unchanged)
            _validate_r3_spectra(reference, current, bin_hz)
            return count + sum(1 for p in names if _r3_transformed(p))
        return len(names)


def noise_state(root, models, args):
    try:
        state = chain_state(root, models)
    except (ValueError, KeyError, TypeError) as exc:
        return None, {}, dict(status="newly estimated", rejection=f"incomplete chain evidence: {exc}")
    run = int(root["metadata"].attrs["run_number"])
    if args.predecessor:
        chosen, info = load_predecessor(args.predecessor, run, state, models)
    elif args.noise_directory:
        chosen, info = discover_predecessor(args.noise_directory, run, state, models)
    else:
        chosen, info = {}, dict(status="newly estimated", rejection="no predecessor supplied")
    return state, chosen, info


def record_worker_phase(name):
    marker = os.environ.get("FLASH_V32_PHASE_FILE")
    if marker:
        Path(marker).write_text(name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "output", "config"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--reference", type=Path, help="validated v3.1 comparison and archived file references")
    parser.add_argument("--certify-reference", action="store_true",
                        help="stream using an exact same-acquisition normalization certificate")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--predecessor", type=Path, help="versioned predecessor PSD record")
    selection.add_argument("--noise-directory", type=Path, help="search for compatible runNNNNN-noise.json records")
    parser.add_argument("--export-noise", type=Path, help="new file for validated in-run PSD measurements")
    parser.add_argument("--raw-adler32", required=True)
    parser.add_argument("--raw-url", default="")
    parser.add_argument("--waveform-policy", type=str.upper, choices=WAVEFORM_POLICIES, default="FULL")
    parser.add_argument("--deferred-codec", choices=("byte-plane", "word"), default="byte-plane")
    parser.add_argument("--scratch-limit-gib", type=float, default=None, help="override config processing.max_scratch_gib")
    parser.add_argument("--max-events", type=int)
    parser.add_argument("--software-commit", help="Commit of the immutable worker source bundle")
    parser.add_argument("--trigger", type=float, default=6.)
    parser.add_argument("--split-pairs", type=json.loads,
                        default={mode: [2*i, 2*i+1] for i, mode in enumerate(MODES)})
    args = parser.parse_args()
    if args.output.exists() or not np.isfinite(args.trigger) or args.trigger <= 0 or (args.max_events is not None and args.max_events < 1):
        parser.error("require a new output and positive finite trigger")
    if args.export_noise and (args.max_events or args.export_noise.exists()):
        parser.error("noise export requires a full acquisition and a new path")
    if args.certify_reference and args.reference is None:
        parser.error("--certify-reference requires --reference")
    args.dead_us, args.pre_us, args.post_us, args.coincidence_us = 8, 16, 24, 2
    args.retain = WAVEFORM_POLICIES[args.waveform_policy]
    args.software_commit = args.software_commit or subprocess.check_output(
        ["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "HEAD"], text=True).strip()
    identity = args.source.stat()
    wall, cpu = time.perf_counter(), time.process_time()
    config, config_json, config_digest = load_config(args.config)
    if args.scratch_limit_gib is None:
        args.scratch_limit_gib = config["processing"]["max_scratch_gib"]
    args.revision3_bin_hz = config["spectra"].get("archive_bin_hz", config["spectra"].get("mean_bin_hz", 1))
    if not np.isfinite(args.scratch_limit_gib) or args.scratch_limit_gib <= 0:
        parser.error("config processing.max_scratch_gib or explicit scratch limit must be positive and finite")
    args.revision3 = True
    args.revision4 = config["schema"] in ("root-v32-production-4", "root-v32-production-5")
    args.revision5 = config["schema"] == "root-v32-production-5"
    args.rms_multiples = tuple(config["threshold"]["rms_multiples"]) if args.revision5 else tuple(config["threshold"].get("catalog_rms_multiples", (3, 5, 7)))
    args.catalog_thresholds = args.rms_multiples
    args.aggregate_thresholds = args.rms_multiples
    args.adaptive_noise_rejection_rms = config["threshold"].get("adaptive_noise_rejection_rms", 3)
    args.training_samples = int(config["processing"].get("training_samples", 0))
    args.adaptive_streaming = bool(config["processing"].get("adaptive_streaming", False))
    if args.revision5 and not args.adaptive_streaming:
        parser.error("Revision 5 requires adaptive_streaming=true")
    args.native_anomalies = bool(config["processing"].get("native_anomalies", True))
    args.template_decay_multiples = config["matched_filter"]["template_decay_multiples"]
    args.psd_floor_relative_to_median = config["matched_filter"]["psd_floor_relative_to_median"]
    args.welch_nfft = config["matched_filter"]["welch_nfft"]
    args.trigger = config["matched_filter"]["snr_threshold"]
    args.dead_us = config["matched_filter"]["local_max_radius_s"] * 1e6
    args.pre_us = config["event_snippets"]["pre_us"]
    args.post_us = config["event_snippets"]["post_us"]
    args.coincidence_us = config["coincidences"]["primary_window_us"]
    reference_file = uproot.open(args.reference) if args.reference else None
    try:
        reference = load_root(reference_file) if reference_file else None
        if reference is not None and (reference["metadata"].attrs["source_size_bytes"] != identity.st_size
                                      or ("run" in config and reference["metadata"].attrs["run_number"] != config["run"])):
            raise ValueError("baseline reference identity mismatch")
        if reference is not None and not args.raw_url and "provenance" in reference.objects:
            args.raw_url = reference["provenance"].attrs["raw_url"]

        with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
            temp = Path(temp)
            hdf, root = temp/"baseline.h5", temp/"result.root"
            profile = dict.fromkeys(("threshold_s", "filter_s", "filter_cpu_s", "coincidence_s",
                                    "spool_write_s", "spool_fetch_s", "serialization_s",
                                    "snippet_write_s"), 0.)
            models = None
            adc = None
            adaptive = AdaptiveStreamer(temp / "adaptive", config, args) if args.adaptive_streaming else None
            adaptive_store = None
            adaptive_catalog = None
            state, inherited, noise = None, {}, dict(status="newly estimated")
            measured = {}
            try:
                with tempfile.TemporaryFile(dir=temp) as scratch:
                    fs = config["spectra"]["sample_rate_hz"]
                    pre, post = round(args.pre_us*1e-6*fs), round(args.post_us*1e-6*fs)
                    spool = None if adaptive is not None else CandidateSpool(
                        scratch, pre, post, profile, int(args.scratch_limit_gib*2**30))
                    phase = time.perf_counter()
                    if args.certify_reference:
                        _, _, inventory = reference_state(reference)
                        if min(inventory["samples"]) < max(pre,post)+CandidateSpool.tile:
                            raise ValueError("reference block shorter than supported padding")
                        state, inherited, noise = noise_state(reference, models, args)
                        quality, catalog = certified_baseline(args.source, hdf, args, reference,
                                                              models, profile, spool, inherited, measured)
                    else:
                        if adaptive is not None:
                            record_worker_phase("adaptive-streaming-reconstruction")
                            accumulator_holder = []
                            def configure_adaptive(pairs, scale, fs_hz, coordinates):
                                adaptive.configure(pairs, scale, fs_hz, coordinates)
                                meta_for_accumulator = {
                                    "fs_hz": float(fs_hz),
                                    "pairs_json": json.dumps(pairs),
                                    "bor_settings_json": json.dumps({
                                        "Channel_range_mV": (np.asarray(scale[:6], dtype=float) /
                                                              (0.002 / 65535.0)).tolist()})}
                                accumulator_holder.append(Revision3Accumulator(
                                    meta_for_accumulator, config, int(config.get("run", 0))))
                            def consume_adaptive(segment, start, words):
                                adaptive.consume(segment, start, words)
                                if len(accumulator_holder) != 1:
                                    raise RuntimeError("adaptive accumulator was not configured before ADC callback")
                                accumulator_holder[0].feed(segment, start, words)
                            quality = baseline(args.source, hdf, args, consume_adaptive, reference,
                                               on_adc_config=configure_adaptive)
                            if len(accumulator_holder) != 1:
                                raise RuntimeError("adaptive accumulator configuration was not observed exactly once")
                            adaptive_accumulator = accumulator_holder[0]
                            threshold, matched, diagnostic, adaptive_store, adaptive_scale = adaptive.finish()
                            with h5py.File(hdf, "a") as accumulated:
                                adaptive_accumulator.finish(accumulated, threshold, matched)
                            args.aggregate_rows = adaptive.aggregate_rows
                            adaptive_catalog = (threshold, matched, diagnostic, adaptive_scale)
                        else:
                            adc = DeferredADC(temp/"deferred.zst", int(args.scratch_limit_gib*2**30), args.deferred_codec)
                            record_worker_phase("native-reconstruction")
                            quality = baseline(args.source, hdf, args, adc.append, reference)
                    baseline_wall = time.perf_counter()-phase
                    hdf_bytes = hdf.stat().st_size
                    with h5py.File(hdf) as file:
                        meta = dict(file["metadata"].attrs)
                        stats = {m: dict(file["statistics/"+m].attrs) for m in MODES}
                        timing = file["timing/digitizer_events"][:]
                        coords = (json.loads(file["calibration"].attrs["nominal_coordinates_json"])
                                  if "calibration" in file else None)
                        if not args.certify_reference:
                            state, inherited, noise = noise_state(file, models, args)
                    if int(quality["valid_windows"]) <= 0 or int(quality["spectral_samples"]) % int(quality["valid_windows"]):
                        raise ValueError("invalid PSD temporal coverage")
                    samples_per_window = int(quality["spectral_samples"]) // int(quality["valid_windows"])
                    args.revision3_psd_coverage = dict(
                        complete_windows=int(quality["valid_windows"]),
                        samples_used=int(quality["spectral_samples"]),
                        samples_per_window=samples_per_window,
                        input_bin_hz=float(meta["fs_hz"]) / samples_per_window)
                    lo = json.loads(meta["bor_lo_json"])
                    if coords is None or set(coords.get("modes", {})) != set(MODES):
                        raise ValueError("run-specific RF/LO coordinates are required for Revision 3")
                    models = {m: [coords["modes"][m]["center_digital_IQ_hz"],
                                  config["matched_filter"]["decay_times_s"][m]] for m in MODES}
                    if meta["run_number"] != int(config.get("run", meta["run_number"])) or fs != meta["fs_hz"]:
                        raise ValueError("acquisition does not match configured sample rate/run")
                    if any(8*models[m][1]*1e6 > args.post_us for m in MODES):
                        raise ValueError("snippet post-window is shorter than configured template support")
                    args.resolved_config = resolve_config(config, run=meta["run_number"], fs_hz=fs, lo=lo,
                                                         software_commit=args.software_commit)
                    # Keep the archived scalar dtype through SciPy's float32 Welch normalization.
                    fs = meta["fs_hz"]
                    if min(timing["samples"]) < max(pre,post)+CandidateSpool.tile:
                        raise ValueError("event block shorter than supported snippet padding")
                    deferred = dict(deferred_bytes=0, deferred_write_s=0., deferred_read_s=0.)
                    peak_deferred = 0
                    phase = time.perf_counter()
                    if adaptive is not None:
                        deferred_scan_s = 0.
                        peak_adc_scratch = adaptive_store.file.tell() if adaptive_store is not None else 0
                        deferred["candidate_spool_bytes"] = 0
                        deferred["adaptive_selected_adc_bytes"] = peak_adc_scratch
                        threshold, matched, diagnostic, scale = adaptive_catalog
                    elif adc is not None:
                        if [(a,b,c) for a,b,c,_ in adc.frames] != [
                            (row["segment"], row["received_index"], row["samples"]) for row in timing
                        ]:
                            raise ValueError("deferred frames differ from accepted event inventory")
                        accumulator = Revision3Accumulator(meta, config, meta["run_number"])
                        accumulator.means = {m: complex(stats[m]["mean_I_V"], -stats[m]["mean_Qhardware_V"]) for m in MODES}
                        def decoded_with_statistics():
                            for item in adc.replay(scratch.tell):
                                accumulator.feed(item[0], item[1], item[2])
                                yield item
                        record_worker_phase("deferred-adc-replay")
                        catalog = scan(None, timing, meta, stats, models, fs, args, profile,
                                       decoded=decoded_with_statistics(), candidate_spool=spool,
                                       inherited=inherited, measured=measured, catalog_dir=temp)
                        with h5py.File(hdf, "a") as accumulated:
                            accumulator.finish(accumulated, catalog[0], catalog[1])
                        deferred.update(deferred_bytes=adc.bytes, deferred_write_s=adc.write_s,
                                        deferred_read_s=adc.read_s)
                        peak_deferred = adc.peak
                        adc.close()
                        adc = None
                    if adaptive is None:
                        deferred_scan_s = time.perf_counter()-phase
                        peak_adc_scratch = max(peak_deferred, scratch.tell())
                        deferred["candidate_spool_bytes"] = scratch.tell()
                        threshold, matched, diagnostic, scale = catalog
                    bounds = segment_bounds(timing)
                    phase = time.perf_counter()
                    record_worker_phase("catalog-association")
                    if args.revision5:
                        # Revision 5 does not materialize redundant threshold-derived catalogs.
                        tags, coinc, bg, cross, tiers = [], [], [], [], None
                        cross = direct_cross_method(temp, threshold, matched, round(args.coincidence_us * 1e-6 * fs))
                        args.coincidence_aggregate = primary_coincidence_aggregate(
                            threshold, matched, fs, config["coincidences"]["windows_us"])
                    else:
                        tags, coinc, bg, cross = association(temp, threshold, matched, bounds, fs, round(args.coincidence_us * 1e-6 * fs))
                        tiers = threshold_association(temp, threshold, bounds, fs)
                    profile["coincidence_s"] = time.perf_counter()-phase
                    phase = time.perf_counter()
                    interval_retention = ("matched",) if args.revision4 else args.retain
                    intervals, refs = retained_intervals(temp, threshold, matched, bounds, pre, post,
                                                          interval_retention, tags, coinc)
                    if sum(hi-lo for _, lo, hi in intervals) >= sum(hi-lo for lo, hi in bounds.values()):
                        raise ValueError("waveform requests cover the entire acquisition")
                    finalize_s = time.perf_counter()-phase
                    phase = time.perf_counter()
                    record_worker_phase("native-root-serialization")
                    convert(hdf, root, "zstd", native=True)
                    baseline_root_write_s = time.perf_counter()-phase
                    phase = time.perf_counter()
                    validate_roundtrip(hdf, root)
                    count = validate_baseline(root, reference,
                                              float(args.resolved_config["spectra"].get("archive_bin_hz", args.resolved_config["spectra"].get("mean_bin_hz", 1))))
                    baseline_check_s = time.perf_counter()-phase
                    record_worker_phase("burst-extension-serialization")
                    counts = write_extension(root, None, timing, meta, scale, models, args,
                                             (threshold, matched, diagnostic, tags, coinc, bg,
                                              cross, intervals, refs), profile,
                                             adaptive_store if adaptive is not None else spool, tiers)
                    phase = time.perf_counter()
                    with uproot.update(root) as result:
                        burst = result["BurstV32"]
                        burst["reconstruction"] = json.dumps(dict(
                            midas_passes=1, certified_reference=args.certify_reference,
                            adaptive_streaming=bool(args.adaptive_streaming),
                            adaptive_policy=("adaptive-causal-v1" if args.adaptive_streaming else None),
                            deferred_codec=args.deferred_codec if not args.certify_reference else None,
                            adc_scratch_peak=peak_adc_scratch, noise=noise,
                            applied_by_segment={str(seg): ("inherited" if inherited and seg == min(
                                s for s,_ in diagnostic) else "newly estimated")
                                                for seg,_ in diagnostic}))
                        if inherited:
                            local = burst.mkdir("current_noise_measurement")
                            for (seg, mode), (start, length, model) in measured.items():
                                tree = local.mktree(f"{seg}_{mode}", {"v2_per_hz": model.psd.dtype})
                                tree.extend({"v2_per_hz": model.psd})
                                local[f"{seg}_{mode}_provenance"] = json.dumps(dict(
                                    training_start=start, training_samples=length,
                                    sigma_v=model.sigma, training_peak_rms=model.training_peak_rms, applied=False))
                        _write_r3_provenance(
                            burst, config_json, args.resolved_config, config_digest,
                            meta["run_number"], config["vna_validation"]["first_expected_run"])
                    profile["serialization_s"] += time.perf_counter()-phase
                    phase = time.perf_counter()
                    with uproot.open(root) as result:
                        burst = result["BurstV32"]
                        if any(burst[k].num_entries != n for k,n in counts.items()):
                            raise ValueError("extension serialization row-count mismatch")
                    size = root.stat().st_size
                    catalog_bytes = sum(p.stat().st_size for p in temp.glob("catalog-*"))
                    total_scratch_peak = max(peak_adc_scratch,
                                             deferred["candidate_spool_bytes"]+size+catalog_bytes)+hdf_bytes
                    after = args.source.stat()
                    if (identity.st_ino,identity.st_size,identity.st_mtime_ns) != (
                            after.st_ino,after.st_size,after.st_mtime_ns):
                        raise ValueError("RAW changed during reconstruction")
                    os.link(root, args.output)
                    if adaptive_store is not None:
                        adaptive_store.close()
                    validation_s = baseline_check_s+time.perf_counter()-phase
                    if args.export_noise and state is not None:
                        with uproot.open(args.output) as result:
                            noise["export_sha256"] = record(load_root(result), args.export_noise,
                                                            models, measured, state, args.raw_adler32)
                    elif args.export_noise:
                        noise["export_rejection"] = "missing chain evidence"
            finally:
                if adc is not None:
                    adc.close()
    finally:
        if reference_file is not None:
            reference_file.close()
    print(json.dumps(dict(profile, **deferred, waveform_policy=args.waveform_policy, midas_passes=1, adc_scratch_peak=peak_adc_scratch,
                          temporary_bytes_peak=total_scratch_peak, baseline_wall_s=baseline_wall, deferred_scan_s=deferred_scan_s,
                          certified_reference=args.certify_reference, noise=noise, raw_read_s=float(quality["midas_read_s"]),
                          baseline_fft_s=float(quality["fft_s"]),
                          baseline_statistics_s=float(quality["statistics_s"]),
                          baseline_root_write_s=baseline_root_write_s,
                          threshold_and_snippet_finalize_s=finalize_s, validation_s=validation_s,
                          datasets_equal=count if args.reference else None, counts=counts,
                          wall_s=time.perf_counter()-wall, cpu_s=time.process_time()-cpu,
                          rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          file_bytes=size), indent=2))


if __name__ == "__main__":
    main()

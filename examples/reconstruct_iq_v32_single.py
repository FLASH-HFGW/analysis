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
from iq_v32_catalog import association, retained_intervals, threshold_association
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


def baseline(source, path, args, callback, reference):
    options = Namespace(source=source, output=path, split_pairs=args.split_pairs,
                        product="compact", bin_hz=100, max_psd=False, band=[],
                        band_product="psd", compression=None, thresholds=[4., 5., 6.],
                        max_events=args.max_events, software_commit=args.software_commit,
                        archive_midas_aux=args.max_events is None, workers=1)
    with h5py.File(path, "w") as out:
        archive = Archive(out) if options.archive_midas_aux else None
        if archive is None:
            from midas.file_reader import MidasFile
            reader = MidasFile(str(source), use_numpy=True)
        else:
            reader = CapturingReader(str(source), archive)
        with reader:
            odb = reader.get_bor_odb_dump().data
            process(reader, odb, out, options, on_adc=callback)
        meta = out["metadata"].attrs
        meta.update(source=str(source.resolve()), source_size_bytes=source.stat().st_size,
                    source_mtime_ns=source.stat().st_mtime_ns, software_commit=args.software_commit)
        quality = out["quality"].attrs
        count = len(out["timing/windows"])
        if not count or quality["aggregation_max_relative_error"] > 1e-6 or any(
                len(out["spectra"][mode]["window_psd"]) != count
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
                                    root_schema_version="3.1", software_commit=args.software_commit)
        return dict(quality)


def validate_baseline(path, reference):
    with uproot.open(path) as file:
        current = load_root(file)
        names = {p for p, obj in current.objects.items() if "dtype" in obj}
        if reference is not None:
            if names != {p for p, obj in reference.objects.items() if "dtype" in obj}:
                raise ValueError("baseline dataset inventory changed")
            return assert_equal_datasets(reference, current, sorted(names))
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
    parser.add_argument("--scratch-limit-gib", type=float, default=10.)
    parser.add_argument("--max-events", type=int)
    parser.add_argument("--software-commit", help="Commit of the immutable worker source bundle")
    parser.add_argument("--trigger", type=float, default=6.)
    parser.add_argument("--split-pairs", type=json.loads,
                        default={mode: [2*i, 2*i+1] for i, mode in enumerate(MODES)})
    args = parser.parse_args()
    if (args.output.exists() or not np.isfinite(args.scratch_limit_gib)
            or args.scratch_limit_gib <= 0 or not np.isfinite(args.trigger)
            or args.trigger <= 0 or (args.max_events is not None and args.max_events < 1)):
        parser.error("require a new output and positive finite scratch and trigger limits")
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
    config = json.loads(args.config.read_text())
    reference_file = uproot.open(args.reference) if args.reference else None
    try:
        reference = load_root(reference_file) if reference_file else None
        if reference is not None and (reference["metadata"].attrs["source_size_bytes"] != identity.st_size
                                      or reference["metadata"].attrs["run_number"] != config["run"]):
            raise ValueError("baseline reference identity mismatch")
        if reference is not None and not args.raw_url and "provenance" in reference.objects:
            args.raw_url = reference["provenance"].attrs["raw_url"]

        with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
            temp = Path(temp)
            hdf, root = temp/"baseline.h5", temp/"result.root"
            profile = dict.fromkeys(("threshold_s", "filter_s", "filter_cpu_s", "coincidence_s",
                                    "spool_write_s", "spool_fetch_s", "serialization_s",
                                    "snippet_write_s"), 0.)
            models = config["modes"]
            adc = None
            state, inherited, noise = None, {}, dict(status="newly estimated")
            measured = {}
            try:
                with tempfile.TemporaryFile(dir=temp) as scratch:
                    fs = config["fs_hz"]
                    pre, post = round(args.pre_us*1e-6*fs), round(args.post_us*1e-6*fs)
                    spool = CandidateSpool(scratch, pre, post, profile, int(args.scratch_limit_gib*2**30))
                    phase = time.perf_counter()
                    if args.certify_reference:
                        _, _, inventory = reference_state(reference)
                        if min(inventory["samples"]) < max(pre,post)+CandidateSpool.tile:
                            raise ValueError("reference block shorter than supported padding")
                        state, inherited, noise = noise_state(reference, models, args)
                        quality, catalog = certified_baseline(args.source, hdf, args, reference,
                                                              models, profile, spool, inherited, measured)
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
                    lo = json.loads(meta["bor_lo_json"])
                    if (meta["run_number"] != config["run"] or fs != meta["fs_hz"]
                        or set(models) != set(MODES)
                        or any(lo[k] != v for k, v in config["lo"].items())
                        or any(8*models[m][1]*1e6 > args.post_us for m in MODES)
                        or (coords and any(models[m][0] != coords["modes"][m]["center_digital_IQ_hz"]
                                           for m in MODES))):
                        raise ValueError("template configuration differs from acquisition")
                    # Keep the archived scalar dtype through SciPy's float32 Welch normalization.
                    fs = meta["fs_hz"]
                    if min(timing["samples"]) < max(pre,post)+CandidateSpool.tile:
                        raise ValueError("event block shorter than supported snippet padding")
                    deferred = dict(deferred_bytes=0, deferred_write_s=0., deferred_read_s=0.)
                    peak_deferred = 0
                    phase = time.perf_counter()
                    if adc is not None:
                        if [(a,b,c) for a,b,c,_ in adc.frames] != [
                            (row["segment"], row["received_index"], row["samples"]) for row in timing
                        ]:
                            raise ValueError("deferred frames differ from accepted event inventory")
                        record_worker_phase("deferred-adc-replay")
                        catalog = scan(None, timing, meta, stats, models, fs, args, profile,
                                       decoded=adc.replay(scratch.tell), candidate_spool=spool,
                                       inherited=inherited, measured=measured, catalog_dir=temp)
                        deferred.update(deferred_bytes=adc.bytes, deferred_write_s=adc.write_s,
                                        deferred_read_s=adc.read_s)
                        peak_deferred = adc.peak
                        adc.close()
                        adc = None
                    deferred_scan_s = time.perf_counter()-phase
                    peak_adc_scratch = max(peak_deferred, scratch.tell())
                    deferred["candidate_spool_bytes"] = scratch.tell()
                    threshold, matched, diagnostic, scale = catalog
                    bounds = segment_bounds(timing)
                    phase = time.perf_counter()
                    record_worker_phase("catalog-association")
                    tags, coinc, bg, cross = association(temp, threshold, matched, bounds, fs, round(2e-6*fs))
                    tiers = threshold_association(temp, threshold, bounds, fs)
                    profile["coincidence_s"] = time.perf_counter()-phase
                    phase = time.perf_counter()
                    intervals, refs = retained_intervals(temp, threshold, matched, bounds, pre, post,
                                                          args.retain, tags, coinc)
                    if sum(hi-lo for _, lo, hi in intervals) >= sum(hi-lo for lo, hi in bounds.values()):
                        raise ValueError("waveform requests cover the entire acquisition")
                    finalize_s = time.perf_counter()-phase
                    phase = time.perf_counter()
                    record_worker_phase("native-root-serialization")
                    convert(hdf, root, "zstd", native=True)
                    baseline_root_write_s = time.perf_counter()-phase
                    phase = time.perf_counter()
                    validate_roundtrip(hdf, root)
                    count = validate_baseline(root, reference)
                    baseline_check_s = time.perf_counter()-phase
                    record_worker_phase("burst-extension-serialization")
                    counts = write_extension(root, None, timing, meta, scale, models, args,
                                             (threshold, matched, diagnostic, tags, coinc, bg,
                                              cross, intervals, refs), profile, spool, tiers)
                    phase = time.perf_counter()
                    with uproot.update(root) as result:
                        burst = result["BurstV32"]
                        burst["reconstruction"] = json.dumps(dict(
                            midas_passes=1, certified_reference=args.certify_reference,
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

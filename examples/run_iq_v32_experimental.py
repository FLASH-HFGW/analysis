"""Local experimental autoreco entry point for staged, independently verified RAW."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import time
import zlib


def file_identity(path, *, raw=False):
    sha = hashlib.sha256()
    checksum = 1
    size = 0
    before = path.stat()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(8 << 20), b""):
            size += len(block)
            sha.update(block)
            if raw:
                checksum = zlib.adler32(block, checksum)
    after = path.stat()
    if (before.st_ino, before.st_size, before.st_mtime_ns) != (
            after.st_ino, after.st_size, after.st_mtime_ns) or size != before.st_size:
        raise ValueError(f"{path} changed while computing its identity")
    return dict(bytes=size, sha256=sha.hexdigest(), **({"adler32": f"{checksum:08x}"} if raw else {}))


def certificate(reference, raw, run):
    import uproot
    from iq_root import load_root
    with uproot.open(reference) as file:
        root = load_root(file)
        meta = root["metadata"].attrs
        if int(meta["run_number"]) != run or int(meta["source_size_bytes"]) != raw["bytes"]:
            raise ValueError("certificate belongs to a different acquisition")
        if not root["quality"].attrs["saw_eor"] or not len(root["timing/windows"]):
            raise ValueError("certificate requires a complete validated baseline")
        for mode in ("TM010", "TM011", "TM012"):
            for field in ("mean_I_V", "mean_Qhardware_V", "ac_rms_V"):
                value = float(root[f"statistics/{mode}"].attrs[field])
                if not float("-inf") < value < float("inf") or (field == "ac_rms_V" and value <= 0):
                    raise ValueError(f"invalid certificate statistic for {mode}/{field}")
    return dict(version=1, run=run, raw=raw, reference=file_identity(reference))


def choose_certificate(reference, manifest, raw, run):
    if reference is None or manifest is None:
        return False, "no complete certificate pair supplied"
    try:
        recorded = json.loads(manifest.read_text())
        if recorded.get("version") != 1 or recorded.get("run") != run or recorded.get("raw") != raw:
            return False, "certificate identity mismatch"
        if certificate(reference, raw, run) != recorded:
            return False, "certificate identity mismatch"
    except (OSError, ValueError, TypeError, KeyError, AttributeError, struct.error) as exc:
        return False, str(exc)
    return True, "same-acquisition certificate preflight passed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "output", "config"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--expected-adler32", required=True, help="authoritative checksum of the staged MIDAS")
    parser.add_argument("--reference", type=Path, help="previously validated same-acquisition ROOT baseline")
    parser.add_argument("--certificate", type=Path, help="persisted certificate identity record")
    parser.add_argument("--register-certificate", action="store_true", help="register reference identity without decoding")
    parser.add_argument("--raw-url", help="authoritative RAW location for provenance")
    parser.add_argument("--waveform-policy", type=str.upper, choices=("FULL", "COMPACT"), default="FULL")
    parser.add_argument("--deferred-codec", choices=("byte-plane", "word"), default="byte-plane")
    parser.add_argument("--scratch-limit-gib", type=float, default=10.)
    parser.add_argument("--noise-directory", type=Path)
    parser.add_argument("--export-noise", type=Path)
    parser.add_argument("--software-commit")
    args = parser.parse_args()
    if args.register_certificate and (args.reference is None or args.certificate is None):
        parser.error("registration requires --reference and --certificate")
    if args.register_certificate and args.certificate.exists():
        parser.error("certificate already exists")
    if not args.register_certificate and args.output.exists():
        parser.error("output already exists")
    run = int(json.loads(args.config.read_text())["run"])
    wall, cpu = time.perf_counter(), time.process_time()
    raw = file_identity(args.source, raw=True)
    checksum_s = time.perf_counter()-wall
    if raw["adler32"] != args.expected_adler32.lower():
        parser.error("staged RAW fails the authoritative Adler-32 comparison")
    if args.register_certificate:
        recorded = certificate(args.reference, raw, run)
        with args.certificate.open("x") as stream:
            json.dump(recorded, stream, indent=2)
        print(json.dumps(dict(stage="certificate registration", midas_passes=0,
                              wall_s=time.perf_counter()-wall, cpu_s=time.process_time()-cpu,
                              compressed_checksum_s=checksum_s)))
        return
    ready, reason = choose_certificate(args.reference, args.certificate, raw, run)
    command = [sys.executable, str(Path(__file__).with_name("reconstruct_iq_v32_single.py")),
               str(args.source), str(args.output), str(args.config), "--raw-adler32", raw["adler32"],
               "--scratch-limit-gib", str(args.scratch_limit_gib), "--deferred-codec", args.deferred_codec,
               "--waveform-policy", args.waveform_policy]
    if ready:
        command.extend(("--reference", str(args.reference), "--certify-reference"))
    for flag, path in (("--raw-url", args.raw_url), ("--noise-directory", args.noise_directory), ("--export-noise", args.export_noise), ("--software-commit", args.software_commit)):
        if path is not None:
            command.extend((flag, str(path)))
    preflight = dict(wall_s=time.perf_counter()-wall, cpu_s=time.process_time()-cpu,
                     compressed_checksum_reads=1, compressed_checksum_s=checksum_s,
                     midas_passes=0, certificate_reason=reason)
    completed = subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True)
    print(json.dumps(dict(preflight=preflight, reconstruction=json.loads(completed.stdout),
                          wall_s=time.perf_counter()-wall), indent=2))


if __name__ == "__main__":
    main()

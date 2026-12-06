"""Promote a validated experimental ROOT into the native GPFS namespace."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

import uproot

from compare_recovery import compare as compare_native
from iq_root import load_root
from publish import DESTINATION, digest
from reconstruct_iq_v32 import WAVEFORM_POLICIES
from run3_storage import ENDPOINT, RAW
from schedule import read, validate_receipt
from validate_iq_v32_exact import compare as compare_exact


CANONICAL = Path("analysis/autoreco/Run3/v3.2")


def identity(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"Expected a regular file: {path}")
    return dict(bytes=path.stat().st_size, sha256=digest(path))


def canonical_directory(root):
    root = root.resolve(strict=True)
    target = root / CANONICAL
    if not target.is_dir() or target.resolve() != target:
        raise ValueError("Provision the real canonical directory before promotion")
    filesystem = subprocess.check_output(
        ["findmnt", "-n", "-o", "FSTYPE", "--target", str(target)], text=True,
    ).strip()
    if filesystem != "gpfs":
        raise ValueError(f"Canonical promotion requires native GPFS, found {filesystem}")
    return target


def validated_product(attempt_dir, reference, reference_sha256, policy):
    attempt = attempt_dir.name
    if not re.fullmatch(r"[a-f0-9]{32}", attempt):
        raise ValueError("Invalid experimental attempt ID")
    job = read(attempt_dir / "job.json")
    record = job["record"]
    run = record["run"]
    state = None
    for path in (attempt_dir.parent / "state.json", attempt_dir / "final_state.json"):
        if path.is_file():
            candidate = read(path)
            if candidate.get("attempt") == attempt:
                state = candidate
                break
    if (state is None or state.get("phase") != "validated" or state.get("run") != run
            or not isinstance(state.get("cluster"), int) or state["cluster"] <= 0
            or state.get("condor_status") != 4
            or job.get("attempt") != attempt
            or (attempt_dir / "results/exit_code").read_text().strip() != "0"):
        raise ValueError("Attempt is not a recorded successful Condor validation")
    worker = validate_receipt(attempt_dir, state, True)
    product = attempt_dir / "results/result.root"
    if job.get("waveform_policy", "FULL") != policy:
        raise ValueError("Explicit policy differs from the experimental attempt")
    published = DESTINATION / f"run{run:05d}" / attempt
    experimental = read(published / "publication.json")
    if (experimental != read(attempt_dir / "publication.json")
            or experimental.get("run") != run or experimental.get("attempt") != attempt
            or experimental.get("worker_receipt") != worker
            or experimental.get("output") != worker["output"]):
        raise ValueError("Experimental publication receipt differs from worker validation")
    archived = published / f"run{run:05d}_iq_v3.2.root"
    if experimental["remote_path"] != str(archived) or identity(archived) != worker["output"]:
        raise ValueError("Experimental published ROOT differs from worker validation")
    verified_reference = identity(reference)
    if verified_reference == worker["output"]:
        raise ValueError("An independent scientific reference is required")
    if verified_reference["sha256"] != reference_sha256:
        raise ValueError("Scientific reference SHA-256 differs from the approved digest")
    settings_hash = hashlib.sha256(json.dumps(record["settings"], sort_keys=True).encode()).hexdigest()
    if (read(attempt_dir / "run.json") != record["config"] or record["config"]["run"] != run
            or settings_hash != record["configuration_sha256"]):
        raise ValueError("Attempt configuration differs from inventory")
    with uproot.open(product) as file:
        root = load_root(file)
        burst = file["BurstV32"]
        schema = json.loads(str(burst["schema"]))
        provenance = root["provenance"].attrs
        eor = root["odb/EOR/0"][:].tobytes()
        if (tuple(schema["retention"]) != WAVEFORM_POLICIES[policy]
                or schema["version"] != "3.2-experimental" or schema["raw_adler32"] != worker["input_adler32"]
                or not re.fullmatch(r"[a-f0-9]{8}", worker["input_adler32"])
                or (record.get("adler32") is not None
                    and str(record["adler32"]).lower().zfill(8) != worker["input_adler32"])
                or provenance["raw_size"] != record["input_bytes"]
                or not re.fullmatch(r"[a-f0-9]{40}", worker["commit"])
                or provenance["software_commit"] != worker["commit"]
                or int(root["metadata"].attrs["run_number"]) != run
                or not root["quality"].attrs["saw_eor"]
                or hashlib.sha256(eor).hexdigest() != worker["eor_sha256"]
                or burst["adc"].num_entries != worker["checked_waveform_samples"]):
            raise ValueError("ROOT policy, provenance, EOR or waveform audit differs from the receipt")
        raw_uri = provenance["raw_url"]
        if raw_uri != f"{ENDPOINT}/{RAW}/run{run:05d}.mid.gz":
            raise ValueError("ROOT RAW URI differs from the canonical acquisition")
    native = compare_native(product, run)
    exact = compare_exact(reference, product, allow_scratch_peak_change=(policy == "COMPACT"))
    if native["datasets_equal"] != 67 or exact["native_datasets_equal"] != 67 or exact["extension_branches_equal"] != 84:
        raise ValueError("Scientific comparison did not cover the expected schema")
    return product, dict(
        run=run, attempt=attempt, cluster=state["cluster"], proc=0,
        policy=policy, native_schema="3.1", extension_schema=schema["version"],
        software_commit=worker["commit"],
        bundle={name: identity(attempt_dir / name) for name in ("source.tar.gz", "deps.tar.gz", "worker.sh")},
        configuration=identity(attempt_dir / "run.json"), inventory_configuration_sha256=record["configuration_sha256"],
        raw_uri=raw_uri, raw_adler32=worker["input_adler32"], eor_sha256=worker["eor_sha256"],
        output=worker["output"], experimental_root=str(archived),
        validation=dict(native=native, exact=exact, waveform_samples=worker["checked_waveform_samples"],
                        reference=str(reference.resolve()), reference_identity=verified_reference),
    )


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def staged_file(directory, source):
    fd, name = tempfile.mkstemp(prefix=".promote-", dir=directory)
    path = Path(name)
    try:
        with os.fdopen(fd, "wb") as out:
            if isinstance(source, bytes):
                out.write(source)
            else:
                with source.open("rb") as stream:
                    shutil.copyfileobj(stream, out, length=8 << 20)
            os.fchmod(out.fileno(), 0o644)
            out.flush()
            os.fsync(out.fileno())
        yield path
    finally:
        path.unlink(missing_ok=True)


def install(staged, destination):
    os.link(staged, destination, follow_symlinks=False)
    sync_directory(destination.parent)


def exists(path):
    return os.path.lexists(path)


def require_expected_json(path, expected):
    if not stat.S_ISREG(path.lstat().st_mode) or read(path) != expected:
        raise ValueError(f"Conflicting publication record: {path}")


def promote(directory, product, evidence):
    stem = f"run{evidence['run']:05d}_iq_v3.2"
    root = directory / f"{stem}.root"
    marker = directory / f"{stem}.publication.json"
    journal = directory / f".{stem}.promotion.json"
    receipt = dict(evidence, canonical_root=str(root))
    payload = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(directory / f".{stem}.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if exists(marker):
            require_expected_json(marker, receipt)
            if identity(root) != evidence["output"]:
                raise ValueError("Committed canonical ROOT identity differs")
            sync_directory(directory)
            return marker
        if exists(journal):
            require_expected_json(journal, receipt)
        elif exists(root):
            raise ValueError("Canonical ROOT has no matching promotion journal")
        else:
            with staged_file(directory, payload) as staged:
                install(staged, journal)
        if not exists(root):
            with staged_file(directory, product) as staged:
                if identity(staged) != evidence["output"]:
                    raise ValueError("Staged ROOT differs from validated output")
                install(staged, root)
        if identity(root) != evidence["output"]:
            raise ValueError("Canonical ROOT differs from validated output")
        # Also order a verified prior link before the marker during crash recovery.
        sync_directory(directory)
        with staged_file(directory, payload) as staged:
            require_expected_json(staged, receipt)
            install(staged, marker)
        require_expected_json(marker, receipt)
        return marker


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=Path)
    parser.add_argument("--gpfs-root", type=Path)
    parser.add_argument("--reference", type=Path, required=True, help="Approved exact same-policy ROOT reference")
    parser.add_argument("--reference-sha256", required=True)
    parser.add_argument("--waveform-policy", type=str.upper, choices=WAVEFORM_POLICIES, default="FULL")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if not args.validate_only and args.gpfs_root is None:
        parser.error("--gpfs-root is required for promotion")
    destination = None if args.validate_only else canonical_directory(args.gpfs_root)
    product, evidence = validated_product(args.attempt.resolve(), args.reference,
                                          args.reference_sha256, args.waveform_policy)
    if destination is None:
        print(json.dumps(evidence, indent=2))
    else:
        print(promote(destination, product, evidence))


if __name__ == "__main__":
    main()

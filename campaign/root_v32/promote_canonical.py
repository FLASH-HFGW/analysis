"""Promote a validated experimental ROOT into the canonical namespace over GFAL."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
from campaign.htcondor_config import load as load_htcondor, credential_filename
import re
import shutil
import stat
import tempfile
import uuid

import uproot

from compare_recovery import compare as compare_native
from iq_root import load_root
from publish import DESTINATION, digest
from reconstruct_iq_v32 import WAVEFORM_POLICIES
from run3_storage import ENDPOINT, PRODUCTION, RAW, gfal, local_identity, size, verify
from schedule import atomic, read, validate_receipt
from validate_iq_v32_exact import compare as compare_exact


CANONICAL = PRODUCTION + "/v3.2"
EXPERIMENTAL = ENDPOINT + "/flash/" + DESTINATION.relative_to("/home/mazzitel/flash-data").as_posix()
PROBE_ROOT = EXPERIMENTAL + "/.gfal-qualification"
WRITER_STATE = Path("/home/mazzitel/HFGW/analysis-runtime/root-v32/canonical-publisher")
CERT_DIR = "/cvmfs/grid.cern.ch/etc/grid-security/certificates"


def identity(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"Expected a regular file: {path}")
    return dict(bytes=path.stat().st_size, sha256=digest(path))


class GfalArchive:
    """Use the Run3 bearer credential and GFAL integrity conventions."""

    def __init__(self):
        os.environ.setdefault("X509_CERT_DIR", CERT_DIR)
        os.environ.setdefault("SSL_CERT_DIR", CERT_DIR)
        credential_dir = os.environ.get("_CONDOR_CREDS")
        settings, _ = load_htcondor()
        if not credential_dir or not (Path(credential_dir) / credential_filename(settings)).is_file():
            raise ValueError("Run3 Tier-1 bearer credential is unavailable")

    @staticmethod
    def exists(url):
        return size(url, missing=True) is not None

    @staticmethod
    def download(url, target):
        gfal("copy", "-K", "ADLER32", url, target.resolve().as_uri())

    def identity(self, url):
        with tempfile.TemporaryDirectory() as work:
            snapshot = Path(work) / "readback"
            self.download(url, snapshot)
            measured = identity(snapshot)
            if size(url) != measured["bytes"]:
                raise ValueError(f"Remote size differs from readback: {url}")
            return measured

    def json(self, url):
        with tempfile.TemporaryDirectory() as work:
            snapshot = Path(work) / "record.json"
            self.download(url, snapshot)
            return read(snapshot)

    def upload(self, path, url, expected):
        gfal("copy", "-K", "ADLER32", path.resolve().as_uri(), url)
        verify(url, local_identity(path))
        if self.identity(url) != expected:
            raise ValueError(f"GFAL staged readback differs: {url}")

    @staticmethod
    def rename(source, target):
        gfal("rename", source, target)


def validated_product(attempt_dir, reference, reference_sha256, policy, archive):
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
    experimental_url = f"{EXPERIMENTAL}/run{run:05d}/{attempt}"
    experimental = archive.json(f"{experimental_url}/publication.json")
    if (experimental != read(attempt_dir / "publication.json")
            or experimental.get("run") != run or experimental.get("attempt") != attempt
            or experimental.get("worker_receipt") != worker
            or experimental.get("output") != worker["output"]):
        raise ValueError("Experimental publication receipt differs from worker validation")
    archived = published / f"run{run:05d}_iq_v3.2.root"
    archived_url = f"{experimental_url}/{archived.name}"
    if (experimental["remote_path"] not in (str(archived), archived_url)
            or archive.identity(archived_url) != worker["output"]):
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
    official = f"{PRODUCTION}/run{run:05d}_iq_v3.1.root"
    with tempfile.TemporaryDirectory() as work:
        native_reference = Path(work) / "official.root"
        archive.download(official, native_reference)
        native = compare_native(product, run, reference=native_reference)
    native["reference"] = official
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
        output=worker["output"], experimental_root=archived_url,
        validation=dict(native=native, exact=exact, waveform_samples=worker["checked_waveform_samples"],
                        reference=str(reference.resolve()), reference_identity=verified_reference),
    )


@contextmanager
def publication_lock(state, stem):
    fd = os.open(state / f".{stem}.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def install(archive, directory, source, target, expected):
    staged = f"{directory}/.promotion-{uuid.uuid4().hex}"
    archive.upload(source, staged, expected)
    # This check is safe only while the authorized single writer owns the namespace.
    if archive.exists(target):
        raise ValueError(f"Destination already exists: {target}")
    archive.rename(staged, target)
    if archive.identity(target) != expected:
        raise ValueError(f"Promoted file differs from validated content: {target}")


def promote(archive, directory, state, product, evidence):
    stem = f"run{evidence['run']:05d}_iq_v3.2"
    root = f"{directory}/{stem}.root"
    marker = f"{directory}/{stem}.publication.json"
    journal = state / f".{stem}.promotion.json"
    receipt = dict(evidence, canonical_root=root)
    with publication_lock(state, stem):
        if archive.exists(marker):
            if archive.json(marker) != receipt or archive.identity(root) != evidence["output"]:
                raise ValueError("Conflicting committed canonical publication")
            return marker
        if journal.exists():
            if read(journal) != receipt:
                raise ValueError("Conflicting promotion intent")
        elif archive.exists(root):
            raise ValueError("Canonical ROOT has no matching promotion journal")
        else:
            atomic(journal, receipt)
        if not archive.exists(root):
            install(archive, directory, product, root, evidence["output"])
        elif archive.identity(root) != evidence["output"]:
            raise ValueError("Canonical ROOT differs from validated output")
        with tempfile.TemporaryDirectory() as work:
            staged_marker = Path(work) / "publication.json"
            staged_marker.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
            install(archive, directory, staged_marker, marker, identity(staged_marker))
        return marker


def probe_endpoint(archive):
    """Characterize vacant and occupied rename targets with isolated fixtures."""
    directory = f"{PROBE_ROOT}/{uuid.uuid4().hex}"
    gfal("mkdir", "-p", directory)
    with tempfile.TemporaryDirectory() as work:
        first, second = Path(work) / "first", Path(work) / "second"
        first.write_bytes(b"first fixture\n")
        second.write_bytes(b"second fixture\n")
        a, b = identity(first), identity(second)
        source, target = f"{directory}/source", f"{directory}/target"
        archive.upload(first, source, a)
        if archive.exists(target):
            raise ValueError("Probe target is occupied")
        archive.rename(source, target)
        if archive.exists(source) or archive.identity(target) != a:
            raise ValueError("Vacant rename did not move the verified payload")
        archive.upload(second, source, b)
        try:
            archive.rename(source, target)
        except RuntimeError:
            if archive.identity(source) != b or archive.identity(target) != a:
                raise ValueError("Occupied rename failed with an unexpected remote state")
            behavior = "rejected"
        else:
            if archive.exists(source) or archive.identity(target) != b:
                raise ValueError("Occupied rename returned success with an unexpected remote state")
            behavior = "overwritten"

        state = Path(work) / "state"
        state.mkdir()
        record = dict(run=0, attempt="endpoint-probe", output=a)
        root = f"{directory}/run00000_iq_v3.2.root"
        marker = f"{directory}/run00000_iq_v3.2.publication.json"
        atomic(state / ".run00000_iq_v3.2.promotion.json", dict(record, canonical_root=root))
        install(archive, directory, first, root, a)
        if archive.exists(marker):
            raise ValueError("Probe unexpectedly committed before receipt installation")
        promote(archive, directory, state, first, record)
        if archive.json(marker) != dict(record, canonical_root=root):
            raise ValueError("Interrupted probe did not commit the matching receipt")
    return dict(endpoint=ENDPOINT, probe_directory=directory, vacant_rename_verified=True,
                occupied_rename=behavior, receipt_last_verified=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=Path, nargs="?")
    parser.add_argument("--reference", type=Path, help="Approved exact same-policy ROOT reference")
    parser.add_argument("--reference-sha256")
    parser.add_argument("--waveform-policy", type=str.upper, choices=WAVEFORM_POLICIES, default="FULL")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--probe-endpoint", action="store_true", help="Use unique experimental GFAL fixtures")
    parser.add_argument("--endpoint-report", type=Path, help="Verified isolated rename probe report")
    args = parser.parse_args()
    if not args.probe_endpoint and not (args.attempt and args.reference and args.reference_sha256):
        parser.error("attempt, --reference and --reference-sha256 are required")
    if not args.probe_endpoint and not args.validate_only:
        if not args.endpoint_report or not WRITER_STATE.is_dir():
            parser.error("promotion requires an endpoint report and the provisioned single-writer state directory")
        report = read(args.endpoint_report)
        if (report.get("endpoint") != ENDPOINT or report.get("vacant_rename_verified") is not True
                or report.get("receipt_last_verified") is not True
                or report.get("occupied_rename") not in ("rejected", "overwritten")
                or not report.get("probe_directory", "").startswith(PROBE_ROOT + "/")):
            parser.error("endpoint report does not qualify the Run3 GFAL endpoint")
    archive = GfalArchive()
    if args.probe_endpoint:
        print(json.dumps(probe_endpoint(archive), indent=2))
        return
    product, evidence = validated_product(args.attempt.resolve(), args.reference,
                                          args.reference_sha256, args.waveform_policy, archive)
    if args.validate_only:
        print(json.dumps(evidence, indent=2))
    else:
        print(promote(archive, CANONICAL, WRITER_STATE, product, evidence))


if __name__ == "__main__":
    main()

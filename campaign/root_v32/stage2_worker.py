#!/usr/bin/env python3
"""One-run Revision 5 reconstruction, validation and compact publication."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from verify_source_bundle import verify_archive, verify_extracted
from campaign.htcondor_config import load as load_htcondor, credential_filename

POLICY = "3.2-production-revision5-configurable"
MODES = ("TM010", "TM011", "TM012")
ANOMALIES = tuple(f"{m}/Anomalies/{k}" for m in MODES for k in ("episodes", "population"))

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 << 20), b""): h.update(block)
    return h.hexdigest()

def identity(path): return {"bytes": path.stat().st_size, "sha256": sha256(path)}

def timed(command, diagnostics, phase):
    report = diagnostics / (phase + ".time.txt")
    start = time.monotonic()
    log = diagnostics / "commands.log"
    with log.open("a", encoding="utf-8") as out:
        out.write("$ " + " ".join(map(str, command)) + "\n")
    with (diagnostics / (phase + ".stdout.log")).open("w", encoding="utf-8") as stdout, \
         (diagnostics / (phase + ".stderr.log")).open("w", encoding="utf-8") as stderr:
        result = subprocess.run(["/usr/bin/time", "-v", "-o", str(report), *map(str, command)], stdout=stdout, stderr=stderr)
    text = report.read_text(encoding="utf-8", errors="replace")
    found = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", text)
    metrics = {"elapsed_wall_s": time.monotonic() - start, "max_rss_kib": int(found.group(1)) if found else None, "exit_code": result.returncode}
    (diagnostics / (phase + ".result.json")).write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n")
    if result.returncode:
        raise subprocess.CalledProcessError(result.returncode, command)
    return metrics

def refresh_bearer():
    settings, _ = load_htcondor()
    credential = Path(os.environ["_CONDOR_CREDS"]) / credential_filename(settings)
    token = json.loads(credential.read_text(encoding="utf-8")).get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("HTCondor configured bearer credential is unavailable")
    os.environ["BEARER_TOKEN"] = token

def environment():
    names = ("numpy", "scipy", "uproot", "h5py", "cramjam", "midas")
    result = {"executable": sys.executable, "version": sys.version, "modules": {}}
    for name in names:
        module = importlib.import_module(name)
        result["modules"][name] = {"file": module.__file__, "version": getattr(module, "__version__", None)}
    return result

def verify_source_integrity(job):
    archive = Path("source.tar.gz")
    digest = verify_archive(archive, job["source_bundle_sha256"], job["git_commit"])
    verify_extracted(Path("source"))
    return digest

def get_publication_mode(job):
    mode = job.get("publication_mode", "production")
    if mode not in ("production", "validation_only"):
        raise ValueError(f"unsupported publication_mode: {mode}")
    return mode

def validation_command(native, compact, run):
    return [sys.executable, "source/campaign/root_v32/validate_production_compact.py",
            native, compact, "--run", str(run)]

def load_authoritative_config(job, run, resources):
    config_path = Path(job.get("config_file", "run-config.json"))
    if not config_path.is_file():
        raise ValueError(f"transferred configuration is missing: {config_path}")
    sys.path.insert(0, str(Path("source/examples")))
    from root_v32_config import load as load_config, digest
    resolved_input, _, resolved_input_digest = load_config(config_path)
    expected_original = job.get("config_sha256")
    expected_resolved = job.get("run_config_sha256")
    original_value = json.loads(json.dumps(resolved_input, sort_keys=True))
    original_value.pop("run", None)
    original_digest = digest(original_value)
    if expected_original and original_digest != expected_original:
        raise ValueError("original configuration digest mismatch")
    if expected_resolved and resolved_input_digest != expected_resolved:
        raise ValueError("run-resolved configuration digest mismatch")
    if resolved_input.get("run") not in (None, int(run)):
        raise ValueError("configuration run number mismatch")
    resolved = json.loads(json.dumps(resolved_input, sort_keys=True))
    resolved["run"] = int(run)
    resolved_digest = digest(resolved)
    expected_scratch = float(resources["scratch_limit_gib"])
    expected_disk = float(resources["disk_reserve_gib"])
    if expected_scratch != float(resolved["processing"]["max_scratch_gib"]):
        raise ValueError("manifest scratch resource disagrees with configuration")
    if expected_disk != float(resolved["resources"]["htcondor_disk_gib"]):
        raise ValueError("manifest disk resource disagrees with configuration")
    return resolved, {"path": str(config_path), "sha256": original_digest}, {"sha256": resolved_digest}


def verify_compact_publication(destination, local, remote):
    """Normalize the supported storage receipt without claiming remote SHA-256."""
    if int(remote["remote_size"]) != int(local["bytes"]):
        raise ValueError("remote compact size mismatch")
    return {"url": destination,
            "local_sha256": local["sha256"],
            "local_bytes": local["bytes"],
            "remote_size": remote["remote_size"],
            "checksum_type": "ADLER32",
            "local_adler32": remote.get("local_adler32"),
            "remote_adler32": remote.get("remote_adler32")}


def record_failure(diagnostics, stage, error):
    diagnostics.mkdir(parents=True, exist_ok=True)
    (diagnostics / "failure_stage").write_text(stage + "\n", encoding="utf-8")
    payload = {"stage": stage, "type": type(error).__name__, "message": str(error)}
    if isinstance(error, subprocess.CalledProcessError):
        payload["exit_code"] = error.returncode
        payload["command"] = [str(item) for item in error.cmd]
    (diagnostics / "failure.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def main():
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    run = int(job["run"]); resources = job["resources"]; raw_info = job["raw"]
    publication_mode = get_publication_mode(job)
    scratch = float(resources["scratch_limit_gib"])
    if scratch <= 0 or scratch > float(resources["disk_reserve_gib"]): raise ValueError("invalid scratch reservation")
    diagnostics = Path("results") / f"run{run:05d}"
    diagnostics.mkdir(parents=True, exist_ok=True)
    stage = "initialization"
    try:
        stage = "source_integrity"
        source_digest = verify_source_integrity(job)
        (diagnostics / "source_integrity.json").write_text(json.dumps({
            "git_commit": job["git_commit"],
            "source_bundle_sha256": source_digest,
            "verified": True,
        }, indent=2, sort_keys=True) + "\n")
        (diagnostics / "environment.json").write_text(json.dumps(environment(), indent=2, sort_keys=True) + "\n")
        stage = "disk_check"
        free_before = shutil.disk_usage(Path.cwd()).free
        required = int((scratch + float(resources["output_reserve_gib"])) * (1 << 30)) + int(raw_info["bytes"])
        if free_before < required: raise RuntimeError(f"free disk {free_before} below {required}")
        raw = Path(f"run{run:05d}.mid.gz")
        native = diagnostics / f"run{run:05d}_iq_v3.2-revision3-native.root"
        compact = diagnostics / f"run{run:05d}_iq_v3.2.root"
        run_config = Path(f"run{run:05d}-config.json")
        data, original_config_identity, resolved_config_identity = load_authoritative_config(job, run, resources)
        if data["output"]["policy"] != POLICY or data.get("schema") != "root-v32-production-5" or data["processing"].get("native_anomalies") is not False:
            raise ValueError("wrong Revision 5 configuration")
        run_config.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        storage_cfg = data["storage"]
        output_cfg = data["output"]
        environment_cfg = data["environment"]
        if output_cfg["transfer_checksum"] != storage_cfg["checksum"] or not output_cfg["atomic_promotion"]:
            raise ValueError("inconsistent Revision 5 publication configuration")
        if output_cfg["collision_policy"] != "reject_incompatible_existing":
            raise ValueError("unsupported publication collision policy")
        os.environ["R3_GFAL_RETRY_COUNT"] = str(storage_cfg["retry_count"])
        os.environ["R3_GFAL_TIMEOUT_S"] = str(storage_cfg["timeout_s"])
        os.environ["X509_CERT_DIR"] = str(environment_cfg["certificate_dir"])
        os.environ["SSL_CERT_DIR"] = str(environment_cfg["certificate_dir"])
        os.environ["OMP_NUM_THREADS"] = str(environment_cfg["threads"])
        from run3_storage import download_raw
        stage = "raw_download"
        refresh_bearer(); download_raw(raw_info["url"], raw)
        stage = "raw_identity"
        if raw.stat().st_size != int(raw_info["bytes"]) or sha256(raw) != raw_info["sha256"]: raise ValueError("RAW identity mismatch")
        stages = {}
        stage = "native_reconstruction"
        stages["native"] = timed([sys.executable, "source/examples/reconstruct_iq_v32_single.py", raw, native, run_config, "--raw-adler32", raw_info["adler32"], "--raw-url", raw_info["url"], "--waveform-policy", "FULL", "--scratch-limit-gib", str(scratch), "--software-commit", job["git_commit"]], diagnostics, "native")
        stage = "compact_projection"
        stages["compact"] = timed([sys.executable, "source/campaign/root_v32/project_production_compact.py", native, compact, "--run", str(run)], diagnostics, "compact")
        stage = "independent_validation"
        stages["validation"] = timed(validation_command(native, compact, run), diagnostics, "validation")
        import uproot
        with uproot.open(compact) as root: keys = {key.split(";", 1)[0] for key in root.keys(recursive=True)}
        if any(name in keys for name in ANOMALIES): raise ValueError("excluded anomaly tree present")
        local = {"native_intermediate": identity(native), "compact": identity(compact)}
        if publication_mode == "validation_only":
            published_compact = None
            publication = "NOT_REQUESTED"
        else:
            from run3_storage import publish
            destination_root = storage_cfg["endpoint"].rstrip("/") + "/" + storage_cfg["production_directory"].strip("/")
            canonical_name = data["output"]["canonical_name"].replace("NNNNN", f"{run:05d}")
            destination = destination_root + "/" + canonical_name
            stage = "publication"
            refresh_bearer(); remote = publish(compact, destination, run=run, strict_identity=True, temporary_suffix_policy=output_cfg["temporary_suffix_policy"])
            published_compact = verify_compact_publication(
                destination, local["compact"], remote)
            publication = "PASS"
        receipt = {"run": run, "policy": POLICY, "config_sha256": resolved_config_identity["sha256"], "original_config_sha256": original_config_identity["sha256"], "run_config_sha256": resolved_config_identity["sha256"], "git_commit": job["git_commit"], "source_bundle_sha256": source_digest, "raw": raw_info, "local": local, "published_compact": published_compact, "stages": stages, "environment": json.loads((diagnostics / "environment.json").read_text()), "free_disk_before": free_before, "free_disk_after_publication": shutil.disk_usage(Path.cwd()).free, "validation": "PASS", "publication_mode": publication_mode, "publication": publication, "storage": {"endpoint": storage_cfg["endpoint"], "raw_directory": storage_cfg["raw_directory"], "production_directory": storage_cfg["production_directory"], "checksum": storage_cfg["checksum"], "retry_count": storage_cfg["retry_count"], "timeout_s": storage_cfg["timeout_s"]}}
        (diagnostics / "receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
        raw.unlink(); native.unlink()
    except Exception as error:
        record_failure(diagnostics, stage, error)
        raise

if __name__ == "__main__": main()

#!/usr/bin/env python3
"""Generate, but never submit, a Revision 5 HTCondor job from committed inputs."""
import argparse, hashlib, json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from build_source_bundle import build
from root_v32_config import load, digest
from campaign.htcondor_config import load as load_htcondor, submit_lines as htcondor_submit_lines, archive as archive_htcondor


def write_job(repo, run, raw, output, config_path, publication_mode="production", attempt_id=None):
    config, _, config_digest = load(config_path)
    if config["schema"] != "root-v32-production-5":
        raise ValueError("submission generator requires Revision 5 configuration")
    if publication_mode not in ("production", "validation_only"):
        raise ValueError("unsupported publication mode")
    resolved = dict(config)
    resolved["run"] = int(run)
    resolved_json = json.dumps(resolved, indent=2, sort_keys=True) + "\n"
    resolved_digest = digest(resolved)
    output.mkdir(parents=True, exist_ok=False)
    bundle = output / "bundle"
    bundle.mkdir()
    commit, source_sha = build(repo, bundle)
    shutil.copy2(Path(repo) / "campaign/root_v32/stage2_worker.sh", bundle / "worker.sh")
    raw = dict(raw)
    required = {"url", "bytes", "sha256", "adler32"}
    if set(raw) != required:
        raise ValueError("raw manifest must contain exactly url, bytes, sha256 and adler32")
    run_manifest = {"run": int(run), "git_commit": commit, "source_bundle_sha256": source_sha,
                    "raw": raw, "publication_mode": publication_mode,
                    "resources": {"scratch_limit_gib": float(config["processing"]["max_scratch_gib"]),
                                  "disk_reserve_gib": float(config["resources"]["htcondor_disk_gib"]),
                                  "output_reserve_gib": 2.0},
                    "config_sha256": config_digest, "run_config_sha256": resolved_digest,
                    "config_file": "run-config.json"}
    (output / "job.json").write_text(json.dumps(run_manifest, indent=2, sort_keys=True)+"\n")
    (output / "run-config.json").write_text(resolved_json, encoding="utf-8")
    htcondor_path = repo / "config/htcondor.json"
    htcondor, htcondor_sha = load_htcondor(htcondor_path if htcondor_path.is_file() else None)
    archive_htcondor(output / "htcondor-resolved.json", htcondor, htcondor_sha)
    canonical = config["output"]["canonical_name"].replace("NNNNN", f"{int(run):05d}")
    disk = int(config["resources"]["htcondor_disk_gib"])
    sub = f"""universe = vanilla
executable = bundle/worker.sh
arguments = job.json
output = stdout
error = stderr
log = condor.log
request_cpus = {int(config['resources']['htcondor_cpu'])}
request_memory = {float(config['resources']['htcondor_memory_gib']):g}GB
request_disk = {disk}GB
{htcondor_submit_lines(htcondor)}
transfer_input_files = bundle/source.tar.gz,bundle/worker.sh,job.json,run-config.json
transfer_output_files = results
+FlashHTCondorConfigSHA256 = "{htcondor_sha}"
+FlashV32Run = {int(run)}
+FlashV32Workflow = "autoreco-v32"
{f'+FlashV32Attempt = "{attempt_id}"' if attempt_id else ''}
queue 1
"""
    (output / f"run{int(run):05d}.sub").write_text(sub)
    (output / "manifest.json").write_text(json.dumps({"run": int(run), "commit": commit,
        "source_bundle_sha256": source_sha, "config_sha256": config_digest,
        "run_config_sha256": resolved_digest, "publication_mode": publication_mode,
        "compact_name": canonical, "htcondor_config_sha256": htcondor_sha,
        "htcondor": htcondor}, indent=2, sort_keys=True)+"\n")
    return commit, source_sha


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument("--run", type=int, required=True)
    ap.add_argument("--raw-manifest", type=Path, required=True)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--publication-mode", choices=("production", "validation_only"), default="production")
    ap.add_argument("--attempt-id")
    a=ap.parse_args()
    commit, digest = write_job(a.repo.resolve(), a.run, json.loads(a.raw_manifest.read_text()), a.output.resolve(), a.config.resolve(), a.publication_mode, a.attempt_id)
    print(json.dumps({"git_commit": commit, "source_bundle_sha256": digest}, sort_keys=True))
if __name__ == "__main__": main()

#!/usr/bin/env python3
"""Parallel Run3 v3.2 scheduler with fail-closed reconciliation.

This lane never writes the v3.1 logbook reconstruction fields.  It owns its
runtime, attempts, receipts, locks and retry accounting.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
import zlib

from googletool import (build_sheet_index, ensure_column, open_google_sheet,
                        read_all_records, update_fields)
from run3_storage import gfal
from campaign.htcondor_config import load as load_htcondor
from campaign.root_v32.generate_submission import write_job
from notify import Notifier, approval_message, approval_url, diagnostic_excerpt

RUN_RE = re.compile(r"run(\d{5})\.mid\.gz$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
HEX8 = re.compile(r"^[0-9a-f]{8}$")
TERMINAL_PHASES = {"verified", "retry_exhausted", "reconciled_existing"}
ACTIVE_PHASES = {"submitted", "idle", "running", "held", "validating", "completed_pending_transfer"}


def load_settings(path):
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    required = {"schema", "enabled", "stream", "version", "activation_boundary",
                "historical_backfill", "run_min", "run_max", "max_active",
                "max_submit_per_cycle", "max_attempts", "retry_days", "runtime_dir",
                "source_repo", "production_config", "raw", "output", "archive", "condor",
                "notifications", "timeouts"}
    if set(value) != required or value["schema"] != "flash-autoreco-v32-scheduler-v1":
        raise ValueError("invalid Revision 5 v3.2 scheduler configuration fields")
    if value["version"] != "3.2" or value["stream"] != "autoreco-v32":
        raise ValueError("invalid v3.2 stream identity")
    if not value["historical_backfill"] and int(value["activation_boundary"]) < int(value["run_min"]):
        raise ValueError("activation boundary precedes configured run minimum")
    for key in ("max_active", "max_submit_per_cycle", "max_attempts", "retry_days"):
        if int(value[key]) < 1:
            raise ValueError(f"invalid positive scheduler parameter: {key}")
    raw = value["raw"]
    output = value["output"]
    if raw.get("required_release_value") != 0 or raw.get("require_sha256") is not True:
        raise ValueError("v3.2 requires released RAW rows and remote SHA-256")
    if raw.get("checksum_source") != "GFAL remote gfal-sum":
        raise ValueError("unsupported RAW checksum source")
    if output.get("filename") != "runNNNNN_iq_v3.2.root" or output.get("collision_policy") != "reject_incompatible_existing":
        raise ValueError("invalid v3.2 output contract")
    archive = value["archive"]
    if not isinstance(archive.get("root"), str) or not archive["root"].startswith("/"):
        raise ValueError("archive root must be an absolute path")
    if not archive.get("raw_directory") or not archive.get("production_directory") or not archive.get("identity_cache"):
        raise ValueError("archive paths are required")
    timeouts = value["timeouts"]
    for key in ("findmnt_seconds", "condor_query_seconds", "condor_history_seconds",
                "condor_transfer_seconds", "condor_submit_seconds"):
        if not isinstance(timeouts.get(key), (int, float)) or float(timeouts[key]) <= 0:
            raise ValueError(f"invalid scheduler timeout: {key}")
    notifications = value["notifications"]
    if (not isinstance(notifications.get("state_file"), str)
            or not notifications["state_file"]
            or Path(notifications["state_file"]).name != notifications["state_file"]):
        raise ValueError("v3.2 notification state_file must be a local filename")
    return value


def run_number(record):
    try:
        value = int(float(str(record.get("run", "")).strip()))
        if value >= 0:
            return value
    except (TypeError, ValueError):
        pass
    match = RUN_RE.search(str(record.get("filename", "")).strip())
    return int(match.group(1)) if match else None


def raw_url(settings, run):
    return settings["raw"]["endpoint"].rstrip("/") + "/" + settings["raw"]["directory"].strip("/") + f"/run{run:05d}.mid.gz"


def output_url(settings, run):
    return settings["output"]["endpoint"].rstrip("/") + "/" + settings["output"]["directory"].strip("/") + f"/run{run:05d}_iq_v3.2.root"


def released(record, settings):
    try:
        return int(float(str(record.get(settings["raw"]["release_field"], "")).strip())) == int(settings["raw"]["required_release_value"])
    except (TypeError, ValueError):
        return False


def eligible_records(records, settings):
    result = []
    reasons = Counter()
    lower = max(int(settings["run_min"]), int(settings["activation_boundary"])) if not settings["historical_backfill"] else int(settings["run_min"])
    upper = settings["run_max"]
    for record in records:
        run = run_number(record)
        if run is None:
            reasons["invalid_run"] += 1
            continue
        if run < lower:
            reasons["before_activation_boundary"] += 1
            continue
        if upper is not None and run > int(upper):
            reasons["after_run_max"] += 1
            continue
        if str(record.get("filename", "")).strip() != f"run{run:05d}.mid.gz":
            reasons["filename_mismatch"] += 1
            continue
        if not released(record, settings):
            reasons["raw_not_released"] += 1
            continue
        result.append((run, record))
    return sorted(result), dict(reasons)


def _progress(operation, started, *, run=None, status="ok", detail=None):
    record = {"operation": operation, "status": status,
              "elapsed_seconds": round(time.monotonic() - started, 3)}
    if run is not None:
        record["run"] = int(run)
    if detail is not None:
        record["detail"] = str(detail)
    print(json.dumps(record, sort_keys=True), file=sys.stderr, flush=True)


def parse_checksum(output, algorithm):
    match = re.search(r"([0-9a-fA-F]{64}|[0-9a-fA-F]{8})\s*$", output.strip())
    if not match:
        raise ValueError(f"GFAL did not return a {algorithm} checksum")
    value = match.group(1).lower()
    if algorithm == "SHA256" and not HEX64.fullmatch(value):
        raise ValueError("invalid remote SHA-256")
    if algorithm == "ADLER32" and not HEX8.fullmatch(value):
        raise ValueError("invalid remote ADLER32")
    return value


def archive_root(settings):
    return Path(settings["archive"]["root"])


def verify_archive_mount(settings):
    started = time.monotonic()
    root = archive_root(settings)
    if not root.is_dir():
        raise RuntimeError(f"read-only archive mount is unavailable: {root}")
    try:
        result = subprocess.run(["findmnt", "-T", str(root), "-o", "OPTIONS", "-n"],
                                capture_output=True, text=True, check=True,
                                timeout=float(settings["timeouts"]["findmnt_seconds"]))
    except (OSError, subprocess.SubprocessError) as error:
        _progress("findmnt", started, status="failed", detail=error)
        raise RuntimeError(f"cannot verify archive mount: {error}") from error
    options = {item.strip() for item in result.stdout.strip().split(",")}
    if not ({"ro", "rw"} & options):
        raise RuntimeError(f"archive mount access mode is unavailable: {result.stdout.strip()}")
    # The mount may be rw for other site users. This lane has a strict
    # read-only contract: archive operations below only stat/read/hash files;
    # scheduler state and caches are required to live under runtime_dir.
    info = {"root": str(root), "read_only": "ro" in options and "rw" not in options,
            "direct_writes_forbidden": True, "mount_options": sorted(options)}
    _progress("findmnt", started, detail=info["mount_options"])
    return info


def assert_runtime_is_local(settings, runtime):
    """Prevent scheduler state/cache writes from ever targeting the archive."""
    runtime = Path(runtime).resolve()
    archive = archive_root(settings).resolve()
    try:
        runtime.relative_to(archive)
    except ValueError:
        return runtime
    raise RuntimeError(f"v3.2 runtime must not be under the GPFS archive mount: {runtime}")


def archive_raw_path(settings, run):
    return archive_root(settings) / settings["archive"]["raw_directory"] / f"run{int(run):05d}.mid.gz"


def archive_product_path(settings, run):
    return archive_root(settings) / settings["archive"]["production_directory"] / f"run{int(run):05d}_iq_v3.2.root"


def _stream_identity(path, *, run=None):
    """Read an immutable archive object once and calculate both identities."""
    started = time.monotonic()
    sha = hashlib.sha256()
    adler = 1
    with path.open("rb") as source:
        for block in iter(lambda: source.read(8 << 20), b""):
            sha.update(block)
            adler = zlib.adler32(block, adler)
    _progress("archive_identity", started, run=run, detail=path)
    return sha.hexdigest(), f"{adler & 0xffffffff:08x}"


def _cached_raw_identity(path, cache_path, *, write_cache, run=None):
    size = path.stat().st_size
    stamp = path.stat().st_mtime_ns
    cache = {}
    if cache_path.is_file():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
    key = str(path)
    item = cache.get(key, {})
    if (item.get("bytes") == size and item.get("mtime_ns") == stamp
            and HEX64.fullmatch(str(item.get("sha256", "")))
            and HEX8.fullmatch(str(item.get("adler32", "")))):
        _progress("archive_identity_cache", time.monotonic(), run=run, detail="hit")
        return item
    sha256, adler32 = _stream_identity(path, run=run)
    item = {"path": key, "bytes": size, "mtime_ns": stamp,
            "sha256": sha256, "adler32": adler32,
            "source": "read-only GPFS archive mount",
            "verified_utc": datetime.now(timezone.utc).isoformat()}
    if write_cache:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache[key] = item
        cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return item


def raw_manifest(settings, run, runtime=None, *, write_cache=False):
    """Build the exact write_job() manifest from the read-only archive mount."""
    path = archive_raw_path(settings, run)
    if not path.is_file():
        return None, "raw_missing_from_archive"
    cache_root = Path(runtime) if runtime is not None else Path(settings["runtime_dir"])
    cache_path = cache_root / settings["archive"]["identity_cache"]
    try:
        identity = _cached_raw_identity(path, cache_path, write_cache=write_cache, run=run)
    except (OSError, ValueError) as error:
        return None, "raw_identity_unavailable:" + str(error)
    url = raw_url(settings, run)
    return {"url": url, "bytes": int(identity["bytes"]),
            "sha256": identity["sha256"], "adler32": identity["adler32"]}, None

def scheduler_provenance(settings):
    _, digest = load_htcondor()
    return {"checksum_source": settings["raw"]["checksum_source"],
            "sha256_algorithm": settings["raw"]["sha256_algorithm"],
            "adler32_algorithm": settings["raw"]["adler32_algorithm"],
            "htcondor_schedd": load_htcondor()[0]["schedd"],
            "htcondor_config_sha256": digest,
            "stream": settings["stream"],
            "archive_direct_writes_forbidden": True}


def runtime_local(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_states(runtime):
    result = {}
    for state_path in Path(runtime).glob("run*/state.json"):
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            result[int(state["run"])] = state
        except (OSError, ValueError, KeyError):
            result.setdefault(-1, {}).setdefault("invalid", []).append(str(state_path))
    return result


def condor_ads(command, constraint, *, schedd=None, limit=None, timeout=None):
    """Query HTCondor's JSON interface; never treat a failed query as empty."""
    if schedd is None:
        schedd = load_htcondor()[0]["schedd"]
    argv = [command, "-name", str(schedd), "-json", "-constraint", constraint]
    if limit is not None:
        argv.extend(["-limit", str(int(limit))])
    started = time.monotonic()
    try:
        result = subprocess.run(argv, capture_output=True, text=True, check=True,
                                timeout=float(timeout if timeout is not None else 30))
    except (OSError, subprocess.SubprocessError) as error:
        _progress(command, started, status="failed", detail=error)
        return [], f"{command}_unavailable:{error}"
    _progress(command, started, detail=f"rows={len(result.stdout or '')}")
    try:
        rows = json.loads(result.stdout or "[]")
    except json.JSONDecodeError as error:
        return [], f"{command}_invalid_json:{error}"
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return [], f"{command}_invalid_json_shape"
    return rows, None


def active_jobs(run=None, *, schedd=None, timeout=None):
    constraint = "FlashV32Run isnt undefined" if run is None else f"FlashV32Run == {int(run)}"
    return condor_ads("condor_q", constraint, schedd=schedd, timeout=timeout)


def history_job(cluster, *, schedd=None, timeout=None):
    rows, error = condor_ads("condor_history", f"ClusterId == {int(cluster)} && ProcId == 0", schedd=schedd, limit=1, timeout=timeout)
    return (rows[0] if rows else None), error


def existing_product(settings, run):
    """Inspect only the read-only scheduler archive, never GFAL or worker paths."""
    path = archive_product_path(settings, run)
    url = output_url(settings, run)
    if not path.is_file():
        return {"status": "absent", "url": url, "archive_path": str(path)}
    try:
        stat = path.stat()
        sha256, adler32 = _stream_identity(path, run=run)
        return {"status": "present_archive_identity", "url": url,
                "archive_path": str(path), "bytes": stat.st_size,
                "sha256": sha256, "adler32": adler32,
                "action": "reconcile_and_skip"}
    except OSError as error:
        return {"status": "unavailable", "url": url, "archive_path": str(path),
                "error": str(error), "action": "manual_reconciliation_required"}

def _receipt_path(state):
    attempt_dir = Path(state["attempt_dir"])
    paths = sorted(attempt_dir.glob("results/run*/receipt.json"))
    return paths[0] if paths else None


def validate_receipt(path, settings, run):
    if path is None or not path.is_file():
        raise ValueError("publication receipt is missing")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if receipt.get("run") != int(run) or receipt.get("validation") != "PASS":
        raise ValueError("publication receipt failed validation identity")
    if receipt.get("publication_mode") != "production" or receipt.get("publication") != "PASS":
        raise ValueError("publication receipt is not a production publication PASS")
    published = receipt.get("published_compact")
    expected = output_url(settings, run)
    if not isinstance(published, dict) or published.get("url") != expected:
        raise ValueError("publication receipt has wrong compact destination")
    local = receipt.get("local", {}).get("compact", {})
    if published.get("remote_size") != local.get("bytes") or published.get("remote_adler32") != published.get("local_adler32"):
        raise ValueError("publication receipt compact identity mismatch")
    return receipt


def transfer_data(settings, state):
    cluster = state.get("cluster")
    if cluster is None:
        raise ValueError("cannot transfer data without Condor cluster id")
    started = time.monotonic()
    result = subprocess.run(["condor_transfer_data", "-name", load_htcondor()[0]["schedd"], str(cluster)],
                            cwd=state["attempt_dir"], capture_output=True, text=True, check=True,
                            timeout=float(settings["timeouts"]["condor_transfer_seconds"]))
    _progress("condor_transfer_data", started, run=state.get("run"))
    return result.stdout


def _write_state(path, state):
    path = Path(path)
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def reconcile_state(settings, state, *, dry_run=False):
    """Reconcile one durable attempt without creating a duplicate submission."""
    if state.get("phase") in TERMINAL_PHASES:
        return state, None
    cluster = state.get("cluster")
    if cluster is None:
        if state.get("phase") in {"submitted", "running", "idle", "held", "validating"}:
            return state, "submission_has_no_cluster_id"
        return state, None
    queued, error = condor_ads("condor_q", f"ClusterId == {int(cluster)}",
                               timeout=settings["timeouts"]["condor_query_seconds"])
    if error:
        return state, error
    if queued and queued[0].get("JobStatus") != 4:
        job = queued[0]
        state = dict(state, phase={1: "idle", 2: "running", 5: "held", 6: "transferring", 7: "suspended"}.get(job.get("JobStatus"), "submitted"),
                     last_condor_status=job.get("JobStatus"), reconciled_utc=datetime.now(timezone.utc).isoformat())
        return state, None
    if queued and queued[0].get("JobStatus") == 4:
        completion = queued[0]
    else:
        completion, error = history_job(cluster, timeout=settings["timeouts"]["condor_history_seconds"])
        if error:
            return state, error
        if completion is None:
            return state, "cluster_missing_from_queue_and_history"
    status = completion.get("JobStatus")
    if status == 4 and completion.get("ExitCode") == 0 and not completion.get("ExitBySignal"):
        receipt = _receipt_path(state)
        if receipt is None and not dry_run:
            try:
                transfer_data(settings, state)
            except Exception as error:
                return dict(state, phase="completed_pending_transfer", transfer_error=str(error)), "condor_transfer_data_failed:" + str(error)
            receipt = _receipt_path(state)
        if receipt is None:
            return dict(state, phase="completed_pending_transfer"), "receipt_pending_transfer"
        try:
            receipt_value = validate_receipt(receipt, settings, int(state["run"]))
        except Exception as error:
            return dict(state, phase="failed", failed_utc=datetime.now(timezone.utc).isoformat(), error=str(error)), "receipt_invalid:" + str(error)
        return dict(state, phase="verified", receipt=str(receipt), receipt_summary={"validation": receipt_value["validation"], "publication": receipt_value["publication"]},
                    verified_utc=datetime.now(timezone.utc).isoformat()), None
    failed = dict(state, phase="failed", failed_utc=datetime.now(timezone.utc).isoformat(),
                  condor_status=status, condor_exit_code=completion.get("ExitCode"),
                  condor_error=completion.get("HoldReason") or completion.get("RemoveReason"))
    return failed, "terminal_condor_failure"


def _retry_allowed(state, settings):
    attempts = int(state.get("attempt_number", 0))
    if attempts >= int(settings["max_attempts"]):
        return False, "retry_exhausted"
    failed_utc = state.get("failed_utc")
    if failed_utc:
        try:
            age = time.time() - datetime.fromisoformat(failed_utc).timestamp()
            if age < int(settings["retry_days"]) * 86400:
                return False, "retry_wait_window"
        except ValueError:
            return False, "invalid_failure_timestamp"
    return True, "retry_allowed"


def plan(settings, records, runtime, *, query_remote=True, dry_run=True):
    assert_runtime_is_local(settings, runtime)
    candidates, blocked = eligible_records(records, settings)
    archive_info = None
    if query_remote:
        try:
            archive_info = verify_archive_mount(settings)
        except RuntimeError as error:
            return {"stream": settings["stream"], "version": settings["version"],
                    "captured_utc": datetime.now(timezone.utc).isoformat(), "dry_run": True,
                    "queue_ok": False, "planning_blocked": "archive_mount_unavailable",
                    "queue_inspection_error": str(error), "active_v32_jobs": None,
                    "proposed_submissions": 0, "blocked_counts": blocked,
                    "scheduler_provenance": scheduler_provenance(settings), "runs": []}
    states = read_states(runtime)
    rows = []
    provenance = scheduler_provenance(settings)
    if query_remote:
        queue, queue_error = active_jobs(timeout=settings["timeouts"]["condor_query_seconds"])
    else:
        queue, queue_error = [], None
    if queue_error:
        return {"stream": settings["stream"], "version": settings["version"],
                "captured_utc": datetime.now(timezone.utc).isoformat(), "dry_run": True,
                "queue_ok": False, "queue_inspection_error": queue_error,
                "active_v32_jobs": None, "proposed_submissions": 0,
                "planning_blocked": "queue_inspection_failed", "blocked_counts": blocked,
                "scheduler_provenance": provenance, "runs": []}
    queued_by_run = {}
    for job in queue:
        try:
            queued_by_run.setdefault(int(job["FlashV32Run"]), []).append(job)
        except (KeyError, TypeError, ValueError):
            continue
    active_statuses = {1, 2, 5, 6, 7}
    active_count = sum(job.get("JobStatus") in active_statuses for job in queue)
    reconciled = {}
    for run, state in states.items():
        if run < 0:
            continue
        new_state, reconciliation_error = reconcile_state(settings, state, dry_run=dry_run)
        reconciled[run] = new_state
        if not dry_run and new_state != state:
            _write_state(Path(runtime) / f"run{run:05d}" / "state.json", new_state)
        if new_state.get("phase") in ACTIVE_PHASES and not queued_by_run.get(run):
            active_count += 1
    proposed = 0
    for run, record in candidates:
        state = reconciled.get(run, states.get(run, {}))
        jobs = queued_by_run.get(run, [])
        product = existing_product(settings, run) if query_remote else {"status": "not_queried"}
        state_phase = state.get("phase")
        occupied = any(job.get("JobStatus") in active_statuses for job in jobs) or state_phase in ACTIVE_PHASES
        if state_phase == "failed":
            allowed, reason = _retry_allowed(state, settings)
            if not allowed:
                state = dict(state, phase=reason)
        blocked_state = state.get("phase") in {"retry_exhausted", "retry_wait_window", "reconciled_existing"}
        slot_available = (proposed < int(settings["max_submit_per_cycle"])
                          and active_count + proposed < int(settings["max_active"]))
        manifest, manifest_error = (raw_manifest(settings, run, runtime, write_cache=True)
                                    if query_remote and product.get("status") == "absent"
                                    and not occupied and not blocked_state and slot_available
                                    else (None, "not_selected_for_submission"))
        eligible = (not occupied and product.get("status") == "absent" and manifest is not None
                    and not blocked_state)
        if eligible and proposed < int(settings["max_submit_per_cycle"]) and active_count + proposed < int(settings["max_active"]):
            action = "submit"
            proposed += 1
        elif product.get("status") in {"present_remote_identity_only", "present_archive_identity"}:
            action = "reconcile_existing_skip"
        elif product.get("status") == "unavailable":
            action = "remote_product_query_failed"
        elif state.get("phase") in {"retry_exhausted", "retry_wait_window"}:
            action = state["phase"]
        elif occupied:
            action = "active_or_state_occupied"
        elif not query_remote:
            action = "remote_query_disabled"
        elif not slot_available:
            action = "not_submitted_limit"
        elif manifest_error:
            action = manifest_error
        else:
            action = "not_submitted_limit"
        rows.append({"run": run, "filename": record.get("filename"),
                     "v31_reco_done": record.get("reco_done"),
                     "raw_url": raw_url(settings, run), "v32_destination": output_url(settings, run),
                     "active_jobs": jobs, "state": state, "existing_product": product,
                     "raw_manifest": manifest, "raw_manifest_error": manifest_error,
                     "action": action, "scheduler_provenance": provenance})
    return {"stream": settings["stream"], "version": settings["version"],
            "captured_utc": datetime.now(timezone.utc).isoformat(), "dry_run": True,
            "queue_ok": True, "active_v32_jobs": active_count,
            "configured_max_active": int(settings["max_active"]),
            "proposed_submissions": proposed, "blocked_counts": blocked,
            "scheduler_provenance": provenance, "archive": archive_info, "runs": rows}


def notify_failure(settings, runtime, run, title, message, reference):
    if not settings["notifications"].get("enabled", True):
        return
    state_path = runtime / settings["notifications"]["state_file"]
    approval = approval_url(message)
    safe_message = approval_message(message, approval) if approval else diagnostic_excerpt(message)
    Notifier(state_path, 0).fault(f"{settings['notifications']['incident_prefix']}:{run}", title,
                                  safe_message, reference, run=run, approval=approval)


def notify_recovery(settings, runtime, run, reference):
    if not settings["notifications"].get("enabled", True):
        return
    state_path = runtime / settings["notifications"]["state_file"]
    Notifier(state_path, 0).resolved(f"{settings['notifications']['incident_prefix']}:{run}",
                                     "v3.2 autoreco recovered",
                                     "Validated production-compact publication is available.",
                                     reference, run=run)


def reconcile_logbook(settings, result, *, dry_run=False):
    """Idempotently write only v3.2 fields after a validated publication."""
    if dry_run:
        return {"updated": 0, "skipped": 0, "errors": []}
    verified = [row for row in result.get("runs", [])
                if row.get("state", {}).get("phase") == "verified"]
    if not verified:
        return {"updated": 0, "skipped": 0, "errors": []}
    worksheet = open_google_sheet()
    for field in ("reco_v32_done", "reco_v32_version", "reco_v32_output_path"):
        ensure_column(worksheet, field)
    headers = worksheet.row_values(1)
    index = build_sheet_index(worksheet)
    updated = skipped = 0
    errors = []
    for row in verified:
        filename = str(row.get("filename", "")).strip()
        entry = index.get(filename)
        if entry is None:
            errors.append(f"run {row['run']}: logbook row not found for {filename}")
            continue
        record = entry["record"]
        values = {"reco_v32_done": 1, "reco_v32_version": settings["version"],
                  "reco_v32_output_path": row["v32_destination"]}
        changes = {field: value for field, value in values.items()
                   if str(record.get(field, "")).strip() != str(value)}
        if changes:
            update_fields(worksheet, headers, entry["row"], changes)
            updated += 1
        else:
            skipped += 1
        notify_recovery(settings, Path(settings["runtime_dir"]), row["run"],
                        Path(row["state"]["receipt"]))
    if errors:
        raise RuntimeError("Google Sheets v3.2 reconciliation failed: " + "; ".join(errors))
    return {"updated": updated, "skipped": skipped, "errors": errors}



def clean_source_snapshot(settings, runtime):
    """Materialize an immutable detached worktree from committed HEAD only.

    The configured checkout may contain unrelated analysis edits and operational
    artifacts; they are never staged or packaged.
    """
    repo = Path(settings["source_repo"]).resolve()
    try:
        commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError(f"cannot resolve committed v3.2 source: {error}") from error
    snapshot = Path(runtime) / "source-snapshots" / commit
    if not (snapshot / ".git").exists():
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "-C", str(repo), "worktree", "add", "--detach", str(snapshot), commit],
                       capture_output=True, text=True, check=True)
    status = subprocess.run(["git", "-C", str(snapshot), "status", "--porcelain", "--untracked-files=all"],
                            capture_output=True, text=True, check=True)
    if status.stdout.strip():
        raise RuntimeError(f"detached packaging worktree is dirty: {snapshot}")
    return snapshot, commit

def submit_one(settings, row, runtime):
    run = row["run"]
    manifest = row["raw_manifest"]
    run_dir = runtime / f"run{run:05d}"
    run_dir.mkdir(parents=True, exist_ok=True)
    state_path = run_dir / "state.json"
    prior = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    attempt_number = int(prior.get("attempt_number", 0)) + 1
    attempt = uuid.uuid4().hex
    attempt_dir = run_dir / attempt
    provenance = row["scheduler_provenance"]
    intent = {"run": run, "stream": settings["stream"], "version": settings["version"],
              "attempt": attempt, "attempt_number": attempt_number, "phase": "submission_intent",
              "intent_utc": datetime.now(timezone.utc).isoformat(), "attempt_dir": str(attempt_dir),
              "raw": manifest, "destination": output_url(settings, run),
              "scheduler_provenance": provenance, "source_repo": str(settings["source_repo"])}
    _write_state(state_path, intent)
    try:
        snapshot, source_commit = clean_source_snapshot(settings, runtime)
        write_job(snapshot, run, manifest, attempt_dir,
                  snapshot / "config/root_v32_production.json", "production", attempt)
        (attempt_dir / "scheduler-provenance.json").write_text(json.dumps(
            dict(provenance, run=run, attempt=attempt, raw_manifest_keys=sorted(manifest)),
            indent=2, sort_keys=True) + "\n", encoding="utf-8")
        schedd = load_htcondor()[0]["schedd"]
        started = time.monotonic()
        result = subprocess.run(["condor_submit", "-name", schedd, "-spool", f"run{run:05d}.sub"],
                                cwd=attempt_dir, capture_output=True, text=True, check=False,
                                timeout=float(settings["timeouts"]["condor_submit_seconds"]))
        _progress("condor_submit", started, run=run, status="ok" if result.returncode == 0 else "failed")
        if result.returncode != 0:
            diagnostic = "\n".join(part for part in (result.stdout, result.stderr) if part)
            raise RuntimeError(f"condor_submit failed with exit {result.returncode}: {diagnostic}")
        match = re.search(r"cluster\s+(\d+)", result.stdout, re.IGNORECASE)
        if not match:
            raise RuntimeError("condor_submit succeeded without a cluster id")
    except Exception as error:
        failed = dict(intent, phase="failed", failed_utc=datetime.now(timezone.utc).isoformat(), error=str(error))
        _write_state(state_path, failed)
        notify_failure(settings, runtime, run, "v3.2 submission failed", str(error), state_path)
        raise
    state = dict(intent, cluster=int(match.group(1)), phase="submitted",
                 submitted_utc=datetime.now(timezone.utc).isoformat(),
                 submit_stdout=result.stdout, submit_stderr=result.stderr, source_commit=source_commit)
    _write_state(state_path, state)
    return state

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--activate", action="store_true", help="submit planned v3.2 jobs; never implied by dry-run")
    ap.add_argument("--records-json", type=Path, help="offline test/inspection records; otherwise read the live logbook")
    ap.add_argument("--no-remote-query", action="store_true")
    args = ap.parse_args(argv)
    settings = load_settings(args.config)
    if args.dry_run == args.activate:
        ap.error("choose exactly one of --dry-run or --activate")
    if args.activate and not settings["enabled"]:
        ap.error("v3.2 scheduler is disabled in configuration")
    records = json.loads(args.records_json.read_text(encoding="utf-8")) if args.records_json else read_all_records(open_google_sheet())
    runtime = Path(settings["runtime_dir"])
    if args.dry_run:
        print(json.dumps(plan(settings, records, runtime, query_remote=not args.no_remote_query, dry_run=True), indent=2, sort_keys=True))
        return
    runtime = runtime_local(runtime)
    lock = runtime / ".autoreco-v32.lock"
    with lock.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        result = plan(settings, records, runtime, query_remote=True, dry_run=False)
        print(json.dumps(result, indent=2, sort_keys=True))
        if not result.get("queue_ok"):
            raise RuntimeError(result["queue_inspection_error"])
        sheet_result = reconcile_logbook(settings, result, dry_run=False)
        print(json.dumps({"logbook_reconciliation": sheet_result}, sort_keys=True))
        for row in result["runs"]:
            if row["action"] == "submit":
                submit_one(settings, row, runtime)


if __name__ == "__main__":
    main()

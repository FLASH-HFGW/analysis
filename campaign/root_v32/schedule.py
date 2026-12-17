"""Finite experimental ROOT v3.2 campaign. Run on the submit host."""
import argparse
from collections import Counter
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import uuid
from campaign.htcondor_config import load as load_htcondor, submit_lines as htcondor_submit_lines, archive as archive_htcondor

HERE = Path(__file__).resolve().parent
TAG = "FlashV32Attempt"
FIELDS = ("ClusterId,ProcId,JobStatus,ExitCode,ExitBySignal,HoldReason,HoldReasonCode,FlashV32Attempt,"
          "FlashV32Staged,JobDisconnectedDate,JobCurrentReconnectAttempt")
AUTH = re.compile(r"Submitting job\(s\)\s+Hellow, [^\n]+\.\s+Please visit: "
                  r"https://condor\.psge\.cloud\.infn\.it/key/\S+\s*")
STAGE_IN_LIMIT = 2


def atomic(path, value):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read(path):
    return json.loads(path.read_text())


def ads(command, constraint, fields=FIELDS):
    result = subprocess.run([command, "-constraint", constraint, "-attributes", fields, "-json"],
                            capture_output=True, check=True, text=True, timeout=45)
    rows = json.loads(result.stdout.strip() or "[]")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Unexpected scheduler response")
    return rows


def pilot_runs(rows):
    if len(rows) < 8:
        raise ValueError("Eight eligible runs are required")
    # Include endpoints and change boundaries, then fill the largest sampling gaps.
    selected = {0, len(rows)-1}
    for i, (before, after) in enumerate(zip(rows, rows[1:]), 1):
        if before["configuration_sha256"] != after["configuration_sha256"]:
            if len(selected | {i-1, i}) <= 8:
                selected.update((i-1, i))
    while len(selected) < 8:
        points = sorted(selected)
        a, b = max(zip(points, points[1:]), key=lambda edge: edge[1]-edge[0])
        selected.add((a+b)//2)
    return [rows[i]["run"] for i in sorted(selected)]


def resources(row):
    # Reserve compressed input separately from the scaled byte-plane scratch cap.
    gib = row["input_bytes"] / 2**30
    cap = max(12, int(1.6*gib + .999))
    return cap, int(gib + cap + 5.999)


def prepare(directory, row, pilot, attempt, bundle, exclude_hosts=(), *, waveform_policy="FULL"):
    directory.mkdir()
    for name in ("source.tar.gz", "worker.sh"):
        os.link(bundle / name, directory / name)
    cap, disk = resources(row)
    atomic(directory / "job.json", dict(record=row, pilot=pilot, attempt=attempt, scratch_limit_gib=cap,
                                        waveform_policy=waveform_policy))
    atomic(directory / "run.json", row["config"])
    commit = (bundle / "commit").read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("Invalid bundle commit")
    exclude = "".join(f' && TARGET.Machine =!= "{host}"' for host in exclude_hosts)
    requirement = f"requirements = True{exclude}\n" if exclude else ""
    repo = Path(__file__).resolve().parents[2]
    htcondor, htcondor_sha = load_htcondor(repo / "config/htcondor.json")
    archive_htcondor(directory / "htcondor-resolved.json", htcondor, htcondor_sha)
    (directory / "job.sub").write_text(f"""universe = vanilla
executable = worker.sh
arguments = {commit}
output = stdout
error = stderr
log = condor.log
request_cpus = 1
request_memory = 4GB
request_disk = {disk}GB
{htcondor_submit_lines(htcondor)}
max_transfer_output_mb = 4096
transfer_input_files = source.tar.gz,job.json,run.json
transfer_output_files = results
+FlashHTCondorConfigSHA256 = "{htcondor_sha}"
+FlashV32Attempt = "{attempt}"
+FlashV32Staged = false
+FlashV32Run = {row["run"]}
{requirement}queue 1
""")


def submit(root, row, pilot, bundle, exclude_hosts=(), *, waveform_policy="FULL"):
    run_dir = root / str(row["run"])
    run_dir.mkdir(exist_ok=True)
    state_path = run_dir / "state.json"
    previous = read(state_path) if state_path.exists() else None
    attempt = uuid.uuid4().hex
    directory = run_dir / attempt
    prepare(directory, row, pilot, attempt, bundle, exclude_hosts, waveform_policy=waveform_policy)
    if previous:
        atomic(run_dir / previous["attempt"] / "final_state.json", previous)
    state = dict(attempt=attempt, run=row["run"], phase="submitting", started=time.time(),
                 bootstrap_retry=bool(previous and previous.get("bootstrap_retry")))
    atomic(state_path, state)
    result = subprocess.run(["condor_submit", "-spool", "job.sub"], cwd=directory,
                            capture_output=True, text=True, timeout=90)
    output = result.stdout + "\n" + result.stderr
    match = re.search(r"1 job\(s\) submitted to cluster (\d+)\.", result.stdout)
    if result.returncode or not match:
        atomic(directory / "submit_error.json",
               dict(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr))
        raise RuntimeError(f"Unconfirmed submission for run {row['run']}. See {directory}/submit_error.json")
    state.update(phase="submitted", cluster=int(match[1]))
    atomic(state_path, state)
    print(f"accepted run {row['run']} as {state['cluster']}", flush=True)


def validate_receipt(directory, state, pilot):
    receipt = read(directory / "results/receipt.json")
    identity = receipt["output"]
    product = directory / "results/result.root"
    if (receipt["run"] != state["run"] or receipt["attempt"] != state["attempt"]
            or receipt["schema"] != "3.1+BurstV32" or product.stat().st_size != identity["bytes"]
            or (pilot and receipt["checked_waveform_samples"] is None)):
        raise ValueError("Receipt does not match attempt or validation requirements")
    with product.open("rb") as stream:
        sha = hashlib.sha256()
        for block in iter(lambda: stream.read(8 << 20), b""):
            sha.update(block)
    if sha.hexdigest() != identity["sha256"]:
        raise ValueError("Transferred ROOT digest mismatch")
    job_path = directory / "job.json"
    if job_path.is_file():
        expected = read(job_path).get("waveform_policy", "FULL")
        actual = receipt.get("metrics", {}).get("reconstruction", {}).get("waveform_policy", "FULL")
        if expected != actual:
            raise ValueError(f"Worker waveform policy {actual} differs from requested {expected}")
    return receipt


def reconcile(root, state, queue, pilot):
    path = root / str(state["run"]) / "state.json"
    directory = path.parent / state["attempt"]
    if state["phase"] in ("validated", "failed", "rejected", "retry_authorized"):
        return False, False
    jobs = queue.get(state["attempt"], [])
    active = bool(jobs)
    if not active:
        jobs = ads("condor_history", f'{TAG} == "{state["attempt"]}"')
    if not jobs:
        error = directory / "submit_error.json"
        if state["phase"] == "submitting" and "cluster" not in state and error.is_file():
            result = read(error)
            if result["returncode"] == 1 and AUTH.fullmatch(result["stdout"] + "\n" + result["stderr"]):
                state.update(phase="rejected")
                atomic(path, state)
                return False, False
        state.update(phase="ambiguous")
        atomic(path, state)
        return True, True
    if len(jobs) != 1 or jobs[0]["ProcId"] != 0:
        raise ValueError("Ambiguous attempt identity")
    job, = jobs
    if state.get("cluster", job["ClusterId"]) != job["ClusterId"]:
        raise ValueError("Attempt matches an unexpected cluster")
    status = job["JobStatus"]
    state.update(cluster=job["ClusterId"], condor_status=status)
    if status == 5 and job.get("HoldReasonCode") == 16:
        state.update(phase="spooling")
    elif status == 5:
        state.update(phase="held", hold_reason=job.get("HoldReason"))
    elif status in (3, 4):
        state.update(phase="awaiting_validation")
        atomic(path, state)
        receipt_path = directory / "results/receipt.json"
        if active and not receipt_path.is_file():
            subprocess.run(["condor_transfer_data", str(job["ClusterId"])], cwd=directory,
                           check=True, timeout=180)
        if status == 3 or job.get("ExitBySignal") is True or (job.get("ExitCode") not in (0, None)):
            state.update(phase="failed", exit_code=job.get("ExitCode"), finished=time.time())
        elif receipt_path.is_file():
            validate_receipt(directory, state, pilot)
            state.update(phase="validated", finished=time.time())
        else:
            raise RuntimeError(f"Completed run {state['run']} has no validation receipt")
        atomic(path, state)
        return False, False
    elif status == 2 and (job.get("JobCurrentReconnectAttempt") or 0) > 0:
        state.update(phase="reconnecting", disconnected_since=job.get("JobDisconnectedDate"),
                     reconnect_attempts=job["JobCurrentReconnectAttempt"])
    else:
        state.update(phase="submitted")
        state.pop("disconnected_since", None)
        state.pop("reconnect_attempts", None)
    atomic(path, state)
    return True, job.get("FlashV32Staged") is not True


def tick(root, rows, pilots, bundle, limit, dry, *, waveform_policy="FULL"):
    queue = {}
    for job in ads("condor_q", f"{TAG} isnt undefined", LEASE_FIELDS):
        queue.setdefault(job[TAG], []).append(job)
    paths = sorted(root.glob("*/state.json"))
    states = {state["run"]: state for state in map(read, paths)}
    old_terminal = {s["attempt"]: s for s in map(read, root.glob("*/*/final_state.json"))}
    unmanaged = set(queue) - {s["attempt"] for s in states.values()} - old_terminal.keys()
    for attempt, old in old_terminal.items():
        for job in queue.get(attempt, []):
            if job["JobStatus"] not in (3, 4) and not (
                    old.get("retired_expired_hold") and expired_held(job)):
                raise RuntimeError("An archived attempt was reactivated")
    if unmanaged:
        raise RuntimeError("Campaign-tagged jobs exist without corresponding local state")
    active = staging = 0
    for run, state in states.items():
        if state["phase"] == "retry_authorized" and state.get("retired_expired_hold"):
            if not all(expired_held(j) for j in queue.get(state["attempt"], [])):
                raise RuntimeError("An authorized expired attempt was reactivated")
        used, transferring = reconcile(root, state, queue, run in pilots)
        active += used
        staging += transferring
    counts = Counter(s["phase"] for s in states.values())
    print("campaign", dict(counts), "active", active, "staging permits in use", staging, flush=True)
    if counts["ambiguous"] or counts["held"] or counts["failed"]:
        raise RuntimeError("Campaign paused for scheduler ambiguity, hold, or worker failure")
    if counts["reconnecting"]:
        print("Waiting for Condor starter reconnection without admitting more jobs.", flush=True)
        return False
    stage_a = any(states.get(run, {}).get("phase") != "validated" for run in pilots)
    cap = 8 if stage_a else limit
    if limit == 24 and not stage_a:
        resources_available = ads("condor_status",
                                  'State == "Unclaimed" && Cpus >= 1 && Memory >= 4096 && Disk >= 31457280',
                                  "Name")
        if len(resources_available) < 24:
            cap = 16
    pending = [row for row in rows if (not stage_a or row["run"] in pilots)
               and states.get(row["run"], {}).get("phase", "new") in ("new", "rejected", "retry_authorized")]
    if not dry:
        if shutil.disk_usage(root).free < 15 * 2**30:
            raise RuntimeError("Insufficient independent local product storage")
        for row in pending[:max(0, min(cap-active, STAGE_IN_LIMIT-staging))]:
            approved = root / "controlled_replacement.json"
            excluded = read(approved)["excluded_hosts"] if approved.exists() else ()
            submit(root, row, row["run"] in pilots, bundle, excluded, waveform_policy=waveform_policy)
    return counts["validated"] == len(rows)


def authorize_bootstrap_retry(root, run, bundle):
    path = root / str(run) / "state.json"
    state = read(path)
    if state["phase"] != "failed" or state["exit_code"] != 1 or state.get("bootstrap_retry"):
        raise ValueError(f"Run {run} has no eligible bootstrap failure")
    directory = path.parent / state["attempt"]
    error = (directory / "stderr").read_text()
    if "PermissionError: [Errno 13] Permission denied: ''" not in error or (
            directory / "results/result.root").exists():
        raise ValueError(f"Run {run} lacks the known pre-reconstruction failure evidence")
    if os.stat(directory / "source.tar.gz").st_ino == os.stat(bundle / "source.tar.gz").st_ino:
        raise ValueError("Retry requires a corrected source bundle")
    constraint = f'{TAG} == "{state["attempt"]}"'
    queue = ads("condor_q", constraint)
    history = ads("condor_history", constraint)
    jobs = queue or history
    if (len(jobs) != 1 or any(job["JobStatus"] != 4 or job["ExitCode"] != 1 for job in queue + history)
            or jobs[0]["ClusterId"] != state["cluster"]):
        raise ValueError("Previous cluster is not conclusively complete and failed")
    state.update(phase="retry_authorized", bootstrap_retry=True)
    atomic(path, state)


LEASE_FIELDS = (FIELDS + ",HoldReasonSubCode,VacateReasonCode,LastVacateTime,"
                "LastJobLeaseRenewal,JobLeaseDuration,NumJobStarts,NumJobCompletions,RemoteHost,LastRemoteHost")


def expired_held(job):
    return (job.get("JobStatus") == 5 and job.get("HoldReasonCode") == 26
            and job.get("HoldReasonSubCode") == 0 and job.get("VacateReasonCode") == 1008
            and job.get("NumJobStarts") == 1 and job.get("NumJobCompletions") == 0
            and job.get("LastVacateTime", 0) > 0 and not job.get("RemoteHost")
            and job.get("JobLeaseDuration", 0) > 0 and job.get("LastJobLeaseRenewal", 0) > 0
            and time.time() > job["LastJobLeaseRenewal"] + job["JobLeaseDuration"])


def recover_one(root, rows, pilots, bundle, run, wait):
    from publish import DESTINATION, MOUNT, publish

    if run not in pilots:
        raise ValueError("Recovery is limited to the Stage A selection")
    path = root / str(run) / "state.json"
    journal = root / "controlled_replacement.json"
    state = read(path)
    if journal.exists():
        record = read(journal)
        if record["run"] != run or record["original"]["attempt"] == state["attempt"]:
            raise RuntimeError("A controlled replacement was already reserved. Inspect the journal.")
    else:
        queue = ads("condor_q", f"{TAG} isnt undefined", LEASE_FIELDS)
        held = [j for j in queue if j[TAG] == state["attempt"]]
        history = ads("condor_history", f'{TAG} == "{state["attempt"]}"', LEASE_FIELDS)
        if (len(held) != 1 or history or held[0]["ClusterId"] != state["cluster"]
                or not expired_held(held[0]) or not all(expired_held(j) for j in queue if j["JobStatus"] != 4)):
            raise RuntimeError("Original attempt is not conclusively lease-expired and held")
        if not MOUNT.is_mount() or not DESTINATION.is_dir():
            raise RuntimeError("Experimental publication archive is unavailable")
        old_dir = path.parent / state["attempt"]
        if ((DESTINATION / f"run{run:05d}").exists()
                or any((old_dir / name).exists() for name in
                       ("publication.json", "results/receipt.json", "results/result.root"))):
            raise RuntimeError("Prior output or publication requires reconciliation")
        hosts = sorted({j["LastRemoteHost"].split("@")[-1] for j in queue if expired_held(j)})
        if not all(re.fullmatch(r"[a-zA-Z0-9.-]+", host) for host in hosts):
            raise ValueError("Unexpected execute host name")
        atomic(journal, dict(run=run, original=state, original_classad=held[0], excluded_hosts=hosts))
        state.update(retired_expired_hold=True)
        atomic(path, state)
        submit(root, next(row for row in rows if row["run"] == run), True, bundle, hosts)
    while True:
        state = read(path)
        matches = ads("condor_q", f'{TAG} == "{state["attempt"]}"', LEASE_FIELDS)
        reconcile(root, state, {state["attempt"]: matches} if matches else {}, True)
        print(f"Controlled replacement run {run} cluster {state.get('cluster')} {state['phase']}", flush=True)
        if state["phase"] == "validated":
            with (root / ".publish.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                from compare_recovery import compare
                directory = path.parent / state["attempt"]
                atomic(directory / "v31_compatibility.json", compare(
                    directory / "results/result.root", run))
                publish(directory, state, True)
            return
        if state["phase"] in ("failed", "held", "ambiguous", "rejected") or not wait:
            return
        time.sleep(20)


def authorize_stage_a(root, pilots):
    from publish import DESTINATION, MOUNT

    journal = read(root / "controlled_replacement.json")
    recovered_run = journal["run"]
    state = read(root / str(recovered_run) / "state.json")
    attempt_dir = root / str(recovered_run) / state["attempt"]
    if state["phase"] != "validated" or not (attempt_dir / "v31_compatibility.json").is_file():
        raise RuntimeError("Stage A requires successful replacement and exact v3.1 compatibility")
    receipt = read(attempt_dir / "publication.json")
    marker = DESTINATION / f"run{recovered_run:05d}" / state["attempt"] / "publication.json"
    if not MOUNT.is_mount() or receipt != read(marker):
        raise RuntimeError("Stage A requires a verified replacement publication")
    original_path = root / str(recovered_run) / journal["original"]["attempt"] / "final_state.json"
    original = read(original_path)
    original_jobs = ads("condor_q", f'{TAG} == "{original["attempt"]}"', LEASE_FIELDS)
    if len(original_jobs) != 1 or not expired_held(original_jobs[0]):
        raise RuntimeError("The original replacement target is no longer conclusively retired")
    old_states = []
    for run in pilots:
        if run == recovered_run:
            continue
        path = root / str(run) / "state.json"
        old = read(path)
        matches = ads("condor_q", f'{TAG} == "{old["attempt"]}"', LEASE_FIELDS)
        history = ads("condor_history", f'{TAG} == "{old["attempt"]}"', LEASE_FIELDS)
        directory = path.parent / old["attempt"]
        if (len(matches) != 1 or history or matches[0]["ClusterId"] != old["cluster"]
                or not expired_held(matches[0]) or (DESTINATION / f"run{run:05d}").exists()
                or any((directory / name).exists() for name in
                       ("publication.json", "results/receipt.json", "results/result.root"))):
            raise RuntimeError(f"Run {run} has unresolved prior execution or publication")
        old_states.append((path, old))
    original["retired_expired_hold"] = True
    atomic(original_path, original)
    for path, old in old_states:
        old.update(phase="retry_authorized", retired_expired_hold=True)
        atomic(path, old)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("--wait", action="store_true")
    parser.add_argument("--recover-one", type=int)
    parser.add_argument("--resume-stage-a", action="store_true")
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--retry-bootstrap", type=int, action="append", default=[])
    parser.add_argument("--status", action="store_true", help="Read/reconcile without admitting more jobs")
    parser.add_argument("--max-active", type=int, choices=(8, 16, 24), default=16)
    parser.add_argument("--waveform-policy", type=str.upper, choices=("FULL", "COMPACT"), default="FULL",
                        help="Waveform policy for newly admitted experimental jobs")
    args = parser.parse_args()
    if args.recover_one is not None and args.waveform_policy != "FULL":
        parser.error("--waveform-policy COMPACT is for batch admission")

    root = args.runtime.resolve()
    rows = [r for r in read(root / "inventory.json")["runs"] if r["eligible"]]
    if args.max_active == 24 and not (root / "stage-c-io-reviewed.json").is_file():
        parser.error("24 jobs require a recorded Stage B scratch and archive-I/O review")
    with (root / ".campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = root / "pilot_runs.json"
        if not path.exists():
            atomic(path, pilot_runs(rows))
        pilots = read(path)
        bundle = (args.bundle or root / "bundle").resolve()
        if args.recover_one is not None:
            recover_one(root, rows, pilots, bundle, args.recover_one, args.wait)
            return
        if args.resume_stage_a:
            authorize_stage_a(root, pilots)
        for run in args.retry_bootstrap:
            authorize_bootstrap_retry(root, run, bundle)
        while True:
            if (tick(root, rows, pilots, bundle, args.max_active, args.status,
                     waveform_policy=args.waveform_policy) or not args.wait or args.status):
                return
            time.sleep(20)


if __name__ == "__main__":
    main()

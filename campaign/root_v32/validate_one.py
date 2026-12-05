import argparse
import fcntl
from pathlib import Path
import re
import subprocess
import time
import uuid

import schedule as s
from compare_recovery import compare
from publish import DESTINATION, MOUNT, publish
from validate_iq_v32_exact import compare as exact

run = 5001
reference = Path("/home/mazzitel/HFGW/analysis-work/root-v32-05001-reference-88bb48e/results/result.root")
fields = s.LEASE_FIELDS + ",TransferOutputStats,RemoveReason,VacateReason,ExitStatus,Requirements,NumVacates,MaxTransferOutputMB,RequestCpus,RequestMemory,RequestDisk"
old_attempt = "27ff7028079e4427bc1985b41532243c"

def verified_transfer_hold(snapshot):
    # Match the complete reviewed expression from the preserved transfer HOLD.
    # Condor evaluates it in the same query that returns the exact job ad.
    expected = snapshot["Requirements"]
    if not (isinstance(expected, str) and expected.startswith("/Expr(")
            and "&& (NumJobStarts == 0) &&" in expected):
        raise RuntimeError("Preserved ClassAd lacks the reviewed second-start policy")
    matches = s.ads("condor_q", 'ClusterId == 8765 && ProcId == 0 && '
                    f'FlashV32Attempt == "{old_attempt}" && Requirements =?= false', fields)
    if len(matches) != 1 or not transfer_hold(matches[0], expected):
        raise RuntimeError("Cluster 8765 transfer HOLD or second-start policy changed")
    return matches[0]


def transfer_hold(job, expected):
    return (job.get("ClusterId") == 8765 and job.get("ProcId") == 0
            and job.get("JobStatus") == 5
            and job.get("FlashV32Attempt") == old_attempt
            and job.get("HoldReasonCode") == 33 and job.get("ExitCode") == 0
            and job.get("NumJobStarts") == 1 and job.get("NumVacates", 0) >= 1
            and job.get("HoldReasonSubCode") == 0 and job.get("NumJobCompletions") == 0
            and not job.get("RemoteHost") and job.get("Requirements") == expected
            and "max total download bytes exceeded" in job.get("HoldReason", ""))

def audit(root, d):
    hold = verified_transfer_hold(s.read(d / "8765-before.json")[0])

    def is_verified_hold(job):
        return transfer_hold(job, hold["Requirements"])

    queue = s.ads("condor_q", "FlashV32Attempt isnt undefined", fields)
    if not any(is_verified_hold(job) for job in queue) or any(job["JobStatus"] != 4 and not is_verified_hold(job) for job in queue):
        raise RuntimeError("Campaign still has an unresolved job")
    evidence = []
    for path in sorted(root.glob("*/state.json")) + sorted(root.glob("*/*/final_state.json")):
        old = s.read(path)
        clause = f'FlashV32Attempt == "{old["attempt"]}"'
        active = s.ads("condor_q", clause, fields)
        history = s.ads("condor_history", clause, fields)
        jobs = active or history
        if (len(jobs) != 1 or jobs[0]["ClusterId"] != old["cluster"]
                or any(not (is_verified_hold(job) or job["JobStatus"] == 4 and job.get("ExitCode") == 1
                            or job["JobStatus"] == 3 and job.get("VacateReasonCode") == 1008
                            and job.get("NumJobCompletions") == 0
                            and not job.get("RemoteHost")
                            and job.get("LastJobLeaseRenewal", 0) + job.get("JobLeaseDuration", 0) < time.time())
                       for job in active + history)):
            raise RuntimeError(f"Unresolved prior attempt {old['attempt']}")
        evidence.append(dict(state=old, queue=active, history=history))
    return evidence

def ready(run_dir):
    available = s.ads("condor_status",
        'PartitionableSlot =?= true && State == "Unclaimed" && Cpus >= 1 && Memory >= 4608 && Disk >= 33554432',
        "Name,Machine,Cpus,Memory,Disk")
    if not available:
        raise RuntimeError("No compatible live execute slot")
    if not MOUNT.is_mount() or not DESTINATION.is_dir() or (DESTINATION / "run05001").exists():
        raise RuntimeError("Publication destination needs reconciliation")
    partial = run_dir / old_attempt / "results/result.root"
    from publish import digest
    if (partial.stat().st_size != 1073740028 or digest(partial) !=
            "3bc1819e5864ea8ff1734fb1094d9a3f1ad539309d3c14c593c12c7cb6eb131e"):
        raise RuntimeError("Prior partial output changed")
    if any(p != partial for p in run_dir.glob("*/results/result.root")) or any(run_dir.glob("*/publication.json")):
        raise RuntimeError("A prior product requires reconciliation")

    return available

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("runtime", type=Path)
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args()
    root = args.runtime
    d = root / "validation-transfer4096.Bfdx4G6e"
    run_dir = root / str(run)
    state_path = run_dir / "state.json"
    journal = d / "submission.json"
    if args.audit_only:
        with (root / ".campaign.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if journal.exists():
                raise RuntimeError("Existing submission journal requires reconciliation")
            evidence = audit(root, d)
            available = ready(run_dir)
        print(f"Preflight passed for {len(evidence)} prior states and {len(available)} resource-fit slots")
        return

    with (root / ".campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not journal.exists():
            s.atomic(d / "prior-attempts.json", audit(root, d))
            s.atomic(d / "slots.json", ready(run_dir))
            row = next(r for r in s.read(root / "inventory.json")["runs"] if r["run"] == run and r["eligible"])
            previous = s.read(state_path)
            attempt = uuid.uuid4().hex
            attempt_dir = run_dir / attempt
            s.prepare(attempt_dir, row, True, attempt, d / "bundle")
            desc = attempt_dir / "job.sub"
            value = desc.read_text()
            value = re.sub(r"^request_memory = .*$", "request_memory = 4608MB", value, flags=re.M)
            value = re.sub(r"^request_disk = .*$", "request_disk = 32GB", value, flags=re.M)
            desc.write_text(value)
            subprocess.run(["condor_submit", "-dry-run", str(d/"prepared.classad"), "job.sub"],
                           cwd=attempt_dir, check=True)
            for setting in ("MaxTransferOutputMB=4096", "RequestCpus=1", "RequestMemory=4608", "RequestDisk=33554432"):
                if setting not in (d/"prepared.classad").read_text().splitlines():
                    raise RuntimeError(f"Incorrect dry-run setting: {setting}")
            old_file = run_dir / previous["attempt"] / "final_state.json"
            if not old_file.exists():
                s.atomic(old_file, previous)
            state = dict(attempt=attempt, run=run, phase="submitting", started=time.time())
            s.atomic(journal, state)
            s.atomic(state_path, state)
            result = subprocess.run(["condor_submit","-spool","job.sub"], cwd=attempt_dir,
                                    capture_output=True, text=True, timeout=90)
            s.atomic(d / "submission-output.json",
                     dict(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr))
            match = re.search(r"1 job\(s\) submitted to cluster (\d+)\.", result.stdout)
            if result.returncode or not match:
                raise RuntimeError("Unconfirmed submission. Journal retained.")
            state.update(phase="submitted", cluster=int(match[1]))
            s.atomic(state_path, state)
            print(f"Accepted {state['cluster']} {attempt}",flush=True)
        state = s.read(state_path)
        if state["attempt"] != s.read(journal)["attempt"]:
            raise RuntimeError("Validation attempt identity changed")
        attempt_dir = run_dir / state["attempt"]
        while True:
            jobs = s.ads("condor_q", f'FlashV32Attempt == "{state["attempt"]}"', fields)
            s.atomic(d / "latest-queue.json", jobs)
            if any(tuple(j.get(k) for k in ("RequestCpus","RequestMemory","RequestDisk","MaxTransferOutputMB"))
                   != (1,4608,33554432,4096) for j in jobs):
                raise RuntimeError("Site ClassAd differs from tested resource or transfer profile")
            if any(j.get("JobDisconnectedDate") for j in jobs):
                raise RuntimeError("Starter disconnected. Preserved CLASSAD and stopped validation admissions.")
            s.reconcile(root, state, {state["attempt"]:jobs} if jobs else {}, True)
            print(state["phase"], state.get("cluster"), flush=True)
            if state["phase"] == "validated":
                receipt = s.read(attempt_dir / "results/receipt.json")
                if int((attempt_dir / "results/exit_code").read_text()) != 0:
                    raise RuntimeError("Worker exit status is not zero")
                local = attempt_dir / "results/result.root"
                s.atomic(attempt_dir / "v31_compatibility.json", compare(local,run))
                s.atomic(attempt_dir / "exact-regression.json", exact(reference,local))
                with (root / ".publish.lock").open("a") as publication_lock:
                    fcntl.flock(publication_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    if not MOUNT.is_mount() or not DESTINATION.is_dir():
                        raise RuntimeError("Experimental publication mount unavailable")
                    publish(attempt_dir,state,True)
                print(s.read(attempt_dir / "publication.json")["remote_path"], flush=True)
                break
            if state["phase"] in ("held","failed","ambiguous","rejected"):
                raise RuntimeError(f"Validation stopped in {state['phase']}")
            time.sleep(20)


if __name__ == "__main__":
    main()

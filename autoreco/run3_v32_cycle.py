#!/usr/bin/env python3
"""Parallel, read-only-plannable Run3 Revision 5 scheduler.

This lane never writes the v3.1 logbook reconstruction fields.  It uses the
existing Revision 5 submission generator and worker, with its own runtime,
state, lock and retry accounting.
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
import time
import uuid

from googletool import get_headers, open_google_sheet, read_all_records
from run3_storage import gfal
from campaign.root_v32.generate_submission import write_job
from notify import Notifier

RUN_RE = re.compile(r"run(\d{5})\.mid\.gz$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
HEX8 = re.compile(r"^[0-9a-f]{8}$")


def load_settings(path):
    value=json.loads(Path(path).read_text())
    required={"schema","enabled","stream","version","activation_boundary","historical_backfill",
              "run_min","run_max","max_active","max_submit_per_cycle","max_attempts","retry_days",
              "runtime_dir","source_repo","production_config","raw","output","condor","notifications"}
    if set(value) != required or value["schema"] != "flash-autoreco-v32-scheduler-v1":
        raise ValueError("invalid Revision 5 v3.2 scheduler configuration fields")
    if value["version"] != "3.2" or value["stream"] != "autoreco-v32":
        raise ValueError("invalid v3.2 stream identity")
    if not value["historical_backfill"] and int(value["activation_boundary"]) < int(value["run_min"]):
        raise ValueError("activation boundary precedes configured run minimum")
    for key in ("max_active","max_submit_per_cycle","max_attempts","retry_days"):
        if int(value[key]) < 1:
            raise ValueError(f"invalid positive scheduler parameter: {key}")
    raw=value["raw"]; output=value["output"]
    if raw.get("required_release_value") != 0 or raw.get("require_sha256") is not True:
        raise ValueError("v3.2 requires released RAW rows and remote SHA-256")
    if raw.get("checksum_source") != "GFAL remote gfal-sum":
        raise ValueError("unsupported RAW checksum source")
    if output.get("filename") != "runNNNNN_iq_v3.2.root" or output.get("collision_policy") != "reject_incompatible_existing":
        raise ValueError("invalid v3.2 output contract")
    return value


def run_number(record):
    try:
        value=int(float(str(record.get("run","")).strip()))
        if value >= 0: return value
    except (TypeError,ValueError): pass
    match=RUN_RE.search(str(record.get("filename","")).strip())
    return int(match.group(1)) if match else None


def raw_url(settings, run):
    return settings["raw"]["endpoint"].rstrip("/")+"/"+settings["raw"]["directory"].strip("/")+f"/run{run:05d}.mid.gz"


def output_url(settings, run):
    return settings["output"]["endpoint"].rstrip("/")+"/"+settings["output"]["directory"].strip("/")+f"/run{run:05d}_iq_v3.2.root"


def released(record, settings):
    try: return int(float(str(record.get(settings["raw"]["release_field"],"")).strip())) == int(settings["raw"]["required_release_value"])
    except (TypeError,ValueError): return False


def eligible_records(records, settings):
    result=[]
    reasons=Counter()
    lower=max(int(settings["run_min"]), int(settings["activation_boundary"])) if not settings["historical_backfill"] else int(settings["run_min"])
    upper=settings["run_max"]
    for record in records:
        run=run_number(record)
        if run is None: reasons["invalid_run"]+=1; continue
        if run < lower: reasons["before_activation_boundary"]+=1; continue
        if upper is not None and run > int(upper): reasons["after_run_max"]+=1; continue
        if str(record.get("filename","")).strip() != f"run{run:05d}.mid.gz": reasons["filename_mismatch"]+=1; continue
        if not released(record, settings): reasons["raw_not_released"]+=1; continue
        result.append((run,record))
    return sorted(result),dict(reasons)


def parse_checksum(output, algorithm):
    match=re.search(r"([0-9a-fA-F]{64}|[0-9a-fA-F]{8})\s*$",output.strip())
    if not match: raise ValueError(f"GFAL did not return a {algorithm} checksum")
    value=match.group(1).lower()
    if algorithm == "SHA256" and not HEX64.fullmatch(value): raise ValueError("invalid remote SHA-256")
    if algorithm == "ADLER32" and not HEX8.fullmatch(value): raise ValueError("invalid remote ADLER32")
    return value


def raw_manifest(settings, run):
    url=raw_url(settings,run)
    size_output=gfal("stat",url,missing=True)
    if size_output is None: return None,"raw_missing"
    match=re.search(r"(?m)^\s*Size:\s*(\d+)",size_output)
    if not match or int(match.group(1)) <= 0: return None,"raw_size_unavailable"
    try:
        sha=parse_checksum(gfal("sum",url,settings["raw"]["sha256_algorithm"]),"SHA256")
        adler=parse_checksum(gfal("sum",url,settings["raw"]["adler32_algorithm"]),"ADLER32")
    except Exception as error:
        return None,"raw_checksum_unavailable:"+str(error)
    return {"url":url,"bytes":int(match.group(1)),"sha256":sha,"adler32":adler,"checksum_source":settings["raw"]["checksum_source"]},None


def runtime_local(path):
    path=Path(path); path.mkdir(parents=True,exist_ok=True)
    return path


def read_states(runtime):
    result={}
    for state_path in Path(runtime).glob("run*/state.json"):
        try:
            state=json.loads(state_path.read_text())
            result[int(state["run"])] = state
        except (OSError,ValueError,KeyError):
            result.setdefault(-1,{}).setdefault("invalid",[]).append(str(state_path))
    return result


def condor_ads(command, constraint):
    try:
        result=subprocess.run([command,"-constraint",constraint,"-afj","ClusterId","ProcId","JobStatus","ExitCode","FlashV32Run"],capture_output=True,text=True,check=True)
    except (OSError,subprocess.CalledProcessError) as error:
        return [],f"{command}_unavailable:{error}"
    try: return json.loads(result.stdout or "[]"),None
    except json.JSONDecodeError as error: return [],f"{command}_invalid_json:{error}"


def active_jobs(run):
    return condor_ads("condor_q",f"FlashV32Run == {int(run)}")


def existing_product(settings, run):
    url=output_url(settings,run)
    try:
        stat=gfal("stat",url,missing=True)
        if stat is None: return {"status":"absent","url":url}
        match=re.search(r"(?m)^\s*Size:\s*(\d+)",stat)
        adler=parse_checksum(gfal("sum",url,"ADLER32"),"ADLER32")
        return {"status":"present_remote_identity_only","url":url,"bytes":int(match.group(1)) if match else None,"adler32":adler,"action":"reconcile_and_skip"}
    except Exception as error:
        return {"status":"unavailable","url":url,"error":str(error),"action":"manual_reconciliation_required"}


def plan(settings, records, runtime, *, query_remote=True):
    candidates,blocked=eligible_records(records,settings); states=read_states(runtime); rows=[]; active=0; proposed=0
    for run,record in candidates:
        state=states.get(run,{})
        jobs,job_error=active_jobs(run)
        occupied=bool(jobs) or state.get("phase") in {"submitted","running","validating"}
        if jobs: active+=1
        product=existing_product(settings,run) if query_remote else {"status":"not_queried"}
        manifest,manifest_error=raw_manifest(settings,run) if query_remote and product.get("status")=="absent" else (None,"not_needed")
        eligible=not occupied and product.get("status")=="absent" and manifest is not None
        if eligible and proposed < int(settings["max_submit_per_cycle"]) and active+proposed < int(settings["max_active"]):
            action="submit"; proposed+=1
        elif product.get("status")=="present_remote_identity_only": action="reconcile_existing_skip"
        elif not query_remote: action="remote_query_disabled"
        elif occupied: action="active_or_state_occupied"
        elif manifest_error: action=manifest_error
        else: action="not_submitted_limit"
        rows.append({"run":run,"filename":record.get("filename"),"v31_reco_done":record.get("reco_done"),"raw_url":raw_url(settings,run),"v32_destination":output_url(settings,run),"active_jobs":jobs,"job_query_error":job_error,"state":state,"existing_product":product,"raw_manifest":manifest,"raw_manifest_error":manifest_error,"action":action})
    return {"stream":settings["stream"],"version":settings["version"],"captured_utc":datetime.now(timezone.utc).isoformat(),"dry_run":True,"active_v32_jobs":active,"proposed_submissions":proposed,"blocked_counts":blocked,"runs":rows}


def notify_failure(settings, runtime, run, title, message, reference):
    if not settings["notifications"].get("enabled", True):
        return
    webhook=runtime.parent / "discord-notifications.json"
    if webhook.is_file():
        Notifier(webhook, 0).fault(f"{settings['notifications']['incident_prefix']}:{run}", title, message, reference, run=run)


def submit_one(settings, row, runtime):
    run=row["run"]; manifest=row["raw_manifest"]
    run_dir=runtime/f"run{run:05d}"; run_dir.mkdir(parents=True,exist_ok=True)
    state_path=run_dir/"state.json"
    attempt=uuid.uuid4().hex; attempt_dir=run_dir/attempt
    write_job(Path(settings["source_repo"]),run,manifest,attempt_dir,Path(settings["production_config"]),"production")
    try:
        result=subprocess.run(["condor_submit","-spool",f"run{run:05d}.sub"],cwd=attempt_dir,capture_output=True,text=True,check=True)
    except Exception as error:
        state={"run":run,"stream":settings["stream"],"version":settings["version"],"attempt":attempt,"attempt_number":1,"phase":"failed","failed_utc":datetime.now(timezone.utc).isoformat(),"error":str(error),"destination":output_url(settings,run)}
        state_path.write_text(json.dumps(state,indent=2,sort_keys=True)+"\n")
        notify_failure(settings,runtime,run,"v3.2 submission failed",str(error),state_path)
        raise
    state={"run":run,"stream":settings["stream"],"version":settings["version"],"attempt":attempt,"attempt_number":int(json.loads(state_path.read_text()).get("attempt_number",0))+1 if state_path.exists() else 1,"phase":"submitted","submitted_utc":datetime.now(timezone.utc).isoformat(),"submit_stdout":result.stdout,"raw":manifest,"destination":output_url(settings,run)}
    state_path.write_text(json.dumps(state,indent=2,sort_keys=True)+"\n")
    return state


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config",type=Path,required=True)
    ap.add_argument("--dry-run",action="store_true")
    ap.add_argument("--activate",action="store_true",help="submit the planned v3.2 jobs; never implied by dry-run")
    ap.add_argument("--records-json",type=Path,help="offline test/inspection records; otherwise read the live logbook")
    ap.add_argument("--no-remote-query",action="store_true")
    args=ap.parse_args(argv); settings=load_settings(args.config)
    if not args.dry_run and not args.activate: ap.error("choose --dry-run or explicit --activate")
    if args.activate and not settings["enabled"]: ap.error("v3.2 scheduler is disabled in configuration")
    records=json.loads(args.records_json.read_text()) if args.records_json else read_all_records(open_google_sheet())
    runtime=Path(settings["runtime_dir"])
    if args.dry_run:
        result=plan(settings,records,runtime,query_remote=not args.no_remote_query)
        print(json.dumps(result,indent=2,sort_keys=True))
        return
    runtime=runtime_local(runtime)
    lock=runtime/".autoreco-v32.lock"
    with lock.open("a") as handle:
        fcntl.flock(handle,fcntl.LOCK_EX)
        result=plan(settings,records,runtime,query_remote=True)
        print(json.dumps(result,indent=2,sort_keys=True))
        if args.activate:
            for row in result["runs"]:
                if row["action"] == "submit":
                    submit_one(settings,row,runtime)

if __name__ == "__main__": main()

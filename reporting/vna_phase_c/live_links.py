"""Append live logbook timing and independent endpoint evidence to Phase C."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import struct
import sys

from associate import clocks, content_witness, describe_changes, match_epochs, open_product
from fitting import digest, trace
from process import put, read

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vna_phase_b"))
from audit import BASE, logbook_inventory
from configurations import signature


def odb_payloads(root, raw, run):
    path = root / f"run{run:05d}_iq_v3.1.root"
    if path.is_file():
        with open_product(path) as product:
            for side in ("BOR", "EOR"):
                key = f"odb/{side}/0"
                if key in product.file:
                    yield path, side, product.file[key][:].tobytes()
        return
    path = raw / f"run{run:05d}.mid.gz"
    with gzip.open(path, "rb") as stream:
        event, _, serial, _, length = struct.unpack("<HHIII", stream.read(16))
        if event != 0x8000 or serial != run or not 0 < length <= 32 * 1024**2:
            raise ValueError("Invalid MIDAS BOR header")
        payload = stream.read(length)
        if len(payload) != length:
            raise ValueError("Truncated MIDAS BOR")
        yield path, "BOR", payload


def endpoint(run, row, root, raw, candidates, arrays):
    evidence = dict(run=run, group=row["subrun_group"], snapshots={}, witnesses=[], errors=[])
    try:
        for path, side, payload in odb_payloads(root, raw, run):
            snapshot = json.loads(payload.rstrip(b"\0"))
            info = snapshot["Runinfo"]
            if int(str(info["Run number"]), 0) != run:
                raise ValueError("ODB run number differs from logbook")
            label = "Start" if side == "BOR" else "Stop"
            epoch = int(str(info[f"{label} time binary"]), 0)
            field = "start_epoch" if side == "BOR" else "end_epoch"
            settings = signature(snapshot["Equipment"])
            matched = int(row[field]) == epoch
            boundary = dict(path=str(path), sha256=digest(payload), epoch=epoch, settings=settings,
                            logbook_epoch_matches=matched)
            evidence["snapshots"][side] = boundary
            if matched:
                for session, clock, epochs in candidates:
                    if match_epochs(settings, epochs):
                        stored = snapshot["Equipment"]["VNA"]["vnaCalib"]
                        evidence["witnesses"].append(content_witness(
                            evidence, side, boundary, stored, session, clock, epochs, arrays))
    except (OSError, ValueError, KeyError, TypeError, struct.error) as error:
        evidence["errors"].append(str(error))
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("phase_b", "refresh", "legacy", "root", "raw", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    baseline = read(BASE / "acquisition_snapshot.json")
    _, old_groups, _ = logbook_inventory(read(args.phase_b / "logbook_validation_read.json"), baseline)
    capture = args.refresh / "logbook_readonly.json"
    runs, groups, _ = logbook_inventory(read(capture), baseline)
    prior_groups = {g["group"]: g for g in old_groups}
    changed = [g for g in groups if g["runs"] != prior_groups.get(g["group"], {}).get("runs")]
    endpoints = {g[field] for g in changed for field in ("first_run", "last_run")}
    sessions = read(args.refresh / "measurement_sessions.json")
    incremental = {s["id"] for s in read(args.refresh / "incremental_sessions.json")}
    candidates = [(s, clock, epochs) for s in sessions for clock, epochs in clocks(s["files"]).items()]
    arrays = {f["filename"]: trace(f) for s in sessions for f in s["files"].values()}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(endpoint, r["run_number"], r, args.root, args.raw, candidates, arrays)
                   for r in runs if r["run_number"] in endpoints]
        observations = [future.result() for future in futures]

    timings = defaultdict(list)
    for s, clock, epochs in candidates:
        if s["id"] not in incremental:
            continue
        a, z = (datetime.fromtimestamp(t, timezone.utc) for t in (min(epochs.values()), max(epochs.values())))
        for group in groups:
            start, end = [datetime.fromisoformat(group[k]) for k in ("first_start_utc", "last_end_utc")]
            if a <= end and z >= start:
                timings[s["id"]].append(dict(group=group["group"], clock=clock,
                                             relation="within" if start <= a <= z <= end else "overlap"))
    witnessed = defaultdict(list)
    for observation in observations:
        for w in observation["witnesses"]:
            witnessed[w["id"], w["group"]].append(w)
    links = read(args.legacy / "association_decisions.json")
    lookup = {(r["id"], r["group"]): r for r in links}
    for (identifier, group), samples in witnessed.items():
        matched = [s for s in samples if s["all_prefixes_match"]
                   and s["setpoint_matches"] and s["complete_before_boundary"]]
        old = lookup.get((identifier, group))
        status = "conditional" if matched else "ambiguous"
        if old and old["status"] in ("conditional", "verified"):
            status = old["status"]
        lookup[identifier, group] = dict(id=identifier, group=group, mode=samples[0]["mode"],
                                         status=status, previous_status=old["status"] if old else "unassigned",
                                         prior_refresh_link=old, matching_boundaries=matched,
                                         all_epoch_witnesses=samples,
                                         timing_hypotheses=timings[identifier],
                                         limit="Endpoint storage evidence. Operational selection and continuous configuration remain unresolved.")
        lookup.pop((identifier, None), None)
    for row in lookup.values():
        if row["id"] in incremental:
            row["timing_hypotheses"] = timings[row["id"]]

    by_run = {o["run"]: o for o in observations}
    config = []
    for group in changed:
        first, last = (by_run[group[k]] for k in ("first_run", "last_run"))
        bor, eor = first["snapshots"].get("BOR"), last["snapshots"].get("EOR")
        comparable = bor and eor and bor["logbook_epoch_matches"] and eor["logbook_epoch_matches"]
        config.append(dict(group=group["group"], first=first["run"], last=last["run"],
                           endpoint_changes=describe_changes(bor["settings"], eor["settings"]) if comparable else None,
                           coverage="group endpoints"))
    put(args.output / "association_decisions.json", list(lookup.values()))
    put(args.output / "live_odb_observations.json", observations)
    put(args.output / "live_subrun_groups.json", groups)
    put(args.output / "live_run_membership.json", runs)
    put(args.output / "live_configuration_transitions.json", config)
    put(args.output / "live_association_provenance.json",
        dict(logbook_sha256=digest(capture.read_bytes()),
             script_sha256=digest(Path(__file__).read_bytes()),
             associate_sha256=digest(Path(__file__).with_name("associate.py").read_bytes())))
    print("Runs", len(runs), "groups", len(groups), "changed groups", len(changed),
          "endpoints", len(observations), "matched snapshots",
          sum(s["logbook_epoch_matches"] for o in observations for s in o["snapshots"].values()))
    print("Incremental links", Counter(r["status"] for r in lookup.values() if r["id"] in incremental))


if __name__ == "__main__":
    main()

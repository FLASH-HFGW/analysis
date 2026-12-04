"""Reconcile pre-campaign VNA trace bytes with the first acquisition BOR."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from inventory import bor

PORTS = ("S12", "S21", "S22")
ROME = ZoneInfo("Europe/Rome")


def read(path):
    return json.loads(path.read_text())


def epochs(session, zone):
    return {p: int(datetime.fromisoformat(session["files"][p]["filename_time"])
                   .replace(tzinfo=zone).timestamp()) for p in PORTS}


def audit(session, fit, stored, start, links):
    matches = {}
    trial_clocks = {}
    for port in PORTS:
        record = session["files"][port]
        raw = Path(record["path"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != record["sha256"]:
            raise ValueError(f"Trace digest mismatch: {record['path']}")
        trace = np.loadtxt(raw.splitlines())
        for index, suffix in enumerate(("Real", "Imag")):
            key = f"{port}cav_data{suffix}"
            reference = np.asarray(stored.get(key, []))
            data = trace[:, 1:].ravel()
            matches[key] = bool(len(reference) and np.array_equal(data[index:index+len(reference)], reference))
    for label, zone in (("Europe/Rome", ROME), ("UTC", timezone.utc)):
        stamps = epochs(session, zone)
        trial_clocks[label] = dict(file_epochs=stamps, complete_before_bor=max(stamps.values()) < start,
                                  all_odb_epochs_match=all(
                                      stored.get(f"{p}cav_data{part}/key", {}).get("last_written") == stamps[p]
                                      for p in PORTS for part in ("Real", "Imag")))
    grid = session["files"]["S22"]
    center = (grid["grid_first_hz"] + grid["grid_last_hz"]) / 2
    mode_index = ("TM010", "TM011", "TM012").index(session["mode"]) + 1
    setpoint = stored.get(f"freq_mode{mode_index}")
    observed = all(matches.values()) and center == setpoint and any(
        c["complete_before_bor"] and c["all_odb_epochs_match"] for c in trial_clocks.values())
    return dict(session=session, fit=fit, clock_hypotheses=trial_clocks, array_prefix_matches=matches,
                center_hz=center, bor_setpoint_hz=setpoint, stored_at_first_bor=observed,
                phase_c_links=links, campaign_status="conditional" if observed else "unassigned",
                applicability="Operational selection and sweep-time RF routing unresolved.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("phase_c_refresh", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prior = args.phase_c_refresh
    rows = read(args.inventory)["runs"]
    first = rows[0]
    start, odb, sha = bor(Path(first["path"]), first["run"])
    if first["bor_sha256"] != sha:
        raise ValueError("BOR digest differs from inventory")
    sessions = read(prior / "measurement_sessions.json")
    fits = {r["id"]: r for r in read(prior / "adaptive_results.json")}
    links = read(prior / "live_associations/association_decisions.json")
    stored = odb["Equipment"]["VNA"]["vnaCalib"]
    # Review all sweeps completed during the preceding hour under either clock.
    candidates = []
    for s in sessions:
        if any(0 < start - max(epochs(s, zone).values()) <= 3600 for zone in (ROME, timezone.utc)):
            candidates.append(audit(s, fits[s["id"]], stored, start, [r for r in links if r["id"] == s["id"]]))
    transitions = []
    previous = None
    for row in rows:
        if row.get("eligible") and row["configuration_sha256"] != previous:
            transitions.append(dict(run=row["run"], bor=row["logbook_bor"],
                                    configuration=row["settings"]))
            previous = row["configuration_sha256"]
    with args.output.open("x") as stream:
        json.dump(dict(first_run=first["run"], first_bor=first["logbook_bor"], bor_sha256=sha,
                       phase_c_source=str(prior), sweep_candidates=candidates,
                       observed_configuration_transitions=transitions), stream, indent=2)
        stream.write("\n")
    for item in candidates:
        print(item["session"]["id"], item["session"]["mode"], item["fit"]["status"], item["campaign_status"])


if __name__ == "__main__":
    main()

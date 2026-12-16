"""Reconcile endpoint ODB array witnesses with the Phase B associations."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import numpy as np

from fitting import MODES, PORTS, digest, scientific_summary, trace
from process import put, read

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "examples"))
from iq_products import open_product


ZONES = {"Europe/Rome": ZoneInfo("Europe/Rome"), "UTC": timezone.utc}


def triplet_names(files):
    return frozenset(record["filename"] for record in files.values())


def clocks(files):
    return {
        label: {port: int(datetime.fromisoformat(files[port]["filename_time"]).replace(tzinfo=zone).timestamp())
                for port in PORTS}
        for label, zone in ZONES.items()
    }


def match_epochs(settings, epochs):
    array_epochs = settings["vna_setpoints_and_array_epochs"]
    return all(array_epochs.get(f"{p}cav_data{part}/key") == epochs[p]
               for p in PORTS for part in ("Real", "Imag"))


def content_witness(record, side, boundary, stored, session, clock, epochs, arrays):
    equality = {}
    for p in PORTS:
        trace_data = arrays[session["files"][p]["filename"]][:, 1:].ravel()
        for index, part in enumerate(("Real", "Imag")):
            values = np.asarray(stored.get(f"{p}cav_data{part}", []))
            prefix = trace_data[index:index + len(values)]
            equality[p + part] = bool(len(values) and np.array_equal(values, prefix))
    grid = session["files"]["S22"]
    nominal = (grid["grid_first_hz"] + grid["grid_last_hz"]) / 2
    setpoint = stored.get(f"freq_mode{MODES.index(session['mode']) + 1}")
    return dict(
        id=session["id"], mode=session["mode"], group=record["group"],
        run=record["run"], side=side, odb_sha256=boundary["sha256"],
        clock=clock, trace_epochs=epochs, prefixes_match=equality,
        all_prefixes_match=all(equality.values()),
        complete_before_boundary=max(epochs.values()) < boundary["epoch"],
        recorded_nominal_rf_hz=setpoint, sweep_center_hz=nominal,
        setpoint_matches=setpoint == nominal,
    )


def array_witness(record, candidates, arrays):
    evidence = []
    errors = []
    if not candidates:
        return evidence, errors
    try:
        with open_product(Path(record["path"])) as product:
            for side, matches in candidates.items():
                boundary = record["boundaries"][side]
                blob = product.file[f"odb/{side}/0"][:].tobytes()
                if digest(blob) != boundary["sha256"]:
                    errors.append(dict(run=record["run"], side=side, error="ODB SHA-256 disagrees with Phase B"))
                    continue
                stored = json.loads(blob.rstrip(b"\0"))["Equipment"]["VNA"]["vnaCalib"]
                evidence.extend(content_witness(record, side, boundary, stored, session, clock, epochs, arrays)
                                for session, clock, epochs in matches)
    except (OSError, KeyError, ValueError, TypeError) as error:
        errors.append(dict(run=record["run"], error=str(error)))
    return evidence, errors


def transition(section):
    return {
        "vna_setpoints_and_array_epochs": "direct VNA measurement or nominal setpoint evidence",
        "vna_sweep": "VNA measurement settings; endpoint menu values may postdate the recorded sweep",
        "shared_fit": "completion metadata; a pointer change alone does not establish a cavity change",
        "switch": "routing change; compare commanded and observed states and sweep-time routing",
        "lo_pump": "receiver or pump setting change; cavity slope applicability requires routing and operating evidence",
        "pump_map": "pump calibration reference; applicability requires the selected pump setting",
        "bias_gain": "receiver bias or gain evidence; investigate operating state and measurement plane",
        "adc": "ADC sampling or range; affects acquisition/readout, not the standalone VNA fit",
    }[section]


def describe_changes(before, after):
    changes = []
    for section in sorted(before.keys() | after.keys()):
        old, new = before.get(section), after.get(section)
        if old == new:
            continue
        if isinstance(old, dict) and isinstance(new, dict):
            fields = [{"field": k, "before": old.get(k), "after": new.get(k)}
                      for k in sorted(old.keys() | new.keys()) if old.get(k) != new.get(k)]
        else:
            fields = [dict(before=old, after=new)]
        changes.append(dict(section=section, interpretation=transition(section), fields=fields))
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase_b", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("--decisions", type=Path, help="Separate destination for revised association evidence")
    args = parser.parse_args()
    b, db = args.phase_b, args.database
    out = args.decisions or db
    out.mkdir(exist_ok=True)
    groups = read(b / "results/group_evidence.json")
    sessions = read(db / "measurement_sessions.json")
    old_links = read(b / "results/calibration_to_subrun.json")
    archived = read(db / "archived_twpa_fit_records.json")
    adaptive = read(db / "adaptive_results.json") if (db / "adaptive_results.json").exists() else []
    scientific_by_id = {r["id"]: scientific_summary(r) for r in archived + adaptive}
    raw = Path(sessions[0]["files"]["S12"]["path"]).parent
    for old in archived:
        files = {}
        for port, name in old["files"].items():
            date = name.removesuffix(".txt").rsplit("_", 2)[-2:]
            path = raw / name
            file = dict(filename=name, path=str(path), sha256=old["sha256"][name],
                        filename_time=date[0] + "T" + date[1].replace("-", ":"))
            data = trace(file)
            file.update(grid_first_hz=float(data[0, 0]), grid_last_hz=float(data[-1, 0]))
            files[port] = file
        sessions.append(dict(id=old["id"], mode=old["mode"], files=files, archived=True))
    arrays = {}
    endpoints = list(map(json.loads, (b / "results/bor_eor.jsonl").open()))
    clock_lookup = [(s, label, ep) for s in sessions for label, ep in clocks(s["files"]).items()]
    jobs = []
    for record in endpoints:
        matches = {}
        for side, boundary in record["boundaries"].items():
            if not boundary["logbook_epoch_matches"]:
                continue
            hits = [entry for entry in clock_lookup if match_epochs(boundary["settings"], entry[2])]
            for session, _, _ in hits:
                for file in session["files"].values():
                    if file["filename"] not in arrays:
                        arrays[file["filename"]] = trace(file)
            if hits:
                matches[side] = hits
        jobs.append((record, matches))
    witnesses, errors = [], []
    with ThreadPoolExecutor(max_workers=12) as executor:
        futures = [executor.submit(array_witness, record, matches, arrays) for record, matches in jobs]
        for future in futures:
            samples, failures = future.result()
            witnesses.extend(samples)
            errors.extend(failures)
    put(out / "odb_witnesses.json", dict(witnesses=witnesses, errors=errors,
                                        phase_b_endpoints_sha256=digest((b / "results/bor_eor.jsonl").read_bytes())))
    by_file = {triplet_names(s["files"]): s["id"] for s in sessions}
    prior = {(record["fit_id"], link["group"]): link for record in old_links for link in record["groups"]}
    witnesses_by_key = defaultdict(list)
    for row in witnesses:
        witnesses_by_key[row["id"], row["group"]].append(row)
    links = []
    configurations = []
    endpoints_by_run = {r["run"]: r for r in endpoints}
    for group in groups:
        gid = group["group"]
        first, last = (endpoints_by_run[group[k]] for k in ("first_run", "last_run"))
        first_bor, last_eor = (r["boundaries"].get(side) for r, side in ((first, "BOR"), (last, "EOR")))
        c = dict(group=gid, first_run=first["run"], last_run=last["run"],
                 endpoint_changes=describe_changes(first_bor["settings"], last_eor["settings"])
                 if first_bor and last_eor else None, within_endpoint_run_changes={},
                 unresolved_interior=group["current_root_configuration"]["unreviewed_runs"],
                 missing_endpoint_runs=group["current_root_configuration"]["missing_runs"],
                 archived_run_configuration=group["mode_summary"])
        for endpoint in (first, last):
            bd = endpoint["boundaries"]
            if {"BOR", "EOR"} <= bd.keys():
                c["within_endpoint_run_changes"][endpoint["run"]] = describe_changes(
                    bd["BOR"]["settings"], bd["EOR"]["settings"])
        configurations.append(c)
        pointers = defaultdict(list)
        for pointer in group["endpoint_completion_pointers"]:
            identifier = by_file.get(frozenset(pointer["files"]))
            if identifier:
                pointers[identifier].append(pointer)
        start = datetime.fromisoformat(group["first_start_utc"])
        end = datetime.fromisoformat(group["last_end_utc"])
        for session in sessions:
            identifier = session["id"]
            key = identifier, gid
            old = prior.get(key)
            samples = witnesses_by_key[key]
            pointers_for_fit = pointers[identifier]
            if not (old or samples or pointers_for_fit):
                continue
            matched = [r for r in samples if r["all_prefixes_match"] and r["setpoint_matches"]
                       and r["complete_before_boundary"]]
            status = "conditional" if matched else "ambiguous"
            if old and old["status"] in ("conditional", "verified"):
                status = old["status"]
            periods = {}
            for zone, file_epochs in clocks(session["files"]).items():
                a, z = (datetime.fromtimestamp(v, timezone.utc) for v in
                        (min(file_epochs.values()), max(file_epochs.values())))
                periods[zone] = ("before_group" if z < start else "within_group"
                                 if start <= a and z <= end else "overlaps_or_after_group")
            links.append(dict(id=identifier, group=gid, mode=session["mode"], status=status,
                              **scientific_by_id.get(identifier, dict.fromkeys(("f0_hz", "loaded_q", "q0", "beta1", "beta2", "chi2_ndof", "fit_status", "quality_flags"))),
                              previous_status=old["status"] if old else "unassigned",
                              phase_b_link=old, matching_boundaries=matched, all_epoch_witnesses=samples,
                              completion_pointers=pointers_for_fit, timing_hypotheses=periods,
                              limit="Endpoint evidence applies to observed boundaries only. "
                                    "Mode-qualified operational selection and sweep-time routing remain unresolved."))
    associated = {r["id"] for r in links}
    for session in sessions:
        if session["id"] not in associated:
            links.append(dict(id=session["id"], mode=session["mode"], group=None,
                              status="unassigned",
                              **scientific_by_id.get(session["id"], dict.fromkeys(("f0_hz", "loaded_q", "q0", "beta1", "beta2", "chi2_ndof", "fit_status", "quality_flags"))),
                              previous_status="unassigned",
                              limit="No supported subrun measurement identity."))
    put(out / "association_decisions.json", links)
    put(out / "configuration_transitions.json", configurations)
    put(out / "subrun_membership.json", read(b / "current_inventory/run_to_subrun.json"))
    print("Association statuses", dict(Counter(r["status"] for r in links)), flush=True)
    print("Witnesses", len(witnesses), sum(r["all_prefixes_match"] for r in witnesses), "errors", len(errors), flush=True)


if __name__ == "__main__":
    main()

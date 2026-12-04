"""Audit the current archive, replay a pilot, and append adaptive fit evidence."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from pathlib import Path
import shutil

from adaptive import fit
from fitting import Fitter, MODES, digest, trace
from process import put, read
from sessions import NAME, identify


def inventory(raw, work, database, out, frozen=None):
    phase_b = work / "vna-phase-b-20261202"
    with (work / "calibration-phase-a-20261125/calibration_inventory.csv").open() as stream:
        known = {row["file"]: row["sha256"] for row in csv.DictReader(stream)}
    known.update({r["filename"]: r["sha256"] for r in read(
        phase_b / "current_inventory/discovered_calibration_files.json")})
    archived = read(database / "archived_twpa_fit_records.json")
    previous = read(database / "measurement_sessions.json")
    digests = {value for r in archived for value in r["sha256"].values()}
    digests.update(v["sha256"] for s in previous for v in s["files"].values())
    groups = read(phase_b / "results/group_evidence.json")
    pointers = {frozenset(r["files"]) for g in groups for r in g["endpoint_completion_pointers"]}
    entries, new, anomalies = [], [], []
    frozen_files = {r["filename"]: r for r in read(frozen)["files"]} if frozen else None
    paths = [raw / name for name in sorted(frozen_files)] if frozen else sorted(raw.iterdir())
    for path in paths:
        if not frozen and not path.is_file():
            continue
        metadata = path.stat()
        sha = digest(path.read_bytes())
        row = dict(filename=path.name, path=str(path), sha256=sha, bytes=metadata.st_size,
                   mtime_utc=datetime.fromtimestamp(metadata.st_mtime, timezone.utc).isoformat(),
                   previous_sha256=known.get(path.name),
                   provenance="Phase A/B inventory" if path.name in known else "archive refresh")
        if frozen:
            recorded = frozen_files[path.name]
            if recorded["sha256"] != sha or recorded["path"] != str(path):
                raise ValueError(f"Frozen archive differs at {path}")
            row = recorded
        entries.append(row)
        if path.name in known:
            if known[path.name] != sha:
                anomalies.append(dict(files=[row], reason="Previously inventoried basename changed"))
            continue
        match = NAME.fullmatch(path.name)
        if not match:
            anomalies.append(dict(files=[row], reason="New file outside the mode-labelled trace contract"))
            continue
        timestamp = match[3] + "T" + match[4].replace("-", ":")
        new.append(dict(row, filename_time=timestamp))
    missing = sorted(known.keys() - {row["filename"] for row in entries})
    put(out / "archive_inventory.json", dict(files=entries, missing=missing,
                                             duplicate_digests={key: count for key, count in
                                                                Counter(r["sha256"] for r in entries).items()
                                                                if count > 1}))
    sessions, _, rejected = identify(new, digests, pointers)
    put(out / "unresolved_measurements.json", anomalies + rejected)
    put(out / "measurement_sessions.json", previous + sessions)
    put(out / "incremental_sessions.json", sessions)
    shutil.copyfile(database / "archived_twpa_fit_records.json", out / "archived_twpa_fit_records.json")
    print("Archive files", len(entries), "missing", len(missing), "new triplets", len(sessions),
          "unresolved files", sum(len(r["files"]) for r in anomalies + rejected), flush=True)
    return previous, sessions


def run_trial(fitter, session, source):
    try:
        data = {port: trace(row) for port, row in session["files"].items()}
        result = fit(fitter, session["mode"], data)
    except ValueError as error:
        result = dict(status="insufficient", reason=str(error))
    return dict(id=session["id"], input_key=session["input_key"], mode=session["mode"],
                start_unzoned=session["start_unzoned"], source=source,
                trace_sha256={port: row["sha256"] for port, row in session["files"].items()},
                **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "reference", "raw", "database", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--inventory-snapshot", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    previous, new = inventory(args.raw, args.work, args.database, args.output, args.inventory_snapshot)
    fitter = Fitter(args.reference)
    put(args.output / "adaptive_provenance.json",
        dict(reference=fitter.provenance, python_files={name: digest(
            Path(__file__).with_name(name).read_bytes())
            for name in ("adaptive.py", "refresh.py", "sessions.py", "fitting.py")},
             algorithm="Common transmission half-power seed, two windows, two coupling starts, fixed beta1 gauge"))
    pilot = []
    for mode in MODES:
        candidates = [s for s in previous if s["mode"] == mode]
        difficult = max(candidates, key=lambda s: read(
            args.database / "fits" / (s["input_key"] + ".json"))["chi2_ndof"])
        for session in (candidates[0], difficult, candidates[-1]):
            pilot.append(run_trial(fitter, session, "Phase C pilot"))
    put(args.output / "adaptive_pilot.json", pilot)
    if {r["mode"] for r in pilot if r.get("selected", {}).get("valid")} != set(MODES):
        raise SystemExit("Adaptive pilot lacks a valid minimum in at least one mode")
    print("Pilot", Counter((r["mode"], r["status"]) for r in pilot), flush=True)
    results = [run_trial(fitter, s, "Phase C verification") for s in previous]
    results.extend(run_trial(fitter, s, "Archive increment") for s in new)
    put(args.output / "adaptive_results.json", results)
    print("Fits", Counter((r["source"], r["mode"], r["status"]) for r in results), flush=True)


if __name__ == "__main__":
    main()

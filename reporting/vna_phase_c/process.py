"""Validate the archived fit and append immutable new results to the fit store."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import tempfile

import numpy as np

from fitting import Fitter, PORTS, digest, replay
from sessions import identify


def read(path):
    return json.loads(path.read_text())


def put(path, data):
    payload = (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()
    if path.exists():
        if path.read_bytes() != payload:
            raise ValueError(f"Existing immutable record differs: {path}")
        return
    with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
        temp.write(payload)
        temp.flush()
        try:
            os.link(temp.name, path)
        except FileExistsError:
            if path.read_bytes() != payload:
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    phase_b = args.work / "vna-phase-b-20261202"
    output = args.output
    output.mkdir(exist_ok=True)
    fit_dir = output / "fits"
    fit_dir.mkdir(exist_ok=True)
    fitter = Fitter(args.reference)
    archive_path = args.work / "vna-fit-extension-20261125/fit_evidence.json"
    archived = read(phase_b / "november25-validated-subset/archived_fit_records.json")
    put(output / "archived_twpa_fit_records.json", archived)
    replay_path = output / "archived_fit_replay.json"
    provenance = dict(provenance=fitter.provenance, archive_sha256=digest(archive_path.read_bytes()))
    if replay_path.exists():
        verified = read(replay_path)
        if any(verified[key] != value for key, value in provenance.items()):
            raise ValueError("Archived replay provenance changed")
        checks = verified["checks"]
    else:
        checks = replay(fitter, read(archive_path)["fit_records"])
        put(replay_path, dict(checks=checks, **provenance))
    if not all(row["exact"] for row in checks):
        raise SystemExit("Archived fit replay differs. Inspect the validation record before fitting.")
    groups = read(phase_b / "results/group_evidence.json")
    files = read(phase_b / "current_inventory/discovered_calibration_files.json")
    explicit_sets = {frozenset(r["files"]) for g in groups for r in g["endpoint_completion_pointers"]}
    archived_digests = {value for r in archived for value in r["sha256"].values()}
    sessions, arrays, rejected = identify(files, archived_digests, explicit_sets)
    put(output / "measurement_sessions.json", sessions)
    put(output / "unresolved_measurements.json", rejected)
    print("Session audit", len(sessions), "unresolved", len(rejected),
          Counter(s["grouping"] for s in sessions), flush=True)
    completed = 0
    for session in sessions:
        key = session["input_key"]
        path = fit_dir / (key + ".json")
        residual_path = fit_dir / (key + ".npz")
        if path.exists():
            record = read(path)
            if (record["input_key"] != key or record["provenance"] != fitter.provenance
                    or digest(residual_path.read_bytes()) != record["residual_sha256"]):
                raise ValueError(f"Fit cache validation failed: {path}")
            continue
        result, residuals = fitter.fit(session, {port: arrays[session["files"][port]["filename"]] for port in PORTS})
        if not residual_path.exists():
            with tempfile.NamedTemporaryFile(dir=fit_dir) as stream:
                np.savez_compressed(stream, **residuals)
                stream.flush()
                try:
                    os.link(stream.name, residual_path)
                except FileExistsError:
                    pass
        if residual_path.exists():
            with np.load(residual_path) as stored:
                if any(not np.array_equal(stored[p], residuals[p]) for p in PORTS):
                    raise ValueError(f"Existing residuals disagree: {residual_path}")
        put(path, dict(**result, input_key=key, id=session["id"], mode=session["mode"],
                       trace_sha256={p: session["files"][p]["sha256"] for p in PORTS},
                       status="completed", provenance=fitter.provenance,
                       residual_columns=["frequency_hz", "measured", "model", "residual",
                                         "fractional_residual", "phase_rad"],
                       residual_sha256=digest(residual_path.read_bytes())))
        completed += 1
    print("New fits completed", completed, flush=True)


if __name__ == "__main__":
    main()

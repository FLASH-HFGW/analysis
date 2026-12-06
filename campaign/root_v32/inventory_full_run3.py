"""Read-only Run 3 discovery inventory. This artifact cannot admit jobs."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from inventory import capture


def names(directory, pattern, minimum):
    return {int(match[1]): entry.name for entry in directory.iterdir()
            if (match := re.fullmatch(pattern, entry.name)) and int(match[1]) >= minimum}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--official-config", type=Path, required=True)
    parser.add_argument("--inspection-mount", type=Path, required=True)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    minimum = int(json.loads(args.official_config.read_text())["run_min"])
    raw = names(args.inspection_mount / "data/LNF", r"run(\d{5})\.mid\.gz", minimum)
    roots = names(args.inspection_mount / "analysis/autoreco/Run3", r"run(\d{5})_iq_v3\.1\.root", minimum)
    logbook = defaultdict(list)
    for row in capture():
        value = str(row.get("run", "")).strip()
        if value.isdigit() and int(value) >= minimum:
            logbook[int(value)].append(row)
    if not logbook:
        raise ValueError("No authoritative Run 3 logbook rows returned")
    records = []
    for run in sorted(set(logbook) | raw.keys() | roots.keys()):
        rows = logbook[run]
        row = rows[0] if len(rows) == 1 else {}
        blockers = []
        if len(rows) != 1:
            blockers.append("missing_logbook_row" if not rows else "duplicate_logbook_rows")
        if run not in raw:
            blockers.append("raw_not_listed")
        if row:
            if row.get("filename") != f"run{run:05d}.mid.gz":
                blockers.append("logbook_filename_mismatch")
            if str(row.get("rucio_status")).strip() != "0":
                blockers.append("raw_not_released")
            try:
                if int(row["end_epoch"]) <= int(row["start_epoch"]) or int(row["events"]) <= 0:
                    blockers.append("incomplete_acquisition")
            except (KeyError, ValueError, TypeError):
                blockers.append("incomplete_acquisition")
        records.append(dict(
            run=run, raw_name=raw.get(run), v31_name=roots.get(run), logbook_rows=len(rows),
            logbook_filename=row.get("filename"), start_epoch=row.get("start_epoch"),
            end_epoch=row.get("end_epoch"), events=row.get("events"), rucio_status=row.get("rucio_status"),
            blockers=blockers, raw_adler32=None, canonical_v32_receipt_state="unqueried",
        ))
    summary = dict(runs=len(records), logbook_runs=sum(bool(r["logbook_rows"]) for r in records),
                   listed_raw=len(raw), listed_v31=len(roots),
                   discovery_candidates=sum(not r["blockers"] for r in records),
                   blockers=dict(Counter(reason for r in records for reason in r["blockers"])))
    inventory = dict(captured_utc=datetime.now(timezone.utc).isoformat(), official_run_min=minimum,
                     stage="read_only_discovery", summary=summary, runs=records)
    payload = (json.dumps(inventory, indent=2, sort_keys=True) + "\n").encode()
    with args.output.open("xb") as stream:
        stream.write(payload)
    digest = hashlib.sha256(payload).hexdigest()
    with args.output.with_suffix(".sha256").open("x") as stream:
        stream.write(f"{digest}  {args.output.name}\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

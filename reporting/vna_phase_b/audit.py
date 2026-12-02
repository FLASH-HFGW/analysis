"""Build the Phase B evidence inventory from the frozen live capture."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
from itertools import groupby
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo


MODES = ("TM010", "TM011", "TM012")
LABEL = re.compile(r"\bsubrun[ _-]*(\d+)\b", re.IGNORECASE)
STAMP = re.compile(r"(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2})")
BASE = Path(__file__).resolve().parents[1] / "vna_calibration_20261125"


def read_json(path):
    return json.loads(path.read_text())


def read_csv(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def write(output, name, data):
    with (output / (name + ".json")).open("x") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def logbook_inventory(snapshot, frozen):
    dated = {r["run"]: r for r in frozen["rows"] if r["run"] >= 1148}
    rows = sorted(snapshot["rows"], key=lambda row: (int(row["start_epoch"]), row["sheet_row"]))
    counts = Counter(n for row in rows for n in row["run_identifiers"])
    for row in rows:
        number = row["run_identifiers"][0]
        row["run_number"] = number
        row["labels"] = sorted({f"subrun{int(n):02d}" for n in LABEL.findall(row["description"])})
        row["membership"] = (
            "ambiguous" if len(row["run_identifiers"]) != 1 or counts[number] != 1
            or len(row["labels"]) > 1 else "explicit" if row["labels"] else "missing"
        )
        row["record_id"] = f'{snapshot["spreadsheet_id"]}/{snapshot["gid"]}/{row["sheet_row"]}'
        for field in ("start", "end"):
            row[field + "_utc"] = datetime.fromtimestamp(
                int(row[field + "_epoch"]), timezone.utc
            ).isoformat()
        baseline = dated.get(number)
        row["baseline"] = (
            "added_after_snapshot" if not baseline and row["start_utc"] > frozen["retrieved_utc"]
            else "absent_from_baseline" if not baseline
            else "same_epochs" if all(int(row[k]) == baseline[k] for k in ("start_epoch", "end_epoch"))
            else "changed_epochs"
        )

    blocks = defaultdict(list)
    for label, block in groupby(rows, lambda r: r["labels"][0] if r["membership"] == "explicit" else None):
        members = list(block)
        if label:
            blocks[label].append(members)
    groups = []
    for label, occurrences in sorted(blocks.items()):
        for members in occurrences:
            numbers = sorted(r["run_number"] for r in members)
            group_id = f"{label}@{numbers[0]}" if len(occurrences) > 1 else label
            for row in members:
                row["subrun_group"] = group_id
            groups.append(dict(
                group=group_id, label=label, possible_reuse=len(occurrences) > 1,
                descriptions=sorted({r["description"] for r in members}),
                first_run=numbers[0], last_run=numbers[-1], runs=numbers,
                run_count=len(numbers), gaps=sorted(set(range(numbers[0], numbers[-1] + 1)) - set(numbers)),
                first_start_utc=members[0]["start_utc"], last_end_utc=members[-1]["end_utc"],
                baseline_counts=dict(Counter(r["baseline"] for r in members)),
            ))
    return rows, groups, dated


def run_evidence(rows, work, fits):
    timeline = work / "cavity-characterization-timeline-20261125"
    validity = work / "vna-validity-intervals-20261125"
    archived = {(int(r["run"]), r["mode"]): r
                for r in read_csv(timeline / "run_mode_characterizations.csv")}
    transitions = {(int(r["run"]), r["mode"]): r
                   for r in read_csv(validity / "configuration_transitions.csv")}
    intervals = {r["id"]: r for r in read_csv(validity / "recorded_configuration_intervals.csv")}
    for row in rows:
        for mode in MODES:
            key = row["run_number"], mode
            existing = archived.get(key, {})
            transition = transitions.get(key, {})
            config = intervals.get(existing.get("recorded_configuration_interval_id"))
            candidates = json.loads(existing.get("candidate_evidence", "[]"))
            fit_id = existing.get("fit_id") or None
            status = existing.get("characterization_status", "UNASSIGNED").lower()
            if row["baseline"] == "changed_epochs" and status == "conditional":
                status = "ambiguous"
            assert fit_id is None or fit_id in fits
            yield dict(
                run=key[0], mode=mode, group=row.get("subrun_group"),
                membership=row["membership"], logbook_record_id=row["record_id"],
                status=status, fit_id=fit_id if status == "conditional" else None,
                archived_fit_id=fit_id, candidate_evidence=candidates,
                archived_evidence=existing or None,
                recorded_configuration=config,
                changes_within_run=json.loads(transition.get("within_run") or "[]"),
                changes_from_previous_eor=json.loads(transition.get("from_adjacent_eor") or "[]"),
            )


def discover(raw, baseline, cutoff):
    for path in sorted(raw.iterdir()):
        match = STAMP.search(path.name)
        if not path.is_file() or not match:
            continue
        if not re.match(r"S[1-4][1-4]|twpaPumpMap|spectrumAnalyzer", path.name, re.IGNORECASE):
            continue
        filename_time = datetime.fromisoformat(f"{match[1]}T{match[2]}:{match[3]}:{match[4]}")
        rome = filename_time.replace(tzinfo=ZoneInfo("Europe/Rome")).astimezone(timezone.utc)
        utc = filename_time.replace(tzinfo=timezone.utc)
        digest = checksum(path)
        old = baseline.get(path.name)
        if old == digest and utc <= cutoff:
            continue
        yield dict(
            filename=path.name, path=str(path), sha256=digest, previous_sha256=old,
            bytes=path.stat().st_size, filename_time=filename_time.isoformat(),
            mtime_utc=datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
            after_snapshot_under_rome_clock=rome > cutoff,
            after_snapshot_under_utc_clock=utc > cutoff,
            discovery="new_basename" if old is None else "changed_bytes" if old != digest else "archived",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("raw", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    frozen = read_json(BASE / "acquisition_snapshot.json")
    rows, groups, dated = logbook_inventory(read_json(args.snapshot), frozen)
    fits = {r["fit_id"]: r for r in read_json(BASE / "chronological_calibrations.json")
            if r["scope"] == "In scope"}
    for fit in fits.values():
        for name, digest in fit["trace_sha256"].items():
            assert checksum(args.raw / name) == digest, name
    evidence = list(run_evidence(rows, args.work, fits))
    by_group = defaultdict(list)
    by_fit = defaultdict(list)
    for row in evidence:
        if row["group"]:
            by_group[row["group"]].append(row)
        for fit_id in {row["fit_id"], *(item["id"] for item in row["candidate_evidence"])} & fits.keys():
            by_fit[fit_id].append(row)
    for group in groups:
        run_modes = by_group[group["group"]]
        group["mode_summary"] = {}
        for mode in MODES:
            records = [row for row in run_modes if row["mode"] == mode]
            group["mode_summary"][mode] = dict(
                status_counts=dict(Counter(r["status"] for r in records)),
                conditional_fit_ids=sorted({r["fit_id"] for r in records if r["fit_id"]}),
                ambiguous_candidate_fit_ids=sorted({
                    item["id"] for r in records if r["status"] == "ambiguous"
                    for item in r["candidate_evidence"] if item["id"] in fits
                }),
                runs_with_config=[r["run"] for r in records if r["recorded_configuration"]],
                within_run_changes={r["run"]: r["changes_within_run"] for r in records if r["changes_within_run"]},
                between_member_changes={
                    r["run"]: r["changes_from_previous_eor"] for r in records
                    if r["changes_from_previous_eor"] and r["run"] - 1 in group["runs"]
                },
            )
    associations = []
    for fit_id, fit in fits.items():
        matches = defaultdict(list)
        for row in by_fit[fit_id]:
            if row["group"]:
                matches[row["group"]].append(row)
        links = []
        for group, records in sorted(matches.items()):
            conditional = [r["run"] for r in records if r["fit_id"] == fit_id]
            ambiguous = [r["run"] for r in records if r["status"] == "ambiguous"]
            if conditional or ambiguous:
                links.append(dict(group=group, status="conditional" if conditional else "ambiguous",
                                  conditional_runs=conditional, ambiguous_runs=ambiguous))
        associations.append(dict(
            **fit, groups=links,
            ungrouped_evidence_runs=sorted({r["run"] for r in by_fit[fit_id] if not r["group"]}),
            status="conditional" if any(r["status"] == "conditional" for r in links)
            else "ambiguous" if links else "unassigned",
        ))
    baseline = {r["file"]: r["sha256"] for r in read_csv(
        args.work / "calibration-phase-a-20261125" / "calibration_inventory.csv"
    )}
    files = list(discover(args.raw, baseline, datetime.fromisoformat(frozen["retrieved_utc"])))
    assert len(evidence) == len(rows) * len(MODES)
    assert sum(g["run_count"] for g in groups) == sum(r["membership"] == "explicit" for r in rows)
    for name, data in (
        ("run_to_subrun", rows), ("subrun_summary", groups), ("run_mode_evidence", evidence),
        ("calibration_to_subrun", associations), ("discovered_calibration_files", files),
    ):
        write(args.output, name, data)
    summary = dict(
        runs=len({r["run_number"] for r in rows}), groups=len(groups),
        membership=dict(Counter(r["membership"] for r in rows)),
        baseline=dict(Counter(r["baseline"] for r in rows)),
        dropped_baseline_runs=sorted(dated.keys() - {r["run_number"] for r in rows}),
        fit_classifications=dict(Counter(r["status"] for r in associations)),
        group_fit_links=dict(Counter(link["status"] for r in associations for link in r["groups"])),
        run_mode_classifications=dict(Counter(r["status"] for r in evidence)),
        files=len(files), files_after_snapshot_under_both_clocks=sum(
            r["after_snapshot_under_rome_clock"] and r["after_snapshot_under_utc_clock"] for r in files
        ),
    )
    write(args.output, "summary", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

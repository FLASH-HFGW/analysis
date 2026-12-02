"""Summarize Phase B and preserve endpoint completion pointers as evidence."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re


MODE = re.compile(r"_mod(?:e|o)([123])_", re.IGNORECASE)
CAVITY_TRACE = re.compile(r"^S(12|21|22)cav_", re.IGNORECASE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("configuration", type=Path)
    args = parser.parse_args()
    groups = json.loads((args.configuration / "subrun_summary_with_configuration.json").read_text())
    fits = json.loads((args.inventory / "calibration_to_subrun.json").read_text())
    discovered = json.loads((args.inventory / "discovered_calibration_files.json").read_text())
    by_files = {frozenset(record["trace_files"].values()): record["fit_id"] for record in fits}
    digests = {name: digest for record in fits for name, digest in record["trace_sha256"].items()}
    digests.update({row["filename"]: row["sha256"] for row in discovered})
    pointers = defaultdict(list)
    with (args.configuration / "bor_eor.jsonl").open() as stream:
        for record in map(json.loads, stream):
            for side, boundary in record["boundaries"].items():
                output = boundary["settings"]["shared_fit"].get("Output", "")
                names = {Path(name).name for name in str(output).split()}
                names = {name for name in names if CAVITY_TRACE.match(name)}
                if not names or not boundary["logbook_epoch_matches"]:
                    continue
                modes = {("TM010", "TM011", "TM012")[int(m[1]) - 1] for name in names if (m := MODE.search(name))}
                pointers[record["group"]].append(dict(
                    run=record["run"], side=side, snapshot_sha256=boundary["sha256"],
                    modes=sorted(modes), files={name: digests.get(name) for name in sorted(names)},
                    archived_offline_fit_id=by_files.get(frozenset(names)),
                    classification="ambiguous",
                    limitation="Shared completion pointer. Digest identifies an available file; "
                               "snapshot array identity and operational selection are unresolved.",
                ))
    for group in groups:
        group["endpoint_completion_pointers"] = pointers[group["group"]]
    with (args.configuration / "group_evidence.json").open("x") as stream:
        json.dump(groups, stream, indent=2)
        stream.write("\n")
    for fit in fits:
        for group in groups:
            observations = [
                record for record in pointers[group["group"]]
                if record["archived_offline_fit_id"] == fit["fit_id"]
            ]
            if not observations:
                continue
            existing = next((link for link in fit["groups"] if link["group"] == group["group"]), None)
            if existing is None:
                existing = dict(group=group["group"], status="ambiguous",
                                conditional_runs=[], ambiguous_runs=[])
                fit["groups"].append(existing)
            existing["shared_pointer_observations"] = observations
        if fit["status"] == "unassigned" and fit["groups"]:
            fit["status"] = "ambiguous"
    with (args.configuration / "calibration_to_subrun.json").open("x") as stream:
        json.dump(fits, stream, indent=2)
        stream.write("\n")
    print("Combined fit classifications:", dict(Counter(fit["status"] for fit in fits)))
    print("Combined group-fit links:", dict(Counter(
        link["status"] for fit in fits for link in fit["groups"]
    )))
    counts = Counter(
        row["archived_offline_fit_id"] is not None
        for records in pointers.values() for row in records
    )
    print(f"Endpoint pointer observations: {sum(counts.values())}, "
          f"{counts[True]} naming an archived triplet")
    with (args.configuration / "group_summary.md").open("x") as stream:
        print("# TWPA subrun summary", file=stream)
        print("\nFit IDs under each mode come from conditional archived run-level evidence. "
              "Question marks indicate ambiguous archived candidates or shared completion pointers. Endpoint pointer "
              "observations and individual configuration settings are in group_evidence.json.\n",
              file=stream)
        print("| Subrun | First | Last | Runs | Gaps | TM010 | TM011 | TM012 | Matched ROOT endpoints | Endpoint setting changes |",
              "| --- | ---: | ---: | ---: | --- | --- | --- | --- | ---: | --- |", sep="\n", file=stream)
        for group in groups:
            fit_columns = []
            for mode, details in group["mode_summary"].items():
                pointer_ids = {row["archived_offline_fit_id"]
                               for row in group["endpoint_completion_pointers"]
                               if mode in row["modes"] and row["archived_offline_fit_id"]}
                conditional = details["conditional_fit_ids"]
                ambiguous = sorted((pointer_ids | set(details["ambiguous_candidate_fit_ids"])) - set(conditional))
                pending = sum(mode in row["modes"] and not row["archived_offline_fit_id"]
                              for row in group["endpoint_completion_pointers"])
                entries = conditional + [value + " ?" for value in ambiguous]
                if pending:
                    entries.append(f"{pending} pending pointer observations")
                fit_columns.append(", ".join(entries) or "—")
            configuration = group["current_root_configuration"]
            changes = configuration["endpoint_changes"]
            fields = [
                group["group"], group["first_run"], group["last_run"], group["run_count"],
                ", ".join(map(str, group["gaps"])) or "—", *fit_columns,
                configuration["matched_runs"],
                ", ".join(changes) if changes else "None observed" if changes == [] else "Unknown",
            ]
            print("| " + " | ".join(map(str, fields)) + " |", file=stream)


if __name__ == "__main__":
    main()

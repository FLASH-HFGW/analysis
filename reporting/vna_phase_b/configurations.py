"""Read existing ROOT v3.1 BOR/EOR records for the Phase B inventory."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "examples"))
from iq_products import open_product


def select(section, names):
    return {name: section[name] for name in names if name in section}


def signature(equipment):
    vna = equipment.get("VNA", {})
    lo = equipment.get("LocalOscill", {})
    net = equipment.get("NetBox", {})
    sections = {
        "lo_pump": lo.get("Variables", {}),
        "lo_daq": lo.get("daqCalibration", {}),
        "vna_twpa": vna.get("twpaCalib", {}),
        "adc_settings": net.get("Settings", {}),
        "adc_variables": net.get("Variables", {}),
    }
    return {
        "vna_setpoints_and_array_epochs": {
            k: v["last_written"] if k.endswith("/key") else v
            for k, v in vna.get("vnaCalib", {}).items()
            if k.startswith("freq_mode") and not k.endswith("/key")
            or k.endswith("/key") and "cav_data" in k
        },
        "vna_sweep": select(vna.get("Variables", {}),
                            ("Scatter", "Npoints", "Center_Hz", "Span_Hz", "IFBW_Hz", "Power_dBm", "Format")),
        "shared_fit": select(vna.get("Fit", {}), ("Output", "Output/key", "Request", "Result")),
        "lo_pump": {k: v for k, v in sections["lo_pump"].items()
                    if not k.endswith("/key") and k.startswith(("freq ", "onoff ", "power ", "Vpp ", "Ref Oscill "))},
        "pump_map": lo.get("twpaCalib", {}).get("File_path_name"),
        "switch": {k: v for k, v in equipment.get("CryoSwitch", {}).get("Variables", {}).items()
                   if not k.endswith("/key")},
        "adc": select(sections["adc_settings"], ("Channel_range_mV", "Sampling_rate_MS", "Channels_enabled")),
        "bias_gain": {f"{name}.{k}": v for name, section in sections.items() for k, v in section.items()
                      if not k.endswith("/key") and any(token in k.lower() for token in ("bias", "gain", "atten", "twpa"))},
    }


def read_boundaries(path, run):
    evidence = {"run": run, "path": str(path), "boundaries": {}}
    if not path.is_file():
        evidence["error"] = "ROOT v3.1 file absent"
        return evidence
    try:
        with open_product(path) as product:
            for side in ("BOR", "EOR"):
                blob = product.file[f"odb/{side}/0"][:].tobytes()
                snapshot = json.loads(blob.rstrip(b"\0"))
                info = snapshot["Runinfo"]
                if int(str(info["Run number"]), 0) != run:
                    raise ValueError(f"{side} run number disagrees with logbook")
                timestamp = info["Start time binary" if side == "BOR" else "Stop time binary"]
                evidence["boundaries"][side] = dict(
                    sha256=hashlib.sha256(blob).hexdigest(),
                    epoch=int(str(timestamp), 0),
                    settings=signature(snapshot["Equipment"]),
                )
    except (OSError, KeyError, ValueError, TypeError) as error:
        evidence["error"] = str(error)
    return evidence


def changes(before, after):
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("root_archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--group-boundaries", action="store_true")
    parser.add_argument("--reuse", type=Path)
    args = parser.parse_args()
    rows = json.loads((args.inventory / "run_to_subrun.json").read_text())
    groups = json.loads((args.inventory / "subrun_summary.json").read_text())
    group_configs = {g["group"]: dict(matched_runs=0, missing_runs=[], within_run=[], between_runs=[], endpoint_changes=None)
                     for g in groups}
    if args.group_boundaries:
        endpoints = {run for group in groups for run in (group["first_run"], group["last_run"])}
        rows = [row for row in rows if row["run_number"] in endpoints]
    reused = {}
    if args.reuse:
        with args.reuse.open() as stream:
            reused = {entry["run"]: entry for entry in map(json.loads, stream)}
    previous = None
    endpoint_states = {}
    counts = Counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool, (args.output / "bor_eor.jsonl").open("x") as stream:
        futures = []
        for row in rows:
            run = row["run_number"]
            path = args.root_archive / f"run{run:05d}_iq_v3.1.root"
            futures.append(None if run in reused else pool.submit(read_boundaries, path, run))
        for row, future in zip(rows, futures):
            result = reused[row["run_number"]] if future is None else future.result()
            result["group"] = row.get("subrun_group")
            for side, boundary in result["boundaries"].items():
                field = "start_epoch" if side == "BOR" else "end_epoch"
                boundary["logbook_epoch_matches"] = int(row[field]) == boundary["epoch"]
            matched = (len(result["boundaries"]) == 2 and
                       all(b["logbook_epoch_matches"] for b in result["boundaries"].values()))
            counts["matched_pair" if matched else "missing_or_inconsistent_pair"] += 1
            if result["group"]:
                config = group_configs[result["group"]]
                if matched:
                    config["matched_runs"] += 1
                    bor, eor = (result["boundaries"][k]["settings"] for k in ("BOR", "EOR"))
                    endpoint_states[result["run"]] = (bor, eor)
                    within = changes(bor, eor)
                    if within:
                        config["within_run"].append(dict(run=result["run"], changed=within))
                    if previous and previous["group"] == result["group"] and previous["run"] + 1 == result["run"]:
                        between = changes(previous["boundaries"]["EOR"]["settings"], bor)
                        if between:
                            config["between_runs"].append(dict(run=result["run"], changed=between))
                else:
                    config["missing_runs"].append(result["run"])
            previous = result if matched else None
            stream.write(json.dumps(result, separators=(",", ":")) + "\n")
    for group in groups:
        config = group_configs[group["group"]]
        first, last = (endpoint_states.get(group[key]) for key in ("first_run", "last_run"))
        if first and last:
            config["endpoint_changes"] = changes(first[0], last[1])
        config["sampling"] = "group_endpoints" if args.group_boundaries else "all_logbook_runs"
        config["unreviewed_runs"] = group["run_count"] - config["matched_runs"] - len(config["missing_runs"])
        group["current_root_configuration"] = config
    with (args.output / "subrun_summary_with_configuration.json").open("x") as stream:
        json.dump(groups, stream, indent=2)
    print(dict(counts))


if __name__ == "__main__":
    main()

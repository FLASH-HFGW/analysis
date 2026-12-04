"""Summarize only validated experimental campaign products."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys

import numpy as np
import uproot

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "examples"))
from iq_root import load_root

from schedule import atomic, read, validate_receipt


MODES = ("TM010", "TM011", "TM012")


def counts(tree, fields):
    columns = tree.arrays(fields, library="np")
    return Counter(zip(*(columns[field].tolist() for field in fields)))


def end_configuration(baseline, inventory):
    payload = baseline["odb/EOR/0"][:].tobytes()
    equipment = json.loads(payload.rstrip(b"\0"))["Equipment"]
    variables = equipment["LocalOscill"]["Variables"]
    switches = equipment.get("CryoSwitch", {}).get("Variables", {})
    transitions = {}
    for key, current in (("lo", variables), ("switches", switches)):
        changed = {field: [before, current.get(field)]
                   for field, before in inventory["settings"][key].items()
                   if current.get(field) != before}
        if changed:
            transitions[key] = changed
    return transitions


def measurement(path, inventory):
    with uproot.open(path) as file:
        baseline = load_root(file)
        burst = file["BurstV32"]
        fs = baseline["metadata"].attrs["fs_hz"]
        quality = baseline["quality"].attrs
        exposure = float(quality["received_samples"]) / fs
        if exposure <= 0:
            raise ValueError("Invalid acquisition exposure")
        thresholds = counts(burst["threshold"], ["mode", "rms_multiple"])
        matched = counts(burst["matched"], ["mode"])
        PSD = baseline["spectra"].attrs
        rows = []
        for i, mode in enumerate(MODES):
            stats = baseline[f"statistics/{mode}"].attrs
            spectrum = baseline[f"spectra/{mode}/mean_psd"][:]
            window_rms = baseline[f"statistics/{mode}"][:]["ac_rms_V"]
            peak = int(np.nanargmax(spectrum))
            denom = float(PSD["frequency_spacing_hz"])
            row = dict(run=inventory["run"], mode=mode, start_utc=inventory["logbook_bor"],
                       subrun=inventory["subrun"], config_sha256=inventory["configuration_sha256"],
                       acquired_seconds=float(exposure), valid_windows=int(quality["valid_windows"]),
                       digitizer_events=len(baseline["timing/digitizer_events"]),
                       mean_i_v=float(stats["mean_I_V"]), mean_q_hardware_v=float(stats["mean_Qhardware_V"]),
                       covariance_i_q_v2=float(stats["cov_I_Qhardware_V2"]), ac_rms_v=float(stats["ac_rms_V"]),
                       mean_complex_power_v2=float(stats["rms_V"])**2,
                       window_ac_rms_p05_v=float(np.quantile(window_rms, .05)),
                       window_ac_rms_p95_v=float(np.quantile(window_rms, .95)),
                       strongest_bin_hz=float(PSD["frequency_first_hz"] + peak*denom),
                       strongest_bin_psd_v2_hz=float(spectrum[peak]), median_psd_v2_hz=float(np.median(spectrum)),
                       matched_count=matched[i,], matched_per_acquired_second=matched[i,]/exposure)
            association = inventory.get("calibration", {}).get(mode)
            row["calibration_status"] = association["status"] if association else "unassigned"
            row["calibration_session"] = association["id"] if association else ""
            for level in (3, 5, 7):
                row[f"threshold_{level}_count"] = thresholds[i, level]
                row[f"threshold_{level}_per_acquired_second"] = thresholds[i, level]/exposure
            rows.append(row)
        coincidences = burst["coincidences"].arrays(["third"], library="np")["third"]
        by_multiplicity = Counter(2 if int(third) < 0 else 3 for third in coincidences)
        threshold_coincidences = burst["threshold_coincidences"].arrays(
            ["third", "rms_multiple", "window_us"], library="np")
        threshold_groups = Counter(
            (int(window), int(level), 2 if int(third) < 0 else 3)
            for third, level, window in zip(*(threshold_coincidences[k]
                                             for k in ("third", "rms_multiple", "window_us"))))
        # Keep the actual stored trial, method, and segment records.
        background = burst["accidentals"].arrays(library="np")
        threshold_background = burst["threshold_background"].arrays(library="np")
        return rows, dict(run=inventory["run"], coincidence_multiplicity=by_multiplicity,
                          BOR_EOR_configuration_changes=end_configuration(baseline, inventory),
                          threshold_coincidence_counts=[
                              dict(window_us=window, rms_multiple=level, multiplicity=multiplicity, count=count)
                              for (window, level, multiplicity), count in sorted(threshold_groups.items())],
                          accidentals={k: v.tolist() for k, v in background.items()},
                          threshold_background={k: v.tolist() for k, v in threshold_background.items()},
                          digitizer_duration_s=float(exposure))


def plots(rows, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fields = (("ac_rms_v", "AC RMS (V)"), ("median_psd_v2_hz", "Median mean PSD (V²/Hz)"),
              ("strongest_bin_hz", "Strongest spectral bin (Hz)"),
              ("matched_per_acquired_second", "Matched candidates / acquired second"))
    fig, axes = plt.subplots(len(fields), 1, sharex=True, figsize=(10, 9), layout="constrained")
    for ax, (key, label) in zip(axes, fields):
        for mode in MODES:
            points = [row for row in rows if row["mode"] == mode]
            ax.scatter([row["run"] for row in points], [row[key] for row in points], label=mode, s=12)
        ax.set_ylabel(label)
        ax.grid(alpha=.2)
    axes[0].legend(loc="best")
    axes[-1].set_xlabel("Acquisition run number")
    fig.savefig(output / "mode_observables.png", dpi=170)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--plots", action="store_true")
    args = parser.parse_args()
    args.output.mkdir()
    rows = {r["run"]: r for r in read(args.runtime / "inventory.json")["runs"]}
    calibration = args.runtime / "calibration_provenance.json"
    if calibration.is_file():
        provenance = read(calibration)
        rows[provenance["first_run"]]["calibration"] = {
            r["session"]["mode"]: dict(status=r["campaign_status"], id=r["session"]["id"])
            for r in provenance["sweep_candidates"] if r["stored_at_first_bor"]}
    pilot = set(read(args.runtime / "pilot_runs.json"))
    states = sorted((read(p) for p in args.runtime.glob("*/state.json")), key=lambda r: r["run"])
    previous = [read(p) for p in sorted(args.runtime.glob("*/*/final_state.json"))]
    modes, run_results = [], []
    for state in states:
        if state["phase"] != "validated":
            continue
        run = state["run"]
        directory = args.runtime / str(run) / state["attempt"]
        receipt = validate_receipt(directory, state, run in pilot)
        summary, extra = measurement(directory / "results/result.root", rows[run])
        modes.extend(summary)
        publication_path = directory / "publication.json"
        run_results.append(dict(**extra, cluster=state["cluster"], receipt=receipt,
                                submitted_unix=state["started"], verified_unix=state["finished"],
                                publication=read(publication_path) if publication_path.is_file() else None))
    if modes:
        with (args.output / "mode_observables.csv").open("x", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(modes[0]))
            writer.writeheader()
            writer.writerows(modes)
        if args.plots:
            plots(modes, args.output)
    eligible = sum(r["eligible"] for r in rows.values())
    wall_hours = ((max(r["verified_unix"] for r in run_results) -
                   min(r["submitted_unix"] for r in run_results)) / 3600 if run_results else None)
    metrics = [r["receipt"]["metrics"]["reconstruction"] for r in run_results]
    capacity = dict(wall_hours=wall_hours, runs_per_hour=len(run_results)/wall_hours if wall_hours else None,
                    acquired_seconds_per_hour=sum(r["digitizer_duration_s"] for r in run_results)/wall_hours
                    if wall_hours else None,
                    stage_seconds=[r["receipt"]["stage_seconds"] for r in run_results],
                    reconstruct_cpu_seconds=sum(r["cpu_s"] for r in metrics),
                    reconstruct_rss_peak_kib=max((r["rss_kib"] for r in metrics), default=None),
                    reconstruction_scratch_peak_bytes=max((r["temporary_bytes_peak"] for r in metrics),
                                                          default=None))
    atomic(args.output / "campaign_summary.json",
           dict(eligible=eligible, validated=len(run_results), remaining=eligible-len(run_results),
                status=Counter(s["phase"] for s in states),
                attempts_by_run=[dict(run=s["run"], cluster=s.get("cluster"), phase=s["phase"],
                                      attempt=s["attempt"]) for s in states+previous],
                publication_count=sum(r["publication"] is not None for r in run_results),
                capacity=capacity, completed_runs=run_results))


if __name__ == "__main__":
    main()

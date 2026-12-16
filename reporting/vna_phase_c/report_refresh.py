"""Generate chronological tables, evidence summaries and scientific figures."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

from fitting import MODES, PORTS, digest, scientific_summary
from process import put, read


def csv_file(path, rows):
    with path.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def figures(rows, out):
    for key, label, factor in (("f0_hz", "Resonance frequency (GHz)", 1e-9),
                               ("loaded_q", "Loaded quality factor", 1),
                               ("chi2_ndof", "Relative weighted residual / ndof", 1)):
        fig, axes = plt.subplots(3, 1, sharex=True, figsize=(11, 7), layout="constrained")
        for ax, mode in zip(axes, MODES):
            for source, status, marker in (("November archive", "archived", "s"),
                                           ("Phase C verification", "validated", "o"),
                                           ("Phase C verification", "questionable", "x"),
                                           ("Archive increment", "validated", "^"),
                                           ("Archive increment", "questionable", "+")):
                selected = [r for r in rows if r["mode"] == mode and r["source"] == source
                            and r["status"] == status and r[key] is not None]
                if selected:
                    ax.scatter([datetime.fromisoformat(r["filename_time"]) for r in selected],
                               [r[key] * factor for r in selected], s=23, marker=marker,
                               label=f"{source}, {status}" if status != "archived" else source)
            ax.set_title(mode, loc="left")
            ax.grid(alpha=.22)
            if key == "chi2_ndof":
                ax.axhline(3., color="0.5", linestyle="--", linewidth=1)
        axes[0].legend(loc="best", fontsize=8)
        axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
        axes[-1].set_xlabel("Sweep start as recorded in filenames (local clock where witnessed)")
        fig.supylabel(label)
        fig.savefig(out / f"{key}.png", dpi=170)
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database", "refresh", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--decisions", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    new = read(args.refresh / "adaptive_results.json")
    decisions = (args.decisions or args.refresh) / "association_decisions.json"
    links = read(decisions)
    by_id = defaultdict(list)
    for link in links:
        by_id[link["id"]].append(link)

    def association(identifier):
        return json.dumps({r["group"] or "unassigned": r["status"] for r in by_id[identifier]})

    old = read(args.database / "archived_twpa_fit_records.json")
    rows = []
    for r in old:
        # Use the same timestamp convention as the adaptive rows.
        dates = [name.removesuffix(".txt").rsplit("_", 2)[-2:] for name in r["files"].values()]
        stamp = min(date + "T" + clock.replace("-", ":") for date, clock in dates)
        summary = scientific_summary(r)
        rows.append(dict(id=r["id"], mode=r["mode"], filename_time=stamp, source="November archive",
                         status="archived", **summary, formal_f0_error_hz=None,
                         formal_loaded_q_error=None, rms_S12=None, rms_S21=None, rms_S22=None,
                         flags="", associations=association(r["id"])))
    for r in new:
        selected = r.get("selected", {})
        values = selected.get("values", {})
        summary = scientific_summary(r)
        rows.append(dict(id=r["id"], mode=r["mode"], filename_time=r["start_unzoned"],
                         source=r["source"], status=r["status"], **summary,
                         formal_f0_error_hz=selected.get("f0_error_hz"),
                         formal_loaded_q_error=selected.get("q_error"),
                         **{f"rms_{p}": selected.get("residual_rms", {}).get(p) for p in PORTS},
                         flags="; ".join(r.get("quality_flags", [])) or r.get("reason", ""),
                         associations=association(r["id"])))
    rows.sort(key=lambda r: (r["filename_time"], r["id"]))
    csv_file(args.output / "chronological_calibrations.csv", rows)
    anomalies = [r for r in rows if r["status"] not in ("archived", "validated")]
    if anomalies:
        csv_file(args.output / "fit_anomalies.csv", anomalies)
    csv_file(args.output / "fit_configuration.csv", [
        dict(id=r["id"], mode=r["mode"], source=r["source"], status=r["status"],
             **scientific_summary(r), trace_sha256=json.dumps(r["trace_sha256"]),
             seed_hz=r.get("configuration", {}).get("seed_hz"),
             linewidth_hz=r.get("configuration", {}).get("linewidth_hz"),
             selected_window_hz=json.dumps(r.get("selected", {}).get("window_hz")),
             trials=json.dumps(r.get("trials", []))) for r in new])
    scientific_by_id = {r["id"]: scientific_summary(r) for r in old}
    scientific_by_id.update({r["id"]: scientific_summary(r) for r in new})
    csv_file(args.output / "calibration_to_subrun.csv", [
        dict(id=r["id"], mode=r["mode"], group=r["group"], status=r["status"],
             **scientific_by_id.get(r["id"], dict.fromkeys(("f0_hz", "loaded_q", "q0", "beta1", "beta2", "chi2_ndof", "fit_status", "quality_flags"))),
             previous_status=r["previous_status"], interpretation_limit=r["limit"],
             phase_b_link=json.dumps(r.get("phase_b_link")),
             endpoint_witnesses=json.dumps(r.get("all_epoch_witnesses", [])),
             completion_pointers=json.dumps(r.get("completion_pointers", [])),
             timing_hypotheses=json.dumps(r.get("timing_hypotheses", {}))) for r in links])
    figures(rows, args.output)
    summary = {}
    for source in ("Phase C verification", "Archive increment"):
        group = [r for r in new if r["source"] == source]
        identifiers = {r["id"] for r in group}
        modes = {}
        for mode in MODES:
            subset = [r for r in group if r["mode"] == mode]
            good = [r["selected"]["values"] for r in subset if r["status"] == "validated"]
            modes[mode] = dict(status=Counter(r["status"] for r in subset),
                               flags=Counter(flag for r in subset for flag in r.get("quality_flags", [])),
                               validated_f0_hz=[min(v["f0"] for v in good), max(v["f0"] for v in good)] if good else None,
                               validated_q=[min(v["Q_loaded"] for v in good), max(v["Q_loaded"] for v in good)] if good else None)
        summary[source] = dict(modes=modes, links=Counter(
            r["status"] for r in links if r["id"] in identifiers))
    comparisons = []
    for r in new:
        if r["source"] != "Phase C verification" or "selected" not in r:
            continue
        baseline = read(args.database / "fits" / (r["input_key"] + ".json"))
        p = r["selected"]["values"]
        comparisons.append(dict(id=r["id"], mode=r["mode"], status=r["status"],
                                **scientific_summary(r),
                                f0_change_hz=p["f0"] - baseline["parameters"]["f0"],
                                loaded_q_fractional_change=p["Q_loaded"] / baseline["parameters"]["Q_loaded"] - 1,
                                residual_window_change_hz=r["window_f0_delta_hz"],
                                window_loaded_q_fractional_change=r["window_q_fractional_delta"]))
    csv_file(args.output / "legacy_fit_comparison.csv", comparisons)
    summary["files_sha256"] = {name: digest((args.refresh / name).read_bytes()) for name in
                               ("archive_inventory.json", "measurement_sessions.json",
                                "adaptive_results.json", "adaptive_provenance.json")}
    summary["files_sha256"]["association_decisions.json"] = digest(decisions.read_bytes())
    put(args.output / "summary.json", summary)


if __name__ == "__main__":
    main()

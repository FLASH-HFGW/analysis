"""Generate scientific validation tables and plots without a presentation."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

from fitting import MODES, PORTS, digest
from process import put, read


COLORS = dict(zip(MODES, ("#2166ac", "#af5c00", "#008477")))


def write_csv(path, rows):
    with path.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def figures(records, output):
    for field, label, name in (
        ("f0_hz", "Fitted resonance frequency (GHz)", "resonance_frequency"),
        ("Q_loaded", "Loaded Q", "loaded_q"),
    ):
        fig, axes = plt.subplots(3, 1, figsize=(10, 7), sharex=True, constrained_layout=True)
        for mode, ax in zip(MODES, axes):
            rows = [r for r in records if r["mode"] == mode]
            for source, marker in (("November archive", "o"), ("Phase C", "^")):
                subset = [r for r in rows if r["source"] == source]
                if not subset:
                    continue
                divisor = 1e9 if field == "f0_hz" else 1
                ax.scatter([datetime.fromisoformat(r["display_time_utc"]) for r in subset],
                           [r[field] / divisor for r in subset], color=COLORS[mode],
                           marker=marker, s=22, alpha=.72, label=source)
            ax.set_title(mode, loc="left")
            ax.grid(alpha=.22)
            ax.legend(loc="best")
        fig.supylabel(label)
        axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%d %b", tz=timezone.utc))
        axes[-1].set_xlabel("Sweep start (UTC, Europe/Rome filename interpretation where unverified)")
        fig.savefig(output / (name + ".png"), dpi=160)
        plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(10, 4), constrained_layout=True)
    for mode in MODES:
        subset = [r for r in records if r["source"] == "Phase C" and r["mode"] == mode]
        axes[0].hist([r["chi2_ndof"] for r in subset], bins=18, histtype="step",
                     label=mode, color=COLORS[mode], linewidth=1.6)
        for p, marker in zip(PORTS, ("o", "s", "^")):
            axes[1].scatter([r["chi2_ndof"] for r in subset], [r["rms_" + p] for r in subset],
                            marker=marker, color=COLORS[mode], s=15, alpha=.55, label=f"{mode} {p}")
    axes[0].axvline(3, color="#555555", linestyle="--", linewidth=1)
    axes[0].set(xlabel="Weighted χ² / ndof", ylabel="New triplets", xscale="log")
    axes[1].set(xlabel="Weighted χ² / ndof", ylabel="RMS fractional residual", xscale="log", yscale="log")
    axes[0].legend()
    axes[1].legend(fontsize=7, ncol=2)
    fig.savefig(output / "fit_quality_and_residuals.png", dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase_b", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--decisions", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    b, db = args.phase_b, args.database
    groups = read(b / "results/group_evidence.json")
    sessions = read(db / "measurement_sessions.json")
    old = read(db / "archived_twpa_fit_records.json")
    decisions = args.decisions or db
    links = read(decisions / "association_decisions.json")
    by_id, by_group = defaultdict(list), defaultdict(list)
    for link in links:
        by_id[link["id"]].append(link)
        if link["group"]:
            by_group[link["group"]].append(link)

    def row(identifier, mode, when, source, p, quality, clock, residual=None):
        return dict(id=identifier, mode=mode, display_time_utc=when, clock=clock,
                    source=source, f0_hz=p["f0_hz"], Q_loaded=p["Q_loaded"], Q0=p["Q0"],
                    beta1=p["beta1"], beta2=p["beta2"], chi2_ndof=quality["chi2_ndof"],
                    valid=quality["valid"], accurate_covariance=quality["accurate_covariance"],
                    quality_flags=json.dumps(quality["quality_flags"]),
                    **{"rms_" + port: (residual or {}).get(port) for port in PORTS},
                    groups=json.dumps({link["group"]: link["status"] for link in by_id[identifier]
                                       if link["group"]}, sort_keys=True))

    archived_chronology = {r["fit_id"]: r for r in read(
        b / "november25-validated-subset/chronological_calibrations.json")}
    records = [
        row(r["id"], r["mode"], r["display_time_utc"], "November archive", r["parameters"],
            dict(chi2_ndof=archived_chronology[r["id"]]["chi2_ndof"],
                 valid=r["valid"], accurate_covariance=r["accurate_covariance"],
                 quality_flags=r["fit_quality_flags"]), r["measurement_clock"])
        for r in old
    ]
    rome = ZoneInfo("Europe/Rome")
    timed_candidates = defaultdict(list)
    fits = []
    for session in sessions:
        fit_path = db / "fits" / (session["input_key"] + ".json")
        fit = read(fit_path)
        fits.append(fit)
        times = {label: [datetime.fromisoformat(session[key]).replace(tzinfo=zone).astimezone(timezone.utc)
                         for key in ("start_unzoned", "end_unzoned")]
                 for label, zone in (("Europe/Rome", rome), ("UTC", timezone.utc))}
        verified = {w["clock"] for link in by_id[session["id"]]
                    for w in link.get("all_epoch_witnesses", []) if w["all_prefixes_match"]}
        if len(verified) > 1:
            raise ValueError(f"Conflicting content-and-epoch witnesses for {session['id']}")
        clock = next(iter(verified), "Europe/Rome")
        records.append(row(
            session["id"], session["mode"], times[clock][0].isoformat(), "Phase C",
            dict(fit["parameters"], f0_hz=fit["parameters"]["f0"]), fit,
            f"{clock} {'content-witnessed' if verified else 'inferred'}", fit["residual_rms"],
        ))
        previous_end = None
        for group in groups:
            start = datetime.fromisoformat(group["first_start_utc"])
            end = datetime.fromisoformat(group["last_end_utc"])
            for label, (a, z) in times.items():
                period = (
                    "inside_group" if start <= a <= z <= end
                    else "preceding_gap" if z < start and (previous_end is None or previous_end < a)
                    else "overlaps_boundary" if a <= start <= z or a <= end <= z else None
                )
                if period:
                    timed_candidates[group["group"]].append(dict(
                        id=session["id"], mode=session["mode"], period=period, clock=label,
                        associated=any(link["group"] == group["group"] for link in by_id[session["id"]]),
                    ))
            previous_end = end

    records.sort(key=lambda r: (r["display_time_utc"], r["mode"], r["id"]))
    write_csv(args.output / "sessions_by_date.csv", records)
    succession = []
    for mode in MODES:
        rows = [r for r in records if r["mode"] == mode]
        for previous, current in zip(rows, rows[1:]):
            succession.append(dict(
                mode=mode, earlier=previous["id"], later=current["id"],
                earlier_clock=previous["clock"], later_clock=current["clock"],
                delta_f0_hz=current["f0_hz"] - previous["f0_hz"],
                delta_loaded_Q_pct=100 * (current["Q_loaded"] / previous["Q_loaded"] - 1),
                delta_beta1=current["beta1"] - previous["beta1"],
                delta_beta2=current["beta2"] - previous["beta2"],
                interpretation="Descriptive comparison of fitted sweeps",
            ))
    write_csv(args.output / "successive_sessions.csv", succession)
    coverage = []
    for group in groups:
        gid = group["group"]
        for mode in MODES:
            evidence = [r for r in by_group[gid] if r["mode"] == mode]
            coverage.append(dict(
                group=gid, first_run=group["first_run"], last_run=group["last_run"],
                first_acquisition_utc=group["first_start_utc"], last_acquisition_utc=group["last_end_utc"],
                runs=group["run_count"], mode=mode,
                verified=json.dumps([r["id"] for r in evidence if r["status"] == "verified"]),
                conditional=json.dumps([r["id"] for r in evidence if r["status"] == "conditional"]),
                ambiguous=json.dumps([r["id"] for r in evidence if r["status"] == "ambiguous"]),
                coverage=("verified" if any(r["status"] == "verified" for r in evidence)
                          else "conditional" if any(r["status"] == "conditional" for r in evidence)
                          else "ambiguous" if evidence else "unassigned"),
            ))
    write_csv(args.output / "subrun_mode_coverage.csv", coverage)
    put(args.output / "chronological_candidates.json", timed_candidates)
    before = read(b / "results/calibration_to_subrun.json")
    summary = dict(
        archived_fits=len(old), new_fits=len(fits), unresolved_measurement_groups=len(read(db / "unresolved_measurements.json")),
        after_snapshot=sum(all(f["after_snapshot_under_rome_clock"] and f["after_snapshot_under_utc_clock"]
                               for f in r["files"].values()) for r in sessions),
        new_quality_flags=dict(Counter(flag for r in fits for flag in r["quality_flags"])),
        new_fit_counts_by_mode={m: dict(count=len([r for r in fits if r["mode"] == m]),
                                       valid=sum(r["valid"] for r in fits if r["mode"] == m),
                                       accurate_covariance=sum(r["accurate_covariance"] for r in fits if r["mode"] == m),
                                       chi2_ndof_range=[fn(r["chi2_ndof"] for r in fits if r["mode"] == m)
                                                        for fn in (min, max)])
                                for m in MODES},
        subrun_mode_coverage=dict(Counter(r["coverage"] for r in coverage)),
        prior_group_links=dict(Counter(link["status"] for fit in before for link in fit["groups"])),
        group_links=dict(Counter(r["status"] for r in links if r["group"])),
        changes=dict(Counter(f"{r['previous_status']} → {r['status']}" for r in links
                             if r["previous_status"] != r["status"])),
        conditional_groups=len({r["group"] for r in links if r["status"] == "conditional"}),
        file_provenance={
            str(path): digest(path.read_bytes()) for path in
            (b / "phase_b_sha256.json", db / "measurement_sessions.json", db / "archived_fit_replay.json",
             decisions / "association_decisions.json", decisions / "odb_witnesses.json",
             decisions / "configuration_transitions.json")
        },
    )
    put(args.output / "summary.json", summary)
    figures(records, args.output)
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()

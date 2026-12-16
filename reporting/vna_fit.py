"""Standalone single-session adaptive VNA fit command."""

import argparse
import json
import os
from pathlib import Path
import sys


def require_cvmfs_environment():
    repository = os.environ.get("VNA_CVMFS_REPOSITORY", "")
    site = os.environ.get("VNA_SITE_PACKAGES", "")
    python = os.environ.get("VNA_PYTHON", "")
    if (sys.version_info[:2] != (3, 9) or not repository.startswith("/cvmfs/")
            or not site.startswith(repository + "/") or site not in sys.path
            or (python and Path(sys.executable).resolve() != Path(python).resolve())):
        raise SystemExit(
            "Use the verified Python 3.9 CVMFS environment first: "
            ". reporting/vna_environment.sh development"
        )
    foreign = [entry for entry in sys.path if "/cvmfs/" in entry
               and not entry.startswith(repository + "/")]
    if foreign:
        raise SystemExit(f"Mixed CVMFS dependency paths are not allowed: {foreign}")


require_cvmfs_environment()

import numpy as np

HERE = Path(__file__).resolve().parent
PHASE_C = HERE / "vna_phase_c"
if str(PHASE_C) not in sys.path:
    sys.path.insert(0, str(PHASE_C))

import adaptive
from fitting import Fitter, MODES, PORTS, digest


DEFAULT_REFERENCE = Path(os.environ.get(
    "VNA_REFERENCE",
    "/home/mazzitel/HFGW/worktrees/run2-run3-pilot/comparison/root-pilot",
))


def load_trace(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"Trace does not exist: {path}")
    try:
        values = np.loadtxt(path)
    except Exception as exc:
        raise ValueError(f"Cannot read trace {path}: {exc}") from exc
    if (values.ndim != 2 or values.shape != (2001, 3)
            or not np.isfinite(values).all()
            or not np.all(np.diff(values[:, 0]) > 0)
            or not np.all(np.hypot(values[:, 1], values[:, 2]) > 0)):
        raise ValueError(
            f"Trace {path} must contain 2001 finite rows: frequency_hz, Re, Im"
        )
    return values


def validate_inputs(args):
    paths = {"S12": args.s12, "S21": args.s21, "S22": args.s22}
    data = {port: load_trace(path) for port, path in paths.items()}
    grid = data["S22"][:, 0]
    if any(not np.array_equal(data[port][:, 0], grid) for port in PORTS):
        raise ValueError("The three traces do not have an identical frequency grid")
    return paths, data


def model_arrays(data, selected):
    from FitFunctions import modS12, modS21, modS22

    models = {"S12": modS12, "S21": modS21, "S22": modS22}
    # Use the fitter's declared order, which is the model's actual parameter order.
    names = ("Abs12", "f0", "Q0", "beta1", "beta2", "Abs21", "Abs22", "q22")
    parameters = [selected["values"][name] for name in names]
    curves = {}
    residuals = {}
    for port in PORTS:
        measured = np.hypot(data[port][:, 1], data[port][:, 2])
        fitted = np.asarray(models[port](data[port][:, 0], parameters), dtype=float)
        curves[port] = fitted
        residuals[port] = measured - fitted
    return curves, residuals


def make_plot(path, data, curves, residuals, mode):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(3, 2, figsize=(12, 9), sharex="col",
                             constrained_layout=True)
    for row, port in enumerate(PORTS):
        frequency = data[port][:, 0] / 1e9
        measured = np.hypot(data[port][:, 1], data[port][:, 2])
        axes[row, 0].plot(frequency, measured, label="measured", linewidth=1)
        axes[row, 0].plot(frequency, curves[port], label="fit", linewidth=1.2)
        axes[row, 0].set_ylabel(f"{port} magnitude")
        axes[row, 0].grid(alpha=.25)
        axes[row, 0].legend()
        axes[row, 1].plot(frequency, residuals[port], linewidth=1)
        axes[row, 1].axhline(0, color="black", linewidth=.7)
        axes[row, 1].set_ylabel(f"{port} residual")
        axes[row, 1].grid(alpha=.25)
    axes[-1, 0].set_xlabel("Frequency (GHz)")
    axes[-1, 1].set_xlabel("Frequency (GHz)")
    fig.suptitle(f"{mode} adaptive VNA fit")
    fig.savefig(path, dpi=160)
    plt.close(fig)


def summary(result, paths, data, reference):
    selected = result["selected"]
    values = selected["values"]
    f0 = float(values["f0"])
    loaded_q = float(values["Q_loaded"])
    linewidth = f0 / loaded_q
    amplitude_decay = loaded_q / (np.pi * f0)
    energy_decay = loaded_q / (2 * np.pi * f0)
    available_errors = {
        "f0_hz": selected.get("f0_error_hz"),
        "loaded_q": selected.get("q_error"),
        "Q0": None, "beta1": None, "beta2": None, "q22": None,
    }
    return {
        "mode": reference["mode"],
        "inputs": {port: {"filename": str(paths[port]), "sha256": digest(Path(paths[port]).read_bytes())}
                   for port in PORTS},
        "frequency_points": int(data["S22"].shape[0]),
        "frequency_grid_hz": [float(data["S22"][0, 0]), float(data["S22"][-1, 0])],
        "reference": str(reference["path"]),
        "fit": result,
        "reported": {
            "converged": bool(selected["valid"]),
            "f0_hz": f0, "f0_ghz": f0 / 1e9,
            "q0": float(values["Q0"]), "loaded_q": loaded_q,
            "beta1": float(values["beta1"]), "beta2": float(values["beta2"]),
            "q22": float(values["q22"]),
            "linewidth_hz": linewidth,
            "amplitude_decay_time_s": amplitude_decay,
            "energy_decay_time_s": energy_decay,
            "chi2_ndof": float(selected["chi2_ndof"]),
            "ndof": int(selected["ndof"]),
            "fit_status": result["status"],
            "quality_flags": list(result["quality_flags"]),
            "formal_parameter_uncertainties": available_errors,
        },
    }


def print_summary(record):
    r = record["reported"]
    print("VNA adaptive fit")
    print(f"  Inputs: S12={record['inputs']['S12']['filename']}")
    print(f"          S21={record['inputs']['S21']['filename']}")
    print(f"          S22={record['inputs']['S22']['filename']}")
    print(f"  Cavity mode: {record['mode']}")
    print(f"  Frequency points: {record['frequency_points']}")
    print(f"  Fit convergence: {'yes' if r['converged'] else 'no'}")
    print(f"  Resonance f0: {r['f0_hz']:.6f} Hz ({r['f0_ghz']:.9f} GHz)")
    print(f"  Q0: {r['q0']:.9g}")
    print(f"  QL: {r['loaded_q']:.9g}")
    print(f"  beta1: {r['beta1']:.9g}")
    print(f"  beta2: {r['beta2']:.9g}")
    print(f"  q22: {r['q22']:.9g}")
    print(f"  Resonance linewidth (f0/QL): {r['linewidth_hz']:.6f} Hz")
    print(f"  Amplitude decay time: {r['amplitude_decay_time_s']:.9g} s")
    print(f"  Energy decay time: {r['energy_decay_time_s']:.9g} s")
    print(f"  chi2/ndof: {r['chi2_ndof']:.9g} / {r['ndof']}")
    print(f"  Fit status: {r['fit_status']}")
    print(f"  Quality flags: {', '.join(r['quality_flags']) or 'none'}")
    errors = r["formal_parameter_uncertainties"]
    print("  Formal uncertainties: "
          f"f0={errors['f0_hz']!r} Hz, QL={errors['loaded_q']!r}; "
          "Q0/beta1/beta2/q22 not exposed by adaptive.py")


def fit_paths(mode, paths, reference=DEFAULT_REFERENCE):
    """Fit one validated triplet and return the structured result, never stdout."""
    if mode not in MODES:
        raise ValueError(f"Unsupported cavity mode: {mode}")
    data = {port: load_trace(paths[port]) for port in PORTS}
    grid = data["S22"][:, 0]
    if any(not np.array_equal(data[port][:, 0], grid) for port in PORTS):
        raise ValueError("The three traces do not have an identical frequency grid")
    fitter = Fitter(Path(reference))
    result = adaptive.fit(fitter, mode, data)
    curves, residuals = model_arrays(data, result["selected"])
    record = summary(result, paths, data, {"mode": mode, "path": Path(reference)})
    record["provenance"] = dict(fitter.provenance,
                                cli_sha256=digest(Path(__file__).read_bytes()))
    return record, curves, residuals


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=MODES)
    parser.add_argument("--s12", required=True, type=Path)
    parser.add_argument("--s21", required=True, type=Path)
    parser.add_argument("--s22", required=True, type=Path)
    parser.add_argument("--plot", type=Path)
    parser.add_argument("--json", dest="json_path", type=Path)
    parser.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE)
    args = parser.parse_args(argv)
    paths = {"S12": args.s12, "S21": args.s21, "S22": args.s22}
    record, curves, residuals = fit_paths(args.mode, paths, args.reference)
    if args.plot:
        args.plot.parent.mkdir(parents=True, exist_ok=True)
        make_plot(args.plot, {port: load_trace(paths[port]) for port in PORTS},
                  curves, residuals, args.mode)
    if args.json_path:
        args.json_path.parent.mkdir(parents=True, exist_ok=True)
        args.json_path.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")
    print_summary(record)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

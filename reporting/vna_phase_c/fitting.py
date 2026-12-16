"""Replay the November magnitude fit using the hash-verified reference implementation."""
import hashlib
import json
from pathlib import Path
import platform
import sys

import iminuit
import numpy as np


PORTS = ("S12", "S21", "S22")
MODES = ("TM010", "TM011", "TM012")

SCIENTIFIC_OUTPUT_FIELDS = (
    "f0_hz", "loaded_q", "q0", "beta1", "beta2", "chi2_ndof",
    "fit_status", "quality_flags",
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def scientific_summary(record):
    """Flatten archived/computed fit fields without recomputation."""
    parameters = record.get("parameters")
    if parameters is None:
        selected = record.get("selected", {})
        parameters = selected.get("values", {})
        selected_chi2 = selected.get("chi2_ndof")
    else:
        selected_chi2 = None
    flags = list(record.get("quality_flags", record.get("fit_quality_flags", [])) or [])
    status = record.get("status") or record.get("fit_status")
    if status is None:
        status = ("validated" if record.get("valid") and not flags else
                  "questionable" if record.get("valid") else "failed")
    return dict(
        f0_hz=parameters.get("f0_hz", parameters.get("f0")),
        loaded_q=parameters.get("loaded_q", parameters.get("Q_loaded")),
        q0=parameters.get("q0", parameters.get("Q0")),
        beta1=parameters.get("beta1"), beta2=parameters.get("beta2"),
        chi2_ndof=parameters.get("chi2_ndof", selected_chi2),
        fit_status=status, quality_flags=flags,
    )


def trace(record):
    path = Path(record["path"])
    raw = path.read_bytes()
    if digest(raw) != record["sha256"]:
        raise ValueError(f"Trace digest mismatch: {path}")
    values = np.loadtxt(raw.splitlines())
    if (values.shape != (2001, 3) or not np.isfinite(values).all()
            or not np.all(np.diff(values[:, 0]) > 0)
            or not np.all(np.hypot(values[:, 1], values[:, 2]) > 0)):
        raise ValueError(f"Trace is outside the validated input contract: {path}")
    return values


class Fitter:
    def __init__(self, reference):
        expected = json.loads((reference / "rf-calibration/source_hashes.json").read_text())
        for name, sha256 in expected.items():
            if digest(Path(name).read_bytes()) != sha256:
                raise ValueError(f"Reference code digest mismatch: {name}")
        frontend = reference / "frontend-source"
        sys.path.insert(0, str(frontend))
        from FitCall import fitCall
        from mainFit import PARAMETER_NAMES
        if iminuit.__version__ != "2.33.0":
            raise ValueError("The archived fitter uses iminuit 2.33.0")
        self.fit_call = fitCall
        self.names = list(PARAMETER_NAMES)
        self.provenance = dict(python=platform.python_version(), numpy=np.__version__,
                               iminuit=iminuit.__version__, source_sha256=expected,
                               wrapper_sha256=digest(Path(__file__).read_bytes()),
                               weights=dict(S12=.05, S21=.02, S22=.02),
                               q0_scales=[1, .6, 1.6], optimizer=["MIGRAD", "HESSE"])

    def fit(self, session, data):
        mode, files = session["mode"], session["files"]
        grid = data["S22"][:, 0]
        if any(not np.array_equal(data[port][:, 0], grid) for port in PORTS):
            raise ValueError("Fit requires identical frequency grids")
        nominal = (grid[0] + grid[-1]) / 2
        k1 = (.001122, .071, .0566)[MODES.index(mode)]
        q0 = (52490, 53800, 38730)[MODES.index(mode)]
        k2 = .8
        amp = {port: np.hypot(data[port][:, 1], data[port][:, 2]) for port in PORTS}
        coupling = 2 * np.sqrt(k1 * k2) / (1 + k1 + k2)
        guess = [float(amp["S12"].max() / coupling), float(nominal), q0, k1, k2,
                 float(amp["S21"].max() / coupling), float(np.median(amp["S22"])), 0]
        lower = [1e-12, float(nominal - 1e6), 1000, 1e-6, .0001, 1e-8, 1e-8, -5]
        upper = [1, float(nominal + 1e6), 1e7, 10, 20, 1e7, 1e7, 5]
        trials = []
        scales = self.provenance["q0_scales"]
        for scale in scales:
            initial = guess.copy()
            initial[2] *= scale
            trials.append(self.fit_call(*(files[p]["path"] for p in ("S12", "S22", "S21")),
                                        grid[0], grid[-1], initial, self.names, lower, upper))
        fit, datasets = min(trials, key=lambda trial: trial[0].fval)
        values = dict(zip(self.names, map(float, fit.values)))
        errors = dict(zip(self.names, map(float, fit.errors)))
        loaded = values["Q0"] / (1 + values["beta1"] + values["beta2"])
        stable = float(np.ptp([candidate.values["f0"] for candidate, _ in trials]))
        flags = [label for condition, label in [
            (not fit.valid, "invalid_minimum"), (not fit.fmin.has_accurate_covar, "inaccurate_covariance"),
            (fit.fmin.has_parameters_at_limit, "parameter_at_limit"),
            (fit.fval / fit.ndof >= 3, "large_relative_residual"), (stable > 1000, "seed_f0_spread_over_1kHz")
        ] if condition]
        arrays = {}
        for port, (frequency, measured, model) in datasets.items():
            residual = measured - model
            arrays[port] = np.column_stack((frequency, measured, model, residual,
                                             residual / measured,
                                             np.arctan2(data[port][:, 2], data[port][:, 1])))
        return dict(
            parameters=dict(**values, Q_loaded=loaded), formal_errors=errors,
            fval=float(fit.fval), ndof=int(fit.ndof), chi2_ndof=float(fit.fval / fit.ndof),
            valid=bool(fit.valid), accurate_covariance=bool(fit.fmin.has_accurate_covar),
            at_limit=bool(fit.fmin.has_parameters_at_limit), quality_flags=flags,
            seed_f0_spread_hz=stable, optimizer_diagnostics=str(fit.fmin),
            covariance_parameter_order=self.names,
            covariance=np.asarray(fit.covariance).tolist() if fit.covariance is not None else None,
            guess=guess, lower=lower, upper=upper,
            trials=[dict(scale=scale, fval=float(m.fval), valid=bool(m.valid),
                         values=dict(zip(self.names, map(float, m.values))), diagnostics=str(m.fmin))
                    for scale, (m, _) in zip(scales, trials)],
            residual_rms={port: float(np.sqrt(np.mean(a[:, 4] ** 2))) for port, a in arrays.items()},
        ), arrays


def replay(fitter, archive):
    checks = []
    for mode in MODES:
        previous = next(row for row in archive if row["mode"] == mode)
        result, _ = fitter.fit(previous, {port: trace(previous["files"][port]) for port in PORTS})
        expected = previous["summary"]
        delta = {key: value - expected[key] for key, value in result["parameters"].items()}
        delta["chi2_ndof"] = result["chi2_ndof"] - expected["chi2_ndof"]
        checks.append(dict(id=previous["id"], mode=mode, differences=delta, exact=not any(delta.values())))
    return checks

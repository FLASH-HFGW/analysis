"""Fit gauge-invariant cavity parameters using measured transmission peaks."""
import numpy as np
from iminuit import Minuit, cost

from fitting import MODES, PORTS


WEIGHTS = dict(S12=.05, S21=.02, S22=.02)


def configuration(grid, amplitude):
    """Use the common transmission peak and its half-power crossings."""
    transmission = np.sqrt(
        amplitude["S12"] / np.max(amplitude["S12"])
        * amplitude["S21"] / np.max(amplitude["S21"])
    )
    smoothed = np.convolve(np.pad(transmission, 4, mode="edge"), np.ones(9) / 9, mode="valid")
    peak = int(np.argmax(smoothed))
    level = smoothed[peak] / np.sqrt(2)
    left = np.flatnonzero(smoothed[:peak] <= level)
    right = np.flatnonzero(smoothed[peak:] <= level)
    if not len(left) or not len(right):
        raise ValueError("Common transmission peak lacks two measured half-power crossings")
    low, high = grid[left[-1]], grid[peak + right[0]]
    center = grid[peak]
    width = high - low
    if width < 9 * max(np.diff(grid)):
        raise ValueError("Transmission linewidth is unresolved at the smoothing scale")
    return dict(seed_hz=float(center), linewidth_hz=float(width),
                bounds_hz=[float(low), float(high)],
                windows_hz=[[float(max(grid[0], center - k * width)),
                             float(min(grid[-1], center + k * width))] for k in (1.5, 3)])


def fit(fitter, mode, data):
    from FitFunctions import modS12, modS21, modS22

    grid = data["S22"][:, 0]
    if any(not np.array_equal(grid, data[p][:, 0]) for p in PORTS):
        raise ValueError("Frequency grids differ")
    amp = {p: np.hypot(data[p][:, 1], data[p][:, 2]) for p in PORTS}
    config = configuration(grid, amp)
    center, width = config["seed_hz"], config["linewidth_hz"]
    # Fix one coordinate of the exact magnitude-model symmetry. Q0,
    # beta1 and beta2 from this representation are gauge-dependent.
    beta1 = (.001122, .071, .0566)[MODES.index(mode)]
    models = dict(S12=modS12, S21=modS21, S22=modS22)
    trials = []
    for window in config["windows_hz"]:
        mask = (window[0] <= grid) & (grid <= window[1])
        costs = [cost.LeastSquares(grid[mask], amp[p][mask], WEIGHTS[p] * amp[p][mask],
                                   models[p]) for p in PORTS]
        for beta2 in (.5, 1.5):
            coupling = 2 * np.sqrt(beta1 * beta2) / (1 + beta1 + beta2)
            initial = [float(amp["S12"].max() / coupling), center,
                       center / width * (1 + beta1 + beta2), beta1, beta2,
                       float(amp["S21"].max() / coupling), float(np.median(amp["S22"])), 0.]
            limits = [(1e-12, 1), config["bounds_hz"], (1000, 1e7), (1e-6, 10),
                      (.0001, 20), (1e-8, 1e7), (1e-8, 1e7), (-5, 5)]
            m = Minuit(sum(costs), initial, name=fitter.names)
            m.limits = limits
            m.fixed["beta1"] = True
            m.migrad()
            m.hesse()
            values = dict(zip(fitter.names, map(float, m.values)))
            q0, b2 = values["Q0"], values["beta2"]
            q = q0 / (1 + beta1 + b2)
            q_error = None
            if m.covariance is not None:
                grad = np.zeros(len(fitter.names))
                grad[fitter.names.index("Q0")] = q / q0
                grad[fitter.names.index("beta2")] = -q*q / q0
                var = float(grad @ np.asarray(m.covariance) @ grad)
                if np.isfinite(var) and var > 0:
                    q_error = float(np.sqrt(var))
            trials.append(dict(window_hz=window, initial=initial, limits=limits,
                               values=dict(**values, Q_loaded=q),
                               f0_error_hz=float(m.errors["f0"]), q_error=q_error,
                               ndof=m.ndof, chi2_ndof=m.fval / m.ndof,
                               valid=m.valid, accurate_covariance=m.accurate,
                               at_limit=m.fmin.has_parameters_at_limit,
                               diagnostics=str(m.fmin),
                               residual_rms={p: float(np.sqrt(np.mean(
                                   ((amp[p][mask] - models[p](grid[mask], m.values))
                                    / amp[p][mask])**2))) for p in PORTS}))
    # Select among starts on the widest measured window, which retains
    # more baseline evidence. Use the narrow window as a sensitivity check.
    def rank(row):
        return not row["valid"], row["chi2_ndof"]

    primary = min(trials[2:], key=rank)
    check = min(trials[:2], key=rank)
    flags = []
    if not primary["accurate_covariance"] or primary["q_error"] is None:
        flags.append("inadequate_covariance")
    if primary["at_limit"]:
        flags.append("parameter_at_limit")
    if primary["chi2_ndof"] >= 3:
        flags.append("large_relative_residual")
    f_delta = abs(primary["values"]["f0"] - check["values"]["f0"])
    q_delta = abs(primary["values"]["Q_loaded"] / check["values"]["Q_loaded"] - 1)
    if not check["valid"] or f_delta > max(np.median(np.diff(grid)), .02 * width) or q_delta > .05:
        flags.append("window_sensitivity")
    for pair in (trials[:2], trials[2:]):
        if not all(t["valid"] for t in pair) or (
                abs(pair[0]["values"]["f0"] - pair[1]["values"]["f0"]) > .02 * width
                or abs(pair[0]["values"]["Q_loaded"] / pair[1]["values"]["Q_loaded"] - 1) > .05):
            flags.append("seed_sensitivity")
            break
    return dict(configuration=config, selected=primary, trials=trials, quality_flags=flags,
                window_f0_delta_hz=float(f_delta), window_q_fractional_delta=float(q_delta),
                status="failed" if not primary["valid"] else "questionable" if flags else "validated")

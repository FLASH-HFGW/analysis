"""Held-out comparison of provisional, correlation and complex VNA pole templates."""
import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from scipy.optimize import least_squares
from scipy.signal import fftconvolve
import uproot

from fit_iq_correlation_decay import fit_upper_envelope
from iq_burst_filter import MODES, ImpulseFilter
from iq_root import load_root
from reconstruct_iq_v32 import blocks


def complex_pole(trace, center_hz, linewidth_hz, span_mhz):
    """Fit complex transmission with affine feedthrough and nuisance delay."""
    x = (trace[:, 0]-center_hz)*1e-6
    use = abs(x) <= span_mhz
    x = x[use]
    z = trace[use, 1]+1j*trace[use, 2]

    def response(parameters):
        offset, width, delay = parameters
        design = np.column_stack((np.ones(len(x)), x, 1/(1+2j*(x-offset)/width)))
        design *= np.exp(-2j*np.pi*x*delay)[:, None]
        coefficients = np.linalg.lstsq(design, z, rcond=None)[0]
        return design @ coefficients-z, coefficients

    def residual(parameters):
        errors, _ = response(parameters)
        return np.r_[errors.real, errors.imag]

    fit = min((least_squares(residual, [0, linewidth_hz*1e-6, delay],
                             bounds=([-0.2, 0.02, -5], [0.2, 2.5, 5]))
               for delay in (-1., 0., 1.)), key=lambda candidate: candidate.cost)
    offset, width, delay = fit.x
    errors, coefficients = response(fit.x)
    return dict(center_hz=float(center_hz+offset*1e6), linewidth_hz=float(width*1e6),
                tau_us=float(1/(np.pi*width)), delay_us=float(delay),
                pole_phase_rad=float(np.angle(coefficients[2])), span_mhz=span_mhz,
                relative_residual=float(np.linalg.norm(errors)/np.linalg.norm(z)), points=len(x),
                at_bound=bool(np.any(fit.active_mask)))


def calibration(vna, correlation, cfg):
    evidence_path, traces_path = vna
    evidence = json.loads(evidence_path.read_text())
    output, coordinates = {}, {}
    with np.load(traces_path) as traces, np.load(correlation) as cov:
        for mode in MODES:
            nominal, tau = cfg["modes"][mode]
            archive = evidence["modes"][mode]
            fit = archive["offline_fit"]
            trace = traces[archive["traces"]["S21"]["array_key"]]
            source = Path(archive["traces"]["S21"]["path"])
            verified = source.is_file()
            if verified:
                if hashlib.sha256(source.read_bytes()).hexdigest() != archive["traces"]["S21"]["sha256"]:
                    raise ValueError(f"{mode} original S21 checksum differs from the frozen evidence")
                np.testing.assert_array_equal(np.loadtxt(source), trace)
            center = float(fit["f0_hz"])
            q = float(fit["Q_loaded"])
            poles = [complex_pole(trace, center, center/q, span) for span in (.45, .75, .95)]
            historical = [fit_upper_envelope(cov["lag_s"]*1e6, cov[mode+"_normalized_covariance"].real,
                                             (.3, stop)) for stop in (3.,4.,6.)]
            input_coords = evidence["coordinates"]["modes"][mode]
            rf_nominal = input_coords["RF_nominal_VNA_hz"]
            pole = poles[1]
            coordinates[mode] = dict(A=[nominal,tau], B=[nominal,historical[1]["tau_us"]*1e-6],
                                     C=[nominal+pole["center_hz"]-rf_nominal,pole["tau_us"]*1e-6])
            output[mode] = dict(historical=historical, complex_poles=poles, original_trace=archive["traces"]["S21"],
                                original_hash_verified=verified, archived_fit_id=fit["collection_id"],
                                archived_center_hz=center, archived_q_loaded=q,
                                archived_tau_us=q/(np.pi*center)*1e6, variants=coordinates[mode])
    return output, coordinates


def weighted_overlaps(models, psd):
    reference = next(iter(models.values()))
    spectral = {key: np.fft.fft(model.template, len(psd)) /
                np.sqrt(np.maximum(psd, reference.floor)) for key, model in models.items()}
    return {f"{a}/{b}": float(abs(np.vdot(x,y))/(np.linalg.norm(x)*np.linalg.norm(y)))
            for a,x in spectral.items() for b,y in spectral.items()}


def evaluate(source, baseline, coordinates, cadence, config):
    with uproot.open(baseline) as file:
        root = load_root(file)
        meta = dict(root["metadata"].attrs)
        stats = {m: dict(root["statistics/"+m].attrs) for m in MODES}
        timing = root["timing/digitizer_events"][:]
    fs = meta["fs_hz"]
    if (meta["run_number"] != config["run"] or fs != config["fs_hz"]
            or source.stat().st_size != meta["source_size_bytes"]
            or meta["iq_convention"] != "I-iQhardware"
            or any(json.loads(meta["bor_lo_json"])[k] != v for k,v in config["lo"].items())):
        raise ValueError("study configuration and RAW do not match the baseline provenance")
    pairs = json.loads(meta["pairs_json"])
    scale = np.array(json.loads(meta["bor_settings_json"])["Channel_range_mV"])*(.002/65535)
    profile = dict(raw_read_s=0., decode_s=0.)
    rng = np.random.default_rng(1429)
    epochs, initial = [], {}
    previous = None
    wall = time.perf_counter()

    def convert(words, mode):
        i,q = pairs[mode]
        mu = complex(stats[mode]["mean_I_V"], -stats[mode]["mean_Qhardware_V"])
        return (words[i]*scale[i]-1j*words[q]*scale[q]-mu).astype("c8")

    for segment, offset, words in blocks(source, timing, meta, profile):
        if segment != previous:
            models = {}
            for mode in MODES:
                train = convert(words[:, :words.shape[1]//2], mode)
                models[mode] = {key: ImpulseFilter(train, fs, *parameters)
                                for key, parameters in coordinates[mode].items()}
                initial[f"{segment}/{mode}"] = weighted_overlaps(models[mode], models[mode]["A"].psd)
            previous, origin = segment, offset
            due = offset+words.shape[1]
            continue
        if offset < due:
            continue
        due = origin+(int((offset-origin)/(cadence*fs))+1)*cadence*fs
        epoch = dict(received_index=offset, segment=segment, modes={})
        for mode in MODES:
            active = models[mode]
            z = convert(words, mode)
            halo = max(m.radius for m in active.values())+41
            arrivals = np.arange(1024, len(z)-1024, 16384)
            phase = np.exp(1j*rng.uniform(-np.pi, np.pi, len(arrivals)))
            holdout_psd = ImpulseFilter(z, fs, *coordinates[mode]["A"]).psd
            comparisons = dict(overlap_held_out_psd=weighted_overlaps(active, holdout_psd), filters={})
            for key, model in active.items():
                started = time.thread_time()
                estimate = fftconvolve(z, model.kernel, mode="same")[halo:-halo]
                score = abs(estimate)/model.sigma
                noise = len(list(model.search(z, halo, len(z)-halo, 6, 40)))
                result = dict(variance=float(np.mean(score**2)), quantiles=np.quantile(score,[.5,.95,.999]).tolist(),
                              samples=len(score), triggers=noise, scenarios={})
                for shape, truth in active.items():
                    for level in (6, 8):
                        test = z.copy()
                        injected = level*truth.sigma*phase
                        for idx, amplitude in zip(arrivals,injected):
                            test[idx:idx+len(truth.template)] += amplitude*truth.template
                        found = []
                        for idx, _, fit, _ in model.search(test, halo, len(test)-halo, 6, 40):
                            nearest = np.argmin(abs(arrivals-idx))
                            lag = idx-arrivals[nearest]
                            if abs(lag) <= 5:
                                ratio = fit/injected[nearest]*np.exp(-2j*np.pi*coordinates[mode][shape][0]*lag/fs)
                                found.append([int(lag),float(abs(ratio)),float(np.angle(ratio))])
                        result["scenarios"][f"{shape}/{level}"] = dict(injected=len(arrivals), found=found)
                result["cpu_s"] = time.thread_time()-started
                comparisons["filters"][key] = result
            epoch["modes"][mode] = comparisons
        epochs.append(epoch)
    return dict(raw_profile=profile, wall_s=time.perf_counter()-wall, epochs=epochs, training_overlap=initial)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "baseline", "config", "vna_evidence", "vna_arrays", "correlation"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--cadence-s", type=float, default=20)
    args = parser.parse_args()
    if not np.isfinite(args.cadence_s) or args.cadence_s <= 0:
        parser.error("cadence must be finite and positive")
    cfg = json.loads(args.config.read_text())
    measured, hypotheses = calibration((args.vna_evidence,args.vna_arrays),args.correlation,cfg)
    print(json.dumps(dict(calibration=measured, cadence_s=args.cadence_s,
                          template_ids=dict(A="provisional-ringdown-v1", B="run680-signed-envelope-v1",
                                            C="run1429-s21-conditional-complex-pole-v1"),
                          study=evaluate(args.source,args.baseline,hypotheses,args.cadence_s,cfg)), indent=2))


if __name__ == "__main__":
    main()

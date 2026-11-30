"""Paired held-out study of periodic PSD updates; independent of reconstruction."""
import argparse
import json
from pathlib import Path
import resource
import time

import numpy as np
from scipy.signal import fftconvolve
import uproot

from iq_burst_filter import ImpulseFilter, MODES
from iq_root import load_root
from iq_noise_warm import chain_state, load_predecessor
from reconstruct_iq_v32 import blocks


def evaluate(model, z, injections, phase, reference_sigma, center, fs):
    distance = 40
    halo = model.radius+distance+1
    filtered = fftconvolve(z, model.kernel, mode="same")[halo:-halo]
    score = abs(filtered)/model.sigma
    noise = len(list(model.search(z, halo, len(z)-halo, 6, distance)))
    trials = []
    for level in (4, 6, 8, 12):
        signal = z.copy()
        amplitude = level*reference_sigma*np.exp(1j*phase)
        for index, value in zip(injections, amplitude):
            signal[index:index+len(model.template)] += value*model.template
        results = []
        for index, _, fitted, _ in model.search(signal, halo, len(signal)-halo, 6, distance):
            i = np.argmin(abs(injections-index))
            lag = int(index-injections[i])
            if abs(lag) <= 5:
                ratio = fitted/amplitude[i]*np.exp(-2j*np.pi*center*lag/fs)
                results.append([lag, float(abs(ratio)), float(np.angle(ratio))])
        trials.append(dict(level=level, injected=len(injections), recovered=results))
    return dict(sigma_v=model.sigma, variance_ratio=float(np.mean(score**2)),
                quadrature_pseudo_fraction=float(abs(np.mean(filtered**2))/np.mean(abs(filtered)**2)),
                score_quantiles=np.quantile(score, [.5, .95, .99, .999]).tolist(),
                noise_triggers=noise, searched=len(score), trials=trials)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "baseline", "config", "psd_output"):
        p.add_argument(name, type=Path)
    p.add_argument("--predecessor", type=Path, help="compare inherited fixed and mean-Welch updates")
    p.add_argument("--cadence-s", type=float, default=20.)
    args = p.parse_args()
    if not np.isfinite(args.cadence_s) or args.cadence_s <= 0 or args.psd_output.exists():
        p.error("require positive cadence and a new PSD output")
    with uproot.open(args.baseline) as file:
        root = load_root(file)
        meta = dict(root["metadata"].attrs)
        stats = {m: dict(root["statistics/"+m].attrs) for m in MODES}
        timing = root["timing/digitizer_events"][:]
        configuration = json.loads(args.config.read_text())
        inherited = {}
        if args.predecessor:
            inherited, provenance = load_predecessor(args.predecessor, int(meta["run_number"]),
                                                    chain_state(root, configuration["modes"]),
                                                    configuration["modes"])
            if not inherited:
                raise ValueError(f"paired study requires compatible inheritance: {provenance}")
    fs = float(meta["fs_hz"])
    pairs = json.loads(meta["pairs_json"])
    scale = np.array(json.loads(meta["bor_settings_json"])["Channel_range_mV"])*(.002/65535)
    templates = configuration["modes"]
    lo = json.loads(meta["bor_lo_json"])
    if (meta["run_number"] != configuration["run"] or fs != configuration["fs_hz"]
        or meta["iq_convention"] != "I-iQhardware" or set(templates) != set(MODES)
        or any(lo[key] != value for key, value in configuration["lo"].items())):
        raise ValueError("noise-study configuration is incompatible with the RAW baseline")
    profile = dict(raw_read_s=0., decode_s=0., fixed_cpu_s=0., adaptive_cpu_s=0.,
                   adaptive_fit_cpu_s=0., inherited_cpu_s=0., extra_model_array_bytes=0)
    epochs, spectra = [], {}
    previous = None
    initial_segment = None
    rng = np.random.default_rng(1429)
    wall = time.perf_counter()

    def volts(words, mode):
        i, q = pairs[mode]
        mean = stats[mode]["mean_I_V"]-1j*stats[mode]["mean_Qhardware_V"]
        return (words[i]*scale[i]-1j*words[q]*scale[q]-mean).astype(np.complex64)

    for segment, index, words in blocks(args.source, timing, meta, profile):
        if previous is None or segment != previous[0]:
            origin = index
            if initial_segment is None:
                initial_segment = segment
            half = words.shape[1]//2
            start = time.process_time()
            fixed = {m: ImpulseFilter(volts(words[:, :half], m), fs, *templates[m]) for m in MODES}
            profile["fixed_cpu_s"] += time.process_time()-start
            for mode, model in fixed.items():
                spectra[f"fixed_{segment}_{mode}"] = model.psd
                if inherited and segment == initial_segment:
                    spectra[f"inherited_{segment}_{mode}"] = inherited[mode].psd
            due = index+words.shape[1]
        elif index >= due and words.shape[1] >= 16384 and previous[2].shape[1] >= 32768:
            train = previous[2]
            training_start = previous[1]+train.shape[1]//2
            epoch = dict(segment=segment, evaluation_start=index, training_start=training_start,
                         fixed_training_start=origin, training_samples=train.shape[1]//2, modes={})
            injections = np.arange(1024, words.shape[1]-1024, 8192)
            phase = rng.uniform(-np.pi, np.pi, len(injections))
            for mode in MODES:
                z = volts(words, mode)
                held = volts(train[:, train.shape[1]//2:], mode)
                # Preserve the fixed fit if a high-amplitude event contaminates the training block.
                veto = bool(np.max(abs(held)) > 7*stats[mode]["ac_rms_V"])
                started = time.process_time()
                use_inherited = bool(inherited) and segment == initial_segment
                predecessor = inherited[mode] if use_inherited else fixed[mode]
                if veto or (use_inherited and index-origin < args.cadence_s*fs):
                    adaptive = predecessor
                else:
                    adaptive = ImpulseFilter(held, fs, *templates[mode],
                                             average="mean" if args.predecessor else "median")
                profile["adaptive_fit_cpu_s"] += time.process_time()-started
                if adaptive is not fixed[mode] and adaptive is not predecessor:
                    profile["extra_model_array_bytes"] = max(profile["extra_model_array_bytes"],
                        adaptive.psd.nbytes + adaptive.kernel.nbytes + adaptive.template.nbytes)
                spectra[f"adaptive_{len(epochs)}_{mode}"] = adaptive.psd
                frequency = np.fft.fftfreq(len(adaptive.psd), 1/fs)
                near = abs(frequency-templates[mode][0]) < 80e3
                result = dict(veto=veto,
                              applied_training=("predecessor" if use_inherited and adaptive is predecessor
                                                else "initial" if adaptive is fixed[mode] else "previous block"),
                              band_power_ratio=float(adaptive.psd[near].sum()/fixed[mode].psd[near].sum()),
                              psd_key=f"adaptive_{len(epochs)}_{mode}")
                arms = [("fixed", fixed[mode]), ("adaptive", adaptive)]
                if args.predecessor:
                    arms.append(("inherited", predecessor))
                for label, model in arms:
                    started = time.process_time()
                    result[label] = evaluate(model, z, injections, phase, fixed[mode].sigma,
                                             templates[mode][0], fs)
                    profile[label+"_cpu_s"] += time.process_time()-started
                epoch["modes"][mode] = result
            epochs.append(epoch)
            due = origin+(int((index-origin)/(args.cadence_s*fs))+1)*args.cadence_s*fs
        previous = segment, index, words
    with args.psd_output.open("xb") as file:
        np.savez_compressed(file, **spectra)
    print(json.dumps(dict(profile, fs_hz=fs, cadence_s=args.cadence_s, epochs=epochs,
                          rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          wall_s=time.perf_counter()-wall), indent=2))


if __name__ == "__main__":
    main()

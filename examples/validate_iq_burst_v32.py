"""Inject a provisional ringdown into held-out I/Q from the first digitizer block."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve
import uproot

from iq_burst_filter import ImpulseFilter, MODES
from iq_root import load_root
from reconstruct_iq_v32 import blocks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "baseline", "config"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with uproot.open(args.baseline) as file:
        root = load_root(file)
        meta = dict(root["metadata"].attrs)
        timing = root["timing/digitizer_events"][:1]
    profile = dict(raw_read_s=0., decode_s=0.)
    reader = blocks(args.source, timing, meta, profile)
    with_reader = next(reader)[2]
    reader.close()
    models = json.loads(args.config.read_text())["modes"]
    scale = np.array(json.loads(meta["bor_settings_json"])["Channel_range_mV"]) * (0.002 / 65535)
    pairs = json.loads(meta["pairs_json"])
    fs = meta["fs_hz"]
    result = {}
    for mode in MODES:
        i, q = pairs[mode]
        z = (with_reader[i]*scale[i] - 1j*with_reader[q]*scale[q]).astype(np.complex64)
        train, held_out = np.split(z, 2)
        noise = held_out - train.mean()
        model = ImpulseFilter(train-train.mean(), fs, *models[mode])
        distance = 40
        halo = model.radius + distance+1
        filtered = fftconvolve(noise, model.kernel, mode="same")[halo:-halo]
        count = len(list(model.search(noise, halo, len(noise)-halo, 6, distance)))
        trials = {}
        arrivals = np.arange(1024, len(noise)-1024, 4096)
        phases = 2*np.pi*np.arange(len(arrivals))/len(arrivals)
        for nominal_snr in (4, 6, 8, 12):
            simulated = noise.copy()
            expected = nominal_snr*model.sigma*np.exp(1j*phases)
            for index, amplitude in zip(arrivals, expected):
                simulated[index:index+len(model.template)] += amplitude * model.template
            offsets, ratios = [], []
            for index, _, amplitude, _ in model.search(simulated, halo, len(noise)-halo, 6, distance):
                nearest = int(np.argmin(abs(arrivals-index)))
                offset = int(index-arrivals[nearest])
                if abs(offset) <= 5:
                    offsets.append(offset)
                    # Remove the nominal phase advance caused by the lag error.
                    rotation = np.exp(-2j*np.pi*models[mode][0]*offset/fs)
                    ratios.append(amplitude*rotation/expected[nearest])
            trials[nominal_snr] = dict(
                recovered=len(offsets), injected=len(arrivals),
                mean_offset_samples=float(np.mean(offsets)) if offsets else None,
                abs_amplitude_ratio_median=float(np.median(np.abs(ratios))) if ratios else None,
                abs_phase_error_median_rad=float(np.median(abs(np.angle(ratios)))) if ratios else None)
        result[mode] = dict(noise_samples=len(filtered), false_triggers=count,
                            variance_ratio=float(np.mean(abs(filtered)**2)/model.sigma**2),
                            pseudo_covariance_fraction=float(abs(np.mean(filtered**2))/np.mean(abs(filtered)**2)),
                            trials=trials)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

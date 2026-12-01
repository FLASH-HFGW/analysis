"""Lossless single-pass staging and predecessor-model rejection tests."""
from argparse import Namespace
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from iq_burst_filter import MODES, ImpulseFilter
from iq_noise_warm import VERSION, digest, discover_predecessor, fingerprint, load_predecessor
from reconstruct_iq_v32 import scan
from reconstruct_iq_v32_single import DeferredADC


class SinglePassTest(unittest.TestCase):
    def test_lossless_deferred_frames_and_limit(self):
        words = np.random.default_rng(42).integers(-32768, 32768, (6, 2048), dtype=np.int16)
        for codec in ("word", "byte-plane"):
            with self.subTest(codec=codec):
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory)/"temporary.zst"
                    cache = DeferredADC(path, 50000, codec)
                    try:
                        cache.append(0, 0, words)
                        cache.append(1, 2048, words)
                        with self.assertRaisesRegex(ValueError, "exceed"):
                            cache.append(1, 4096, words)
                        blocks = list(cache.replay())
                        self.assertEqual([(seg, start) for seg, start, _ in blocks], [(0, 0), (1, 2048)])
                        for _, _, actual in blocks:
                            np.testing.assert_array_equal(actual, words)
                    finally:
                        cache.close()
                    self.assertFalse(path.exists())

    def test_noise_integrity_and_chain_compatibility(self):
        fs = 5e6
        templates = {m: [1.25e6, 2e-6] for m in MODES}
        model = ImpulseFilter(None, fs, *templates[MODES[0]], psd=np.full(8192, 1e-10, "f4"))
        fingerprint = dict(fs_hz=fs, switch=1)
        body = dict(version=VERSION, source_run=10, acquisition_unix=1000, chain_stable=True,
                    created_utc="2026-01-01T00:00:00+00:00", fingerprint=fingerprint,
                    modes={m: dict(psd=model.psd.tolist(), bins=8192, df_hz=fs/8192,
                                   sigma_v=model.sigma, training_samples=524288, training_peak_rms=4,
                                   stationarity=dict(windows=209, ratio_95_05=1.03)) for m in MODES})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"predecessor.json"
            path.write_text(json.dumps(dict(model=body, sha256=digest(body))))
            state = (fingerprint, fingerprint, 1010)
            accepted, info = load_predecessor(path, 11, state, templates)
            self.assertEqual(info["status"], "inherited")
            np.testing.assert_array_equal(accepted[MODES[2]].kernel, model.kernel)
            changed = dict(fs_hz=fs, switch=2)
            result, reason = load_predecessor(path, 11, (changed, changed, 1010), templates)
            self.assertFalse(result)
            self.assertIn("switch", reason["rejection"])
            result, reason = load_predecessor(path, 11, (fingerprint, changed, 1010), templates)
            self.assertFalse(result)
            self.assertIn("BOR and EOR", reason["rejection"])
            body["modes"][MODES[0]]["psd"][0] *= 2
            path.write_text(json.dumps(dict(model=body, sha256="incorrect")))
            result, reason = load_predecessor(path, 11, state, templates)
            self.assertFalse(result)
            self.assertIn("integrity", reason["rejection"])
            rejected = Path(directory)/"run00010-noise.json"
            path.rename(rejected)
            accepted, info = discover_predecessor(Path(directory), 11, state, templates)
            self.assertFalse(accepted)
            self.assertEqual(info["rejected_predecessors"][0]["file"], rejected.name)

    def test_non_twpa_path_requires_recorded_fet_settings(self):
        templates = {m: [1.25e6, 2e-6] for m in MODES}
        coordinates = {"modes": {m: {"center_digital_IQ_hz": 1.25e6} for m in MODES}}
        meta = dict(midas_layout="SPE", channels_present=6, fs_hz=5e6,
                    iq_convention="I-iQhardware", pairs_json="{}")
        required = ("freq RS", "freq Teled Ch1", "freq Teled Ch2",
                    "freq Pump", "power Pump", "onoff Pump", "Ref Oscill Pump")
        odb = {"Equipment": {
            "NetBox": {"Settings": {"Channel_range_mV": [2000]*6, "Channels_enabled": 63}},
            "LocalOscill": {"Variables": dict.fromkeys(required, 1)},
            "CryoSwitch": {"Variables": dict.fromkeys(("RT1_status", "CR1_status", "CR2_status"), 1)},
            "SA": {"Variables": {"Input_Atten": 0}},
        }, "Experiment": {"Run Parameters": {"With_LO": True, "With_TWPA": False}}}
        with self.assertRaisesRegex(ValueError, "no recorded FET"):
            fingerprint(meta, odb, coordinates, templates)
        odb["Equipment"]["FET"] = {"Variables": {"Enabled": True}}
        result = fingerprint(meta, odb, coordinates, templates)
        self.assertEqual(result["optional_settings"], {"FET/Variables/Enabled": True})

    def test_warm_starts_before_local_training_and_resets_at_gap(self):
        rng = np.random.default_rng(42)
        fs, n = 5e6, 65536
        templates = {m: [1.25e6, 2e-6] for m in MODES}
        z = (rng.normal(size=n)+1j*rng.normal(size=n)).astype("complex64")*.005
        model = ImpulseFilter(z, fs, *templates[MODES[0]])
        data = np.rint(rng.normal(size=(2, 6, n))*100).astype(np.int16)
        onset = 512
        pulse = 7500*model.template
        data[:, 0, onset:onset+len(pulse)] += pulse.real.astype(np.int16)
        data[:, 1, onset:onset+len(pulse)] -= pulse.imag.astype(np.int16)
        stream = [(0, 0, data[0]), (1, n, data[1])]
        meta = dict(pairs_json=json.dumps({m: [2*i, 2*i+1] for i,m in enumerate(MODES)}),
                    bor_settings_json=json.dumps({"Channel_range_mV": [2000]*6}))
        stats = {m: dict(ac_rms_V=.009, mean_I_V=0, mean_Qhardware_V=0) for m in MODES}
        profile = dict(threshold_s=0., filter_s=0.)
        local = {}
        _, found, applied, _ = scan(None, None, meta, stats, templates, fs,
                                    Namespace(dead_us=8, trigger=30), profile, iter(stream),
                                    inherited={m: model for m in MODES}, measured=local)
        self.assertIn((0, 0, onset), [r[:3] for r in found])
        self.assertTrue(all(r[0] == 0 for r in found))
        self.assertIs(applied[0, MODES[0]][2], model)
        self.assertEqual(applied[0, MODES[0]][1], 0)
        self.assertEqual(local[0, MODES[0]][1], n//2)
        self.assertIsNot(applied[1, MODES[0]][2], model)


if __name__ == "__main__":
    unittest.main()

"""Lossless single-pass staging and predecessor-model rejection tests."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from iq_burst_filter import MODES, ImpulseFilter
from iq_noise_warm import VERSION, digest, load_predecessor
from reconstruct_iq_v32_single import DeferredADC


class SinglePassTest(unittest.TestCase):
    def test_lossless_deferred_frames_and_limit(self):
        words = np.random.default_rng(42).integers(-32768, 32768, (6, 2048), dtype=np.int16)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"temporary.zst"
            cache = DeferredADC(path, 50000)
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


if __name__ == "__main__":
    unittest.main()

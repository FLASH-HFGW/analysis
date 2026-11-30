"""Regression tests for threshold levels, candidate staging and adaptive noise."""
import tempfile
import unittest

import numpy as np
from scipy.signal import fftconvolve

from iq_burst_filter import ImpulseFilter
from iq_candidate_spool import CandidateSpool
from iq_threshold_coincidences import threshold_coincidences
from recut_iq_threshold import recut


class MultilevelTest(unittest.TestCase):
    def test_nested_pairs_triples_and_segment_isolation(self):
        rows = []
        for mode, peak in enumerate((100, 105, 110)):
            for cut in (3, 5, 7):
                rows.append((0, mode, cut, peak-1, peak+2, peak, 8.))
        rows.append((1, 0, 3, 111, 112, 111, 4.))
        parents, tuples, clusters, background = threshold_coincidences(
            rows, {0: (0, 111), 1: (111, 200)}, 5e6)
        self.assertEqual(parents.tolist(), [0, 0, 0, 3, 3, 3, 6, 6, 6, 9])
        for cut in (3, 5, 7):
            small = [row for row in tuples if row[1] == 1 and row[3] == cut]
            self.assertEqual({row[8] for row in small}, {3, 6})
            full = [row for row in tuples if row[1] == 2 and row[3] == cut]
            self.assertEqual({row[8] for row in full}, {3, 5, 6, 7})
            self.assertEqual(sum(row[9] for row in full), 3)
            self.assertEqual(len({row[10] for row in full}), 1)
        self.assertEqual(len(clusters), 3)
        self.assertTrue(all(row[-1] == 7 for row in clusters))
        self.assertTrue(all(row[0] == 0 for row in tuples))
        self.assertEqual(len(background), 2*3*3*9*4)

    def test_recuts_keep_original_peak_ids(self):
        rows = dict(rms_multiple=np.array([3, 5, 3, 7]), peak_v=np.array([9, 9, 8, 9]),
                    mode=np.array([0, 0, 1, 0]))
        self.assertEqual(recut(rows, [1., 2., 1.], 4.).tolist(), [0])
        for invalid in (3, 2, np.inf):
            with self.assertRaises(ValueError):
                recut(rows, [1., 2., 1.], invalid)

    def test_candidate_spool_crosses_blocks_and_stops_at_gaps(self):
        raw = np.arange(6*1536, dtype=np.int16).reshape(6, -1)
        profile = dict(spool_write_s=0., spool_fetch_s=0.)
        with tempfile.TemporaryFile() as file:
            spool = CandidateSpool(file, 4, 6, profile)
            spool.feed(0, 0, raw[:, :512], [np.array([510])])
            spool.feed(0, 512, raw[:, 512:1024], [np.array([2])])
            spool.feed(1, 1024, raw[:, 1024:], [np.array([0])])
            spool.finish()
            samples = next(spool.fetch([(0, 506, 521), (1, 1024, 1031)]))
            np.testing.assert_array_equal(samples, raw[:, np.r_[506:521, 1024:1031]])
            with self.assertRaises(ValueError):
                list(spool.fetch([(0, 0, 1)]))

    def test_adaptive_normalization_and_injection(self):
        rng = np.random.default_rng(2)
        def noise():
            return (rng.normal(size=262144)+1j*rng.normal(size=262144)).astype("complex64")
        fs = 5e6
        fixed = ImpulseFilter(noise(), fs, 1.25e6, 2e-6)
        adaptive = ImpulseFilter(2*noise(), fs, 1.25e6, 2e-6, average="median")
        np.testing.assert_array_equal(fixed.template, adaptive.template)
        self.assertAlmostEqual(adaptive.sigma/fixed.sigma, 2, delta=.12)
        z = 2*noise()
        response = fftconvolve(z, adaptive.kernel, mode="same")[128:-128]
        self.assertAlmostEqual(float(np.mean(abs(response)**2)/adaptive.sigma**2), 1, delta=.12)
        for onset in (127, 128, 129):
            signal = np.zeros(2048, np.complex64)
            value = 15*adaptive.sigma*np.exp(.7j)
            signal[onset:onset+len(adaptive.template)] += value*adaptive.template
            found = list(adaptive.search(signal, 121, len(signal)-121, 6, 40))
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0][0], onset)
            self.assertAlmostEqual(abs(found[0][2]/value-1), 0, delta=1e-5)


if __name__ == "__main__":
    unittest.main()

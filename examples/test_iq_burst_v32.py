"""Deterministic and colored-noise validation for the experimental extension."""
import unittest

import numpy as np
from scipy.signal import lfilter

from iq_burst_filter import Episodes, ImpulseFilter, coincidences
from reconstruct_iq_v32 import snippets


class BurstTest(unittest.TestCase):
    def test_threshold_boundary_and_gap(self):
        detector = Episodes(1.)
        detector.feed(np.array([0., 4., 6.]), 0, 0)
        detector.feed(np.array([8., 0., 8.]), 3, 0)
        detector.feed(np.array([9., 0.]), 6, 1)
        self.assertIn((0, 3, 1, 4, 3, 8.), detector.finish())
        self.assertIn((0, 7, 5, 6, 5, 8.), detector.finish())
        self.assertIn((1, 7, 6, 7, 6, 9.), detector.finish())
        self.assertEqual(len(detector.finish()), 9)

    def test_normalization_phase_and_boundary(self):
        rng = np.random.default_rng(100)
        fs = 5e6
        for center, decay in ((1.25e6, 2e-6), (1.12e6, 2.2e-6), (-1.25e6, 1.9e-6)):
            def noise(n):
                innovation = rng.standard_normal(n) + 1j*rng.standard_normal(n)
                return lfilter([1], [1, -0.55*np.exp(2j*np.pi*center/fs)], innovation)

            model = ImpulseFilter(noise(262144), fs, center, decay)
            z = noise(262144)
            distance = 40
            halo = model.radius + distance + 1
            self.assertEqual(list(model.search(z, halo, len(z)-halo, 6, distance)), [])
            from scipy.signal import fftconvolve
            filtered = fftconvolve(z, model.kernel, mode="same")[halo:-halo]
            self.assertLess(abs(np.mean(abs(filtered)**2)/model.sigma**2-1), 0.06)
            amplitude = 18 * model.sigma * np.exp(0.8j)
            boundary = 32768
            for offset in (-1, 0, 1):
                arrival = boundary + offset
                injected = np.zeros(65536, np.complex64)
                injected[arrival:arrival+len(model.template)] = amplitude * model.template
                left = list(model.search(injected[:boundary+halo], halo, boundary, 12, distance))
                right = list(model.search(injected[boundary-halo:], halo,
                                          boundary+halo-halo, 12, distance))
                records = left + [(i+boundary-halo, *r) for i, *r in right]
                self.assertEqual(len(records), 1)
                index, snr, value, residual = records[0]
                self.assertEqual(index, arrival)
                self.assertAlmostEqual(snr, 18, places=4)
                self.assertLess(abs(value/amplitude-1), 1e-5)
                self.assertLess(residual, 1e-5)
            hits = 0
            for arrival in range(1000, 251000, 5000):
                z[arrival:arrival+len(model.template)] += amplitude * model.template
            for index, *_ in model.search(z, halo, len(z)-halo, 12, distance):
                hits += abs((index-1000+2500) % 5000 - 2500) <= 8
            self.assertEqual(hits, 50)

    def test_coincidence_span_and_shared_waveforms(self):
        streams = [np.array([[100, 0], [120, 1]]), np.array([[108, 2]]), np.array([[110, 3]])]
        rows = set(coincidences(streams, 10))
        self.assertIn((0, 2, 3, 10), rows)
        self.assertNotIn((1, 2, 3, 12), rows)
        intervals, refs = snippets([(0, 0, 3, 8, 10, 8, 5.), (0, 0, 5, 8, 9, 8, 5.)],
                                  [(0, 1, 10)], {0: (0, 20)}, 3, 6)
        self.assertEqual(intervals, [(0, 5, 17)])
        self.assertEqual(refs, [[0, 0], [0]])


if __name__ == "__main__":
    unittest.main()

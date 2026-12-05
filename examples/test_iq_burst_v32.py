"""Deterministic and colored-noise validation for the experimental extension."""
from argparse import Namespace
import json
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from scipy.signal import lfilter

from iq_candidate_spool import CandidateSpool
from iq_burst_filter import Episodes, ImpulseFilter, MODES, coincidences
from read_iq_burst_v32 import read_snippet
from reconstruct_iq_v32 import WAVEFORM_POLICIES, scan, snippets, snippets_from_spool, spool_blocks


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

    def test_filter_masks_a_digitizer_discontinuity(self):
        rng = np.random.default_rng(21)
        size = 65536
        fs = 5e6
        data = np.rint(rng.standard_normal((2, 6, size))*100).astype(np.int16)
        t = np.arange(80)/fs
        ringdown = 9000*np.exp((-1/(2e-6) + 2j*np.pi*1.25e6)*t)
        # The truncated pulse at the first segment end must not bridge the gap.
        for block, index, length in ((0, size-5, 5), (1, size-2048, len(t))):
            data[block, 0, index:index+length] += ringdown[:length].real.astype(np.int16)
            data[block, 1, index:index+length] -= ringdown[:length].imag.astype(np.int16)
        blocks = [(0, 0, data[0]), (1, size, data[1])]
        pairs = {mode: [2*i, 2*i+1] for i, mode in enumerate(MODES)}
        metadata = dict(pairs_json=json.dumps(pairs),
                        bor_settings_json=json.dumps({"Channel_range_mV": [2000]*6}))
        stats = {mode: dict(ac_rms_V=0.009, mean_I_V=0, mean_Qhardware_V=0)
                 for mode in MODES}
        models = {mode: (1.25e6, 2e-6) for mode in MODES}
        profile = dict(threshold_s=0., filter_s=0.)
        with patch("reconstruct_iq_v32.blocks", return_value=iter(blocks)):
            _, found, _, _ = scan(None, None, metadata, stats, models, fs,
                                  Namespace(dead_us=8, trigger=30), profile)
        self.assertIn((1, 0, 2*size-2048), [row[:3] for row in found])
        self.assertTrue(all(row[0] == 1 for row in found))

    def test_coincidence_span_and_shared_waveforms(self):
        streams = [np.array([[100, 0], [120, 1]]), np.array([[108, 2]]), np.array([[110, 3]])]
        rows = set(coincidences(streams, 10))
        self.assertIn((0, 2, 3, 10), rows)
        self.assertNotIn((1, 2, 3, 12), rows)
        intervals, refs = snippets([(0, 0, 3, 8, 10, 8, 5.), (0, 0, 5, 8, 9, 8, 5.)],
                                  [(0, 1, 10)], {0: (0, 20)}, 3, 6, ("matched", "all-threshold"))
        self.assertEqual(intervals, [(0, 5, 17)])
        self.assertEqual(refs, [[0, 0], [0]])

    def test_compact_spool_preserves_a_high_episode_across_blocks_and_matched_padding(self):
        size = 32768
        data = np.zeros((6, 2 * size), dtype=np.int16)
        data[0, 1000:1100] = 4
        data[0, size-100:size+500] = 6
        data[0, size-2] = 8
        scale = 2000 * (0.002 / 65535)
        metadata = dict(pairs_json=json.dumps({mode: [2*i, 2*i+1] for i, mode in enumerate(MODES)}),
                        bor_settings_json=json.dumps({"Channel_range_mV": [2000]*6}))
        stats = {mode: dict(ac_rms_V=scale, mean_I_V=0, mean_Qhardware_V=0) for mode in MODES}
        with tempfile.TemporaryFile() as backing, patch("reconstruct_iq_v32.ImpulseFilter") as model:
            model.return_value.radius = 16
            model.return_value.search.side_effect = lambda z, lo, *args: [(lo, 8., 1.+0j, 0.)]
            profile = dict.fromkeys(("threshold_s", "filter_s", "spool_write_s", "spool_fetch_s"), 0.)
            spool = CandidateSpool(backing, 80, 120, profile)
            args = Namespace(dead_us=8, trigger=6, retain=WAVEFORM_POLICIES["COMPACT"])
            threshold, matched, _, _ = scan(
                None, None, metadata, stats, {mode: (0, 1.) for mode in MODES},
                5e6, args, profile, candidate_spool=spool,
                decoded=iter(((0, 0, data[:, :size]), (0, size, data[:, size:]))),
            )
            intervals, refs = snippets(threshold, matched, {0: (0, 2*size)}, 80, 120, args.retain)
            self.assertTrue(any(row[2] == 3 and row[3] == 1000 for row in threshold))
            self.assertTrue(all(ref >= 0 for ref in refs[1]))
            self.assertTrue(any(lo < size < hi and hi >= size+500 for _, lo, hi in intervals))
            self.assertFalse(any(lo <= 1000 < hi for lo, hi, _ in spool.index))
            actual = np.concatenate(list(spool.fetch(intervals)), axis=1)
            wanted = np.concatenate([data[:, lo:hi] for _, lo, hi in intervals], axis=1)
            np.testing.assert_array_equal(actual, wanted)

    def test_selective_retention(self):
        threshold = [(0, mode, cut, pos, pos+1, pos, 9.)
                     for mode, cut, pos in ((0, 3, 10), (0, 5, 20), (1, 7, 21),
                                            (0, 3, 40), (1, 3, 41), (2, 3, 42),
                                            (0, 3, 70))]
        matched = [(0, 2, 69)]
        tags = [(0, 0, 40, 0, 3), (0, 1, 41, 0, 4), (0, 2, 42, 0, 5),
                (0, 0, 70, 0, 6), (0, 2, 69, 1, 0)]
        rows = [(0, 0, 1, 2, 2), (0, 3, 4, -1, 1)]
        intervals, refs = snippets(threshold, matched, {0: (0, 90)}, 2, 2,
                                   tags=tags, coincidences=rows)
        self.assertEqual(intervals, [(0, 18, 24), (0, 38, 45), (0, 67, 72)])
        self.assertEqual(refs, [[-1, 0, 0, 1, 1, 1, -1], [2]])
        self.assertEqual(snippets(threshold, matched, {0: (0, 90)}, 2, 2, ()),
                         ([], [[-1]*7, [-1]]))
        self.assertIsNone(read_snippet(None, -1, "TM010"))

    def test_decoded_spool_crosses_event_boundaries(self):
        raw = np.arange(120, dtype=np.int16).reshape(6, 20)
        stream = [(0, 0, raw[:, :10]), (0, 10, raw[:, 10:])]
        profile = dict(spool_write_s=0., spool_fetch_s=0.)
        with tempfile.TemporaryFile() as spool:
            self.assertEqual(len(list(spool_blocks(stream, spool, profile))), 2)
            batches = list(snippets_from_spool(spool, [(0, 8, 12), (0, 15, 18)], profile))
        np.testing.assert_array_equal(np.concatenate(batches, axis=1),
                                      raw[:, [8, 9, 10, 11, 15, 16, 17]])


if __name__ == "__main__":
    unittest.main()

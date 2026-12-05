"""Cross-check compact catalog ordering against the original implementation."""
import tempfile
import unittest

import numpy as np

from iq_threshold_coincidences import threshold_coincidences
from iq_v32_catalog import EPISODE, MATCHED, Rows, association, retained_intervals, threshold_association
from reconstruct_iq_v32 import RETENTION, WAVEFORM_POLICIES, associations, snippets


class CatalogRegression(unittest.TestCase):
    def test_exact_row_order_parent_links_and_retention(self):
        random = np.random.default_rng(42)
        bounds = {0: (0, 100), 1: (100, 200), 2: (200, 300)}
        episodes = []
        matched = []
        for mode in range(3):
            for segment in (0, 2):
                start, stop = bounds[segment]
                for i in range(start, stop-4, 5):
                    peak = i + int(random.integers(1, 4))
                    if random.integers(2):
                        episodes.append((segment, mode, 5, i+1, i+4, peak, 6.))
                    episodes.append((segment, mode, 3, i, i+4, peak, 6.))
                matched.append((segment, mode, start+3, 10., 1., 0., 0., .2))
                matched.append((segment, mode, start+73, 10., 1., 0., 0., .2))
        with tempfile.TemporaryDirectory() as scratch:
            e, m = Rows(scratch, EPISODE), Rows(scratch, MATCHED)
            self.addCleanup(e.close)
            self.addCleanup(m.close)
            e.extend(episodes)
            m.extend(matched)
            old_tag, old_coinc, old_bg, old_cross = associations(episodes, matched, 2, bounds, 1_000_000)
            tag, coinc, bg, cross = association(scratch, e, m, bounds, 1_000_000, 2)
            self.addCleanup(coinc.close)
            self.addCleanup(cross.close)
            self.assertEqual(list(map(tuple, tag)), old_tag)
            self.assertEqual(list(coinc), old_coinc)
            self.assertEqual(bg, old_bg)
            self.assertEqual(list(cross), old_cross)
            expected = threshold_coincidences(episodes, bounds, 1_000_000)
            parents, pairs, clusters, shifts = threshold_association(scratch, e, bounds, 1_000_000)
            self.addCleanup(pairs.close)
            self.addCleanup(clusters.close)
            np.testing.assert_array_equal(parents, expected[0])
            self.assertEqual(list(pairs), expected[1])
            self.assertEqual(list(clusters), expected[2])
            self.assertEqual(shifts, expected[3])
            for retention in (RETENTION, WAVEFORM_POLICIES["COMPACT"], ("all-threshold",), ()):
                intervals, refs = retained_intervals(scratch, e, m, bounds, 1, 2, retention, tag, coinc)
                self.addCleanup(intervals.close)
                old_intervals, old_refs = snippets(episodes, matched, bounds, 1, 2, retention, old_tag, old_coinc)
                self.assertEqual(list(intervals), old_intervals)
                self.assertEqual([x.tolist() for x in refs], old_refs)

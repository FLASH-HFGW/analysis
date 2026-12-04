"""Regression coverage for retained intervals crossing MIDAS block boundaries."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "examples"))
from validate_iq_v32_retention import CHANNELS, check_midas


class WaveformAuditTest(unittest.TestCase):
    def test_reads_only_the_slice_independently_covered_by_each_block(self):
        raw = np.arange(48, dtype=np.int16).reshape(6, 8)
        words = np.column_stack((raw[:, 1:6], raw[:, 7:8]))
        waveform = dict(start=np.array([1, 7]), stop=np.array([6, 8]),
                        segment=np.array([0, 0]), adc_offset=np.array([0, 5]))
        calls = []

        class ADC:
            num_entries = 6

            def arrays(self, fields, *, entry_start, entry_stop, library, array_cache):
                calls.append((entry_start, entry_stop))
                return {k: words[i, entry_start:entry_stop] for i, k in enumerate(fields)}

        class Metadata:
            attrs = {}

        root = {"metadata": Metadata(), "timing/digitizer_events": []}
        with patch("validate_iq_v32_retention.blocks", return_value=[
                (0, 0, raw[:, :4]), (0, 4, raw[:, 4:])]):
            self.assertEqual(check_midas(None, root, ADC(), waveform), 6)
        self.assertEqual(calls, [(0, 3), (3, 6)])

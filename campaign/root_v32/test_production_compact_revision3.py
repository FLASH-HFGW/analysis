import sys
import unittest
from pathlib import Path

import numpy as np
import tempfile
import uproot

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "campaign" / "root_v32"))
from project_production_compact import (  # noqa: E402
    complete_random_selection, scan_snippet_refs, select_snippet_payload,
    select_random_payload, write_array_tree, write_selected_snippets,
    NATIVE_ANOMALIES,
)


class Tree:
    def __init__(self, arrays):
        self._arrays = arrays
        self.num_entries = len(next(iter(arrays.values())))

    def iterate(self, fields=None, library="np", step_size=None):
        yield {key: self._arrays[key] for key in (fields or self._arrays)}


class Source(dict):
    pass


class ProductionCompactRevision3Tests(unittest.TestCase):
    def test_mandatory_matched_and_high_threshold_refs_are_retained(self):
        source = Source({
            "BurstV32/snippets": Tree({"x": np.zeros(5, dtype=np.int8)}),
            "BurstV32/threshold": Tree({
                "rms_multiple": np.array([3, 5, 7, 3], dtype=np.int8),
                "snippet": np.array([0, 1, 2, 3], dtype=np.int64),
            }),
            "BurstV32/matched": Tree({"snippet": np.array([3, 4], dtype=np.int64)}),
        })
        refs = scan_snippet_refs(source)
        self.assertEqual(refs["counts"], {3: 2, 5: 1, 7: 1})
        self.assertEqual(refs["matched_refs"], 2)
        np.testing.assert_array_equal(np.flatnonzero(refs["keep"]), [1, 2, 3, 4])
        self.assertEqual(refs["shared_3sigma"], 1)

    def test_random_selection_excludes_partial_second(self):
        timing = np.array([(0, 0, 10_000_000)],
                          dtype=[("segment", "i8"), ("received_index", "i8"), ("samples", "i8")])
        catalog = {"segment": np.zeros(3, dtype=np.int64),
                   "start": np.array([1, 5_000_001, 10_000_001]),
                   "stop": np.array([5_001, 5_005_001, 10_005_001])}
        keep, bases, complete = complete_random_selection(timing, catalog, 5_000_000)
        np.testing.assert_array_equal(keep, [True, True, False])
        self.assertEqual(bases, {0: 0})
        self.assertEqual(complete, {0: 2})

    def test_random_selection_rejects_internal_gap(self):
        timing = np.array([(0, 0, 10), (0, 20, 10)],
                          dtype=[("segment", "i8"), ("received_index", "i8"), ("samples", "i8")])
        catalog = {"segment": np.array([0]), "start": np.array([1]), "stop": np.array([5001])}
        with self.assertRaisesRegex(ValueError, "acquisition gap"):
            complete_random_selection(timing, catalog, 5_000_000)

    def test_selected_payload_is_bitwise_exact_and_rebased(self):
        snippets = {
            "start": np.array([0, 10, 20], dtype=np.int64),
            "stop": np.array([10, 20, 25], dtype=np.int64),
            "adc_offset": np.array([0, 10, 20], dtype=np.int64),
        }
        adc = np.arange(25 * 6, dtype=np.int16).reshape(25, 6)
        out, payload = select_snippet_payload(snippets, adc, np.array([True, False, True]))
        np.testing.assert_array_equal(out["adc_offset"], [0, 10])
        np.testing.assert_array_equal(payload, np.concatenate((adc[:10], adc[20:25])))
        self.assertEqual(payload.dtype, np.dtype("int16"))

    def test_selected_payload_rejects_dangling_reference(self):
        snippets = {"start": np.array([0]), "stop": np.array([4]),
                    "adc_offset": np.array([3], dtype=np.int64)}
        with self.assertRaisesRegex(ValueError, "out of bounds"):
            select_snippet_payload(snippets, np.zeros((5, 6), dtype=np.int16), np.array([True]))

    def test_actual_root_writer_preserves_selected_adc_and_dtypes(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "source.root"
            output_path = Path(directory) / "output.root"
            snippets = {
                "segment": np.zeros(3, dtype=np.int64),
                "start": np.array([0, 10, 20], dtype=np.int64),
                "stop": np.array([10, 20, 25], dtype=np.int64),
                "adc_offset": np.array([0, 10, 20], dtype=np.int64),
            }
            adc = np.arange(25 * 6, dtype=np.int16).reshape(25, 6)
            with uproot.recreate(source_path) as root:
                burst = root.mkdir("BurstV32")
                st = burst.mktree("snippets", {k: v.dtype for k, v in snippets.items()})
                st.extend(snippets)
                at = burst.mktree("adc", {f"ch{i}": np.dtype("i2") for i in range(6)})
                at.extend({f"ch{i}": adc[:, i] for i in range(6)})
            with uproot.open(source_path) as source, uproot.recreate(output_path) as output:
                dirs = {"BurstV32": output.mkdir("BurstV32")}
                self.assertEqual(write_selected_snippets(source, dirs, np.array([True, False, True])), (2, 15))
            with uproot.open(output_path) as root:
                self.assertEqual(root["BurstV32/snippets"].num_entries, 2)
                self.assertEqual(root["BurstV32/adc"].num_entries, 15)
                self.assertEqual(root["BurstV32/adc/ch0"].interpretation.numpy_dtype, np.dtype("i2"))
                got = root["BurstV32/adc"].arrays(library="np")
                np.testing.assert_array_equal(got["ch0"], np.r_[adc[:10, 0], adc[20:, 0]])

    def test_random_payload_uses_catalog_ordinals_across_chunks_and_channels(self):
        interval = 5_000
        rows = 4_100
        catalog = {
            "start": np.arange(rows, dtype=np.int64) * interval,
            "stop": (np.arange(rows, dtype=np.int64) + 1) * interval,
            # Native Revision 3 source contract: historical field is zero.
            "adc_offset": np.zeros(rows, dtype=np.int64),
        }
        adc = np.empty((rows * interval, 6), dtype=np.int16)
        for row in range(rows):
            begin = row * interval
            values = np.arange(begin, begin + interval, dtype=np.int64)[:, None]
            adc[begin:begin + interval] = (values * 7 + np.arange(6))
        keep = np.zeros(rows, dtype=bool)
        keep[[0, 1, 2047, 2048, 4099]] = True
        expected = np.concatenate([adc[row * interval:(row + 1) * interval]
                                   for row in np.flatnonzero(keep)])
        actual = select_random_payload(catalog, adc, keep)
        np.testing.assert_array_equal(actual, expected)
        self.assertEqual(actual.dtype, np.dtype("int16"))

    def test_random_payload_round_trips_fixed_shape_root_branch(self):
        interval = 5_000
        rows = 5
        catalog = {
            "start": np.arange(rows, dtype=np.int64) * interval,
            "stop": (np.arange(rows, dtype=np.int64) + 1) * interval,
            "adc_offset": np.zeros(rows, dtype=np.int64),
        }
        adc = np.empty((rows * interval, 6), dtype=np.int16)
        for row in range(rows):
            begin = row * interval
            adc[begin:begin + interval] = (
                np.arange(begin, begin + interval, dtype=np.int64)[:, None] * 11
                + np.arange(6))
        keep = np.array([True, False, True, False, True])
        selected = select_random_payload(catalog, adc, keep)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "random.root"
            with uproot.recreate(path) as root:
                write_array_tree(root, "random_noise_adc", "value", selected)
            with uproot.open(path) as root:
                got = root["random_noise_adc"].arrays(library="np")["value"]
                np.testing.assert_array_equal(got, selected)
                self.assertEqual(got.shape, (3 * interval, 6))
                self.assertEqual(got.dtype, np.dtype("int16"))

    def test_stage2_excludes_all_native_anomaly_catalogs(self):
        self.assertEqual(NATIVE_ANOMALIES, {
            "TM010/Anomalies/episodes", "TM011/Anomalies/episodes",
            "TM012/Anomalies/episodes",
            "TM010/Anomalies/population", "TM011/Anomalies/population",
            "TM012/Anomalies/population",
        })


if __name__ == "__main__":
    unittest.main()

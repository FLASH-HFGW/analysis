import json
import os
import sys
import unittest
from pathlib import Path

import numpy as np

repo = Path(os.environ["R3_REPO_ROOT"])
sys.path.insert(0, str(repo / "examples"))
sys.path.insert(0, str(repo / "campaign" / "root_v32"))

from reconstruct_iq_v32_single import _r3_inventory_contract, _validate_r3_spectra
from validate_revision3 import validate_filter_diagnostics, validate_psd
from validate_production_compact import (
    NATIVE_ANOMALIES, expected, expected_adc, expected_parents,
    expected_output_objects, expected_snippets,
)
from root_v32_config import validate as validate_config
from analyze_midas_iq_v3 import native_anomaly_enabled
from iq_products import require_native_anomalies


class Dataset:
    def __init__(self, value, attrs=None):
        self.value = np.asarray(value)
        self.attrs = attrs or {}
    def __getitem__(self, selection):
        return self.value[selection]
    def array(self, library="np"):
        return self.value
    def arrays(self, library="np"):
        return {"value": self.value}


class LogicalRoot:
    def __init__(self, objects):
        self.objects = objects
    def __getitem__(self, key):
        return self.objects[key]


class Tree:
    def __init__(self, values):
        self.values = values
    def arrays(self, library="np"):
        return self.values


class ArrayTree:
    def __init__(self, values):
        self.values = {key: np.asarray(value) for key, value in values.items()}
        self.num_entries = len(next(iter(self.values.values())))
        self.name = "array"

    def iterate(self, fields=None, library="np", step_size=None):
        fields = fields or tuple(self.values)
        step = step_size or self.num_entries
        for start in range(0, self.num_entries, step):
            stop = min(start + step, self.num_entries)
            yield {key: self.values[key][start:stop] for key in fields}

    def arrays(self, entry_start=0, entry_stop=None, library="np"):
        stop = self.num_entries if entry_stop is None else entry_stop
        return {key: value[entry_start:stop] for key, value in self.values.items()}


class Root:
    def __init__(self, objects, names):
        self.objects = objects
        self.names = set(names)
    def __getitem__(self, key):
        return self.objects[key]
    def classnames(self, cycle=False):
        return {name: "TTree" for name in self.names}


def spectrum_pair():
    old = np.arange(50, dtype=np.float64) + 1
    old_edges = np.arange(51, dtype=np.float64) * (5_000_000.0 / 50)
    new = old.reshape(5, 10).mean(axis=1).astype("<f4")
    return LogicalRoot({
        "metadata": Dataset([], {"fs_hz": 5_000_000.0}),
        "spectra": Dataset([], {"frequency_spacing_hz": 1.0}),
        "spectra/window_bin_edges_hz": Dataset(np.arange(51, dtype=float) * (5_000_000.0 / 50)),
        "spectra/window_bin_width_hz": Dataset(np.ones(50)),
        **{f"spectra/{m}/mean_psd": Dataset(old, {"unit": "V^2/Hz"}) for m in ("TM010", "TM011", "TM012")},
    }), LogicalRoot({
        "metadata": Dataset([], {"fs_hz": 5_000_000.0}),
        "spectra": Dataset([], {"frequency_spacing_hz": 1.0}),
        "spectra/window_bin_edges_hz": Dataset(np.arange(51, dtype=float)[::10] * (5_000_000.0 / 50)),
        "spectra/window_bin_width_hz": Dataset(np.full(5, 10.0)),
        **{f"spectra/{m}/mean_psd": Dataset(new, {"unit": "V^2/Hz"}) for m in ("TM010", "TM011", "TM012")},
    })


def validator_root(psd_value=1.0, names=None):
    modes = ("TM010", "TM011", "TM012")
    pairs = {m: [2*i, 2*i+1] for i, m in enumerate(modes)}
    schema = {"channel_pairs": pairs}
    resolved = {"derived": {"sample_rate_hz": 100.0},
                "spectra": {"mean_bin_hz": 10, "mean_windows_seconds": 1,
                             "storage_dtype": "float32"},
                "matched_filter": {"template_decay_multiples": 8,
                                    "psd_floor_relative_to_median": 1e-4,
                                    "welch_nfft": 8192,
                                    "decay_times_s": {m: 1e-6 for m in modes}}}
    schema["spectral_psd"] = {
        "kind": "mean_incoherent_bilateral_psd", "unit": "V^2/Hz",
        "input_grid_hz": 1.0, "bin_width_hz": 10.0,
        "complete_windows": 1, "samples_used": 100,
        "samples_per_window": 100, "frequency_first_hz": -50.0,
        "frequency_last_hz": 40.0, "bin_count": 10,
        "normalization": {"fft": "complex FFT divided by input window sample count",
                           "power": "absolute square before incoherent window mean",
                           "rebin": "width-weighted mean of input PSD densities",
                           "accumulation_dtype": "float64", "storage_dtype": "float32"}}
    objects = {
        "revision3/adc_covariance_v2": Dataset(np.diag([50.]*6)),
        "revision3/adc_mean_v": Dataset(np.zeros(6)),
    }
    for mode in modes:
        objects[f"{mode}/Spectra/mean_psd"] = Tree({"value": np.full(10, psd_value, dtype="<f4")})
    names = names or {f"BurstV32/noise/0/{m}/{leaf}" for m in modes for leaf in ("psd", "kernel", "model")}
    for mode in modes:
        objects[f"BurstV32/noise/0/{mode}/psd"] = Tree({"v2_per_hz": np.ones(4, dtype="<f4")})
        objects[f"BurstV32/noise/0/{mode}/kernel"] = Tree({"real": np.ones(3, dtype="<f4"), "imag": np.zeros(3, dtype="<f4")})
        objects[f"BurstV32/noise/0/{mode}/model"] = json.dumps({"center_hz": 1, "decay_s": 1e-6,
            "training_start": 0, "training_samples": 4, "psd_floor": 1e-9,
            "sigma_v": 1e-3, "radius": 1, "kind": "test",
            "template_decay_multiples": 8, "psd_floor_relative_to_median": 1e-4,
            "welch_nfft": 8192})
    return Root(objects, names), schema, resolved


class CompactValidatorContractTest(unittest.TestCase):
    def test_remaps_references_and_compares_all_adc_channels_exactly(self):
        snippets = ArrayTree({
            "segment": np.array([0, 0, 0], dtype=np.int64),
            "start": np.array([0, 100, 200], dtype=np.int64),
            "stop": np.array([4, 104, 204], dtype=np.int64),
            "adc_offset": np.array([0, 4, 8], dtype=np.int64),
        })
        adc_values = np.arange(12 * 6, dtype=np.int16).reshape(12, 6)
        source = {
            "BurstV32/snippets": snippets,
            "BurstV32/adc": ArrayTree({f"ch{i}": adc_values[:, i] for i in range(6)}),
        }
        mapping = np.array([-1, 0, 1], dtype=np.int64)

        snippet_rows = list(expected_snippets(source, mapping))
        self.assertEqual(len(snippet_rows), 1)
        np.testing.assert_array_equal(snippet_rows[0]["start"], [100, 200])
        np.testing.assert_array_equal(snippet_rows[0]["adc_offset"], [0, 4])

        adc_rows = list(expected_adc(source, mapping))
        self.assertEqual(len(adc_rows), 1)
        for channel in range(6):
            np.testing.assert_array_equal(
                adc_rows[0][f"ch{channel}"], adc_values[4:12, channel]
            )

        matched = ArrayTree({"snippet": np.array([1, 2], dtype=np.int64)})
        remapped = list(expected(matched, mappings=(("snippet", mapping),)))
        np.testing.assert_array_equal(remapped[0]["snippet"], [0, 1])

    def test_stage2_inventory_excludes_all_native_anomalies(self):
        source = set(NATIVE_ANOMALIES) | {"BurstV32/threshold"}
        output = (source - NATIVE_ANOMALIES) | {
            "BurstV32/3rms_aggregate", "BurstV32/policy"
        }
        self.assertEqual(expected_output_objects(source, output), output)
        with self.assertRaisesRegex(ValueError, "excluded native anomaly"):
            expected_output_objects(source, output | {"TM010/Anomalies/population"})
        with self.assertRaisesRegex(ValueError, "excluded native anomaly"):
            expected_output_objects(source, output | {"TM010/Anomalies/episodes"})

    def test_stage2_accepts_future_source_without_native_anomalies(self):
        source = {"BurstV32/threshold", "native/statistics"}
        output = source | {"BurstV32/3rms_aggregate", "BurstV32/policy"}
        self.assertEqual(expected_output_objects(source, output), output)

    def test_stage2_configuration_disables_native_anomalies_and_historical_default_is_enabled(self):
        config = json.loads((repo / "config" / "root_v32_production.json").read_text())
        validate_config(config)
        self.assertIs(config["processing"]["native_anomalies"], False)
        self.assertFalse(native_anomaly_enabled(type("Args", (), {"native_anomalies": False})()))
        self.assertTrue(native_anomaly_enabled(type("Args", (), {})()))
        with self.assertRaises(ValueError):
            native_anomaly_enabled(type("Args", (), {"native_anomalies": 0})())

    def test_stage2_reader_reports_incompatibility_instead_of_fabricating_counts(self):
        with self.assertRaisesRegex(ValueError, "catalogs are absent"):
            require_native_anomalies({})


    def test_revision4_parent_references_are_remapped_and_validated(self):
        source = {
            "BurstV32/threshold": ArrayTree({
                "mode": np.array([0, 0, 1], dtype=np.int8),
                "segment": np.array([2, 2, 3], dtype=np.int64),
                "rms_multiple": np.array([3, 5, 3], dtype=np.int8),
            }),
            "BurstV32/threshold_parents": ArrayTree({
                "candidate": np.array([1, 2], dtype=np.int64),
                "parent_3rms": np.array([0, 2], dtype=np.int64),
            }),
        }
        keep = np.array([True, True, True])
        episode_map = np.array([4, 5, 6], dtype=np.int64)
        rows = list(expected_parents(source, keep, episode_map,
                                     preserve_parent_refs=True))
        np.testing.assert_array_equal(rows[0]["candidate"], [5, 6])
        np.testing.assert_array_equal(rows[0]["parent_3rms"], [4, 6])

        invalid = dict(source)
        invalid["BurstV32/threshold_parents"] = ArrayTree({
            "candidate": np.array([1], dtype=np.int64),
            "parent_3rms": np.array([1], dtype=np.int64),
        })
        with self.assertRaisesRegex(ValueError, "not a 3-RMS"):
            list(expected_parents(invalid, keep, episode_map,
                                  preserve_parent_refs=True))


class Revision3ContractTest(unittest.TestCase):
    def test_correct_10hz_transformation_is_accepted(self):
        reference, current = spectrum_pair()
        _validate_r3_spectra(reference, current, 10.0)

    def test_spectral_modification_is_rejected(self):
        reference, current = spectrum_pair()
        current["spectra/TM011/mean_psd"].value[0] *= 2
        with self.assertRaises((ValueError, AssertionError)):
            _validate_r3_spectra(reference, current, 10.0)

    def test_missing_native_and_unexpected_datasets_are_rejected(self):
        reference = {"metadata/x", "spectra/TM010/mean_psd", "short_psd/TM010/hann"}
        allowed = {"metadata/x", "spectra/TM010/mean_psd"}
        self.assertEqual(_r3_inventory_contract(reference, allowed), ["metadata/x"])
        with self.assertRaises(ValueError):
            _r3_inventory_contract(reference, set())
        with self.assertRaises(ValueError):
            _r3_inventory_contract(reference, allowed | {"metadata/unexpected"})

    def test_schema_and_normalization_are_checked_numerically(self):
        root, schema, resolved = validator_root()
        validate_psd(root, schema, resolved)
        validate_filter_diagnostics(root, resolved)
        bad = validator_root(psd_value=2.0)
        with self.assertRaises(ValueError):
            validate_psd(*bad)
        schema["spectral_psd"]["normalization"] = {}
        with self.assertRaises(ValueError):
            validate_psd(root, schema, resolved)

    def test_missing_filter_parameter_is_rejected_by_config_validation(self):
        import json
        config = json.loads((repo / "config" / "root_v32_production.json").read_text())
        del config["matched_filter"]["welch_nfft"]
        with self.assertRaises((KeyError, ValueError)):
            validate_config(config)

    def test_missing_filter_diagnostic_is_rejected(self):
        root, _, resolved = validator_root()
        validate_filter_diagnostics(root, resolved)
        names = set(root.names)
        names.remove("BurstV32/noise/0/TM012/kernel")
        with self.assertRaises(ValueError):
            validate_filter_diagnostics(Root(root.objects, names), resolved)

    def test_revision3_namespace_is_top_level_and_required_object_is_checked(self):
        root, schema, resolved = validator_root()
        validate_psd(root, schema, resolved)
        self.assertIn("revision3/adc_covariance_v2", root.objects)
        objects = dict(root.objects)
        del objects["revision3/adc_covariance_v2"]
        with self.assertRaises(KeyError):
            validate_psd(Root(objects, root.names), schema, resolved)


if __name__ == "__main__":
    unittest.main()

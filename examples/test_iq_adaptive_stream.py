import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

import numpy as np
import h5py

from iq_compact_spectra import CompactSpectra

from iq_adaptive_stream import AdaptiveStreamer, SelectedADCStore
from root_v32_revision3 import Revision3Accumulator
from unittest.mock import patch
from types import SimpleNamespace


class AdaptiveStreamTest(unittest.TestCase):
    def test_selected_store_rollover_preserves_exact_intervals_and_invariant(self):
        # Three pending requests exercise a rollover, adjacent-block spans, and
        # a request that remains pending until the next contiguous block.
        with tempfile.TemporaryDirectory() as d:
            store = SelectedADCStore(Path(d) / "adc.bin", holdback=128, ring_limit=4096)
            reference = (np.arange(6 * 8192, dtype=np.int64).reshape(6, 8192) * 3
                         + np.arange(6, dtype=np.int64)[:, None] * 10000 - 15000).astype(np.int16)
            store.feed(0, 0, reference[:, :2048])
            store.request(0, 1900, 2300)
            store.feed(0, 2048, reference[:, 2048:4096])
            store.request(0, 4050, 4300)
            store.request(0, 6000, 6300)
            store.feed(0, 4096, reference[:, 4096:6144])
            self.assertEqual(store.ring_start + store.ring.shape[1], store.end)
            store.feed(0, 6144, reference[:, 6144:8192])
            self.assertEqual(store.ring_start + store.ring.shape[1], store.end)
            got = list(store.fetch([(0, 1900, 2300), (0, 4050, 4300), (0, 6000, 6300)]))
            for actual, (_, lo, hi) in zip(got, ((0, 1900, 2300), (0, 4050, 4300), (0, 6000, 6300))):
                np.testing.assert_array_equal(actual, reference[:, lo:hi])
            store.close()

    def test_selected_store_rejects_pending_interval_before_eviction(self):
        with tempfile.TemporaryDirectory() as d:
            store = SelectedADCStore(Path(d) / "adc.bin", holdback=1, ring_limit=4096)
            words = np.arange(6 * 8192, dtype=np.int16).reshape(6, 8192)
            store.feed(0, 0, words[:, :4096])
            store.request(0, 100, 9000)
            store.feed(0, 4096, words[:, 4096:8192])
            with self.assertRaisesRegex(ValueError, "would be evicted") as raised:
                store.trim()
            message = str(raised.exception)
            for field in ("segment=0", "requested=[100,9000)", "available=[0,8192)",
                          "callback_block_samples=4096", "pending_requests=1"):
                self.assertIn(field, message)
            store.close()

    def test_adaptive_consume_production_block_boundaries_preserves_overlap(self):
        block = 1 << 20
        fs = 5_000_000.0
        config = {"matched_filter": {"decay_times_s": {m: 8e-7 for m in ("TM010", "TM011", "TM012")},
                                      "local_max_radius_s": 8e-6}}
        args = Namespace(welch_nfft=64, template_decay_multiples=2, psd_floor_relative_to_median=1e-4,
                         post_us=24, pre_us=16, dead_us=8, trigger=6, coincidence_us=2)
        with tempfile.TemporaryDirectory() as d:
            stream = AdaptiveStreamer(Path(d), config, args)
            stream.configure({m: (2*i, 2*i+1) for i, m in enumerate(("TM010", "TM011", "TM012"))},
                             np.full(6, 1e-3), fs,
                             {"modes": {m: {"center_digital_IQ_hz": 1_000.} for m in ("TM010", "TM011", "TM012")}})
            self.assertEqual(stream.store.ring_limit, block)
            reference = (np.arange(6 * (4 * block), dtype=np.int64).reshape(6, 4 * block) * 3
                         + np.arange(6, dtype=np.int64)[:, None] * 10000 - 15000).astype(np.int16)
            intervals = []

            def inject(segment, start, words, unused):
                peak = start + (len(words[0]) - 1 if start == 0 else 1)
                pre = round(args.pre_us * 1e-6 * fs)
                post = round(args.post_us * 1e-6 * fs)
                interval = (segment, peak - pre, peak + post + 1)
                intervals.append(interval)
                stream._requests_for_peaks(segment, [peak])

            stream.filters = {"TM010": object()}
            stream._process = inject
            stream.consume(0, 0, reference[:, :block])
            stream.consume(0, block, reference[:, block:2 * block])
            stream.consume(1, 0, reference[:, 2 * block:3 * block])
            stream.consume(1, block, reference[:, 3 * block:])
            self.assertEqual(stream.store.ring_start + stream.store.ring.shape[1], stream.store.end)
            self.assertEqual(len(intervals), 4)
            for actual, (segment, lo, hi) in zip(stream.store.fetch(intervals), intervals):
                source = reference[:, lo:hi] if segment == 0 else reference[:, 2 * block + lo:2 * block + hi]
                np.testing.assert_array_equal(actual, source)
            stream.store.close()

    def test_selected_store_exact_six_channel_interval(self):
        with tempfile.TemporaryDirectory() as d:
            store = SelectedADCStore(Path(d) / "adc.bin", holdback=4, ring_limit=32)
            words = np.arange(6 * 40, dtype=np.int16).reshape(6, 40)
            store.feed(0, 0, words[:, :20])
            store.request(0, 5, 15)
            store.feed(0, 20, words[:, 20:])
            got = list(store.fetch([(0, 5, 15)]))[0]
            np.testing.assert_array_equal(got, words[:, 5:15])
            store.close()

    def test_final_psd_products_have_10hz_and_305hz_power_conservation(self):
        with tempfile.TemporaryDirectory() as d:
            with h5py.File(Path(d) / "spectra.h5", "w") as h5:
                group = h5.create_group("spectra")
                args = Namespace(compression=None, bin_hz=10, max_psd=False, band=[], band_product="psd", revision3=True)
                spectra = CompactSpectra(group, 5_000_000, ("TM010", "TM011", "TM012"), args)
                rng = np.random.default_rng(8)
                for _ in range(2):
                    for mode in ("TM010", "TM011", "TM012"):
                        power = rng.random(5_000_000).astype(np.float32)
                        spectra.write(mode, np.zeros(5_000_000, np.complex64), power)
                spectra.finish(2)
                ten = group["TM010/mean_psd"][:]
                wide = group["TM010/mean_psd_305hz"][:]
                self.assertEqual(len(ten), 500_000)
                self.assertEqual(len(wide), 16_384)
                self.assertTrue(np.all(np.isfinite(wide)))
                self.assertAlmostEqual(float(np.sum(ten, dtype=np.float64) * 10),
                                       float(np.sum(wide, dtype=np.float64) * (5_000_000 / 16_384)), delta=1e-2)

    def test_revision4_spectra_archive_only_native_one_hz_product(self):
        with tempfile.TemporaryDirectory() as d:
            with h5py.File(Path(d) / "spectra.h5", "w") as h5:
                group = h5.create_group("spectra")
                args = Namespace(compression=None, bin_hz=1, max_psd=False, band=[],
                                 band_product="psd", revision3=True, revision4=True)
                spectra = CompactSpectra(group, 64, ("TM010", "TM011", "TM012"), args)
                rng = np.random.default_rng(42)
                for mode in ("TM010", "TM011", "TM012"):
                    spectra.write(mode, np.zeros(64, np.complex64), rng.random(64))
                spectra.finish(1)
                self.assertEqual(group["TM010/mean_psd"].shape, (64,))
                self.assertNotIn("mean_psd_305hz", group["TM010"])
                self.assertNotIn("window_psd", group["TM010"])
                self.assertEqual(group["TM010/mean_psd"].attrs["frequency_spacing_hz"], 1.0)

    def test_adaptive_consumer_is_bounded_and_writes_catalogs(self):
        config = {"matched_filter": {"decay_times_s": {m: 8e-7 for m in ("TM010", "TM011", "TM012")},
                                      "local_max_radius_s": 8e-6}}
        args = Namespace(welch_nfft=64, template_decay_multiples=2, psd_floor_relative_to_median=1e-4,
                         post_us=24, pre_us=16, dead_us=8, trigger=6, coincidence_us=2)
        with tempfile.TemporaryDirectory() as d:
            stream = AdaptiveStreamer(Path(d), config, args)
            coordinates = {"modes": {m: {"center_digital_IQ_hz": 1000.} for m in ("TM010", "TM011", "TM012")}}
            stream.configure({m: (2*i, 2*i+1) for i,m in enumerate(("TM010", "TM011", "TM012"))},
                             np.full(6, 1e-3), 100_000., coordinates)
            rng = np.random.default_rng(4)
            words = rng.integers(-100, 100, size=(6, 1400), dtype=np.int16)
            stream.consume(0, 0, words[:, :700])
            stream.consume(0, 700, words[:, 700:])
            threshold, matched, diagnostic, store, scale = stream.finish()
            self.assertEqual(len(diagnostic), 3)
            self.assertTrue(store.offset >= 0)
            store.close()

    def test_baseline_configures_streamer_before_multiple_adc_callbacks(self):
        from reconstruct_iq_v32_single import baseline

        class Bank:
            def __init__(self, data):
                self.data, self.type = data, 5

        def make_event(serial, words):
            banks = {f"SPE{i}": Bank(words[i]) for i in range(6)}
            banks["SPGP"] = SimpleNamespace(data=np.empty(0, np.uint32), type=6)
            header = SimpleNamespace(
                serial_number=serial, timestamp=1000 + serial, event_id=1,
                is_midas_internal_event=lambda: False,
                is_eor_event=lambda: False)
            return SimpleNamespace(header=header, banks=banks)

        odb = {
            "Equipment": {
                "NetBox": {"Settings": {
                    "Sampling_rate_MS": 64e-6,
                    "Channel_range_mV": [2000] * 6,
                    "IQ_channel_pairs": {
                        "TM010": [0, 1], "TM011": [2, 3], "TM012": [4, 5]}}},
                "LocalOscill": {"Variables": {
                    "freq RS": 1.0e6, "freq Teled Ch1": 1.0e6,
                    "freq Teled Ch2": 2.0e6}},
                "VNA": {"vnaCalib": {
                    "freq_mode1": 1.000001e6, "freq_mode2": 2.000002e6,
                    "freq_mode3": 3.000003e6}}},
            "Runinfo": {"Run number": 1}}

        class Reader:
            def __init__(self, events):
                self.events = events
            def __enter__(self):
                return self
            def __exit__(self, *unused):
                return False
            def __iter__(self):
                return iter(self.events)
            def get_bor_odb_dump(self):
                return SimpleNamespace(data=odb)

        args = Namespace(
            split_pairs={"TM010": [0, 1], "TM011": [2, 3], "TM012": [4, 5]},
            revision3_bin_hz=1, revision4=True, max_events=2, software_commit="test-commit",
            raw_url="", pre_us=16, post_us=24, dead_us=8, trigger=6,
            coincidence_us=2, template_decay_multiples=2, welch_nfft=32,
            psd_floor_relative_to_median=1e-4)
        config = {"matched_filter": {
            "decay_times_s": {m: 1e-6 for m in ("TM010", "TM011", "TM012")},
            "local_max_radius_s": 8e-6}}
        words = np.arange(6 * 64, dtype=np.int16).reshape(6, 64)
        events = [make_event(1, words), make_event(2, words + 1)]

        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / "input.mid"
            source.write_bytes(b"synthetic")
            hdf = Path(d) / "baseline.h5"
            stream = AdaptiveStreamer(Path(d) / "adaptive", config, args)
            calls = []
            accumulators = []

            def on_adc_config(pairs, scale, fs, coordinates):
                calls.append((pairs, np.asarray(scale).copy(), fs, coordinates))
                stream.configure(pairs, scale, fs, coordinates)
                accumulators.append(Revision3Accumulator({
                    "fs_hz": fs, "pairs_json": __import__("json").dumps(pairs),
                    "bor_settings_json": __import__("json").dumps({
                        "Channel_range_mV": [2000] * 6})}, config, 1))

            delivered = []
            def on_adc(segment, start, channels):
                delivered.append((segment, start, len(channels[0])))
                stream.consume(segment, start, channels)
                self.assertEqual(len(accumulators), 1)
                accumulators[0].feed(segment, start, channels)

            with patch("midas.file_reader.MidasFile",
                       lambda *unused, **kwargs: Reader(events)):
                baseline(source, hdf, args, on_adc, None,
                         on_adc_config=on_adc_config)

            self.assertEqual(len(calls), 1)
            self.assertEqual(len(delivered), 2)
            pairs, scale, fs, coordinates = calls[0]
            self.assertEqual(pairs["TM012"], [4, 5])
            np.testing.assert_allclose(scale[:6], np.full(6, 2000 * .002 / 65535))
            self.assertEqual(fs, 64.0)
            self.assertEqual(coordinates["modes"]["TM010"]["I_channel_zero_based"], 0)
            self.assertEqual(stream.training_count, 64)
            threshold, matched, diagnostic, store, scale_out = stream.finish()
            with h5py.File(Path(d) / "baseline.h5", "a") as h5:
                accumulators[0].finish(h5, threshold, matched)
                self.assertEqual(h5["revision3"].attrs["policy"],
                                 "3.2-production-revision4-adaptive-causal-v1")
                self.assertEqual(int(h5["revision3"].attrs["sample_count"]), 128)
            store.close()


if __name__ == "__main__":
    unittest.main()

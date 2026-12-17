"""Bounded adaptive burst consumer for the Revision 3 streaming policy.

The consumer receives the accepted six-channel ADC blocks from the existing
MIDAS decoder. It keeps only a short training window, an adaptive state, and
retained snippet intervals; it never creates a full-acquisition ADC replay or
candidate-adjacent tile spool.
"""
from collections import deque
from pathlib import Path
import tempfile

import numpy as np

from iq_burst_filter import Episodes, ImpulseFilter, MODES
from iq_v32_catalog import EPISODE, MATCHED, EpisodeRows, Rows


class SelectedADCStore:
    """Ordered, merged storage for only requested exact ADC intervals."""
    def __init__(self, path, holdback, ring_limit=1 << 20):
        self.path = Path(path)
        self.file = self.path.open("w+b")
        self.holdback = int(holdback)
        self.ring_limit = max(int(ring_limit), self.holdback * 2 + 4096)
        self.segment = None
        self.ring_start = 0
        self.ring = np.empty((6, 0), dtype=np.int16)
        self.end = 0
        self.requests = []
        self.index = []
        self.offset = 0
        self.callback_block_samples = 0

    def _reset_segment(self, segment):
        if self.segment is not None and segment != self.segment:
            self.flush(force=True)
            self.ring = np.empty((6, 0), dtype=np.int16)
            self.requests.clear()
        self.segment = int(segment)

    def feed(self, segment, start, words):
        self._reset_segment(segment)
        words = np.asarray(words, dtype=np.int16)
        if words.shape[0] != 6:
            raise ValueError("selected ADC store requires six channels")
        if self.ring.size and start != self.ring_start + self.ring.shape[1]:
            self.flush(force=True)
            self.ring = np.empty((6, 0), dtype=np.int16)
        self.callback_block_samples = int(words.shape[1])
        joined = np.concatenate((self.ring, words), axis=1)
        joined_start = int(start) - (joined.shape[1] - words.shape[1])
        self.ring_start = joined_start
        self.ring = joined
        self.end = int(start + words.shape[1])

    def trim(self):
        # Detection registers requests after feed(). Keep the complete joined
        # blocks until those requests have been registered, then flush before
        # evicting any samples from the bounded ring.
        self.flush(force=False)
        trim_start = self.end - min(self.ring_limit, self.ring.shape[1])
        for seg, lo, hi in self.requests:
            if seg == self.segment and lo < trim_start:
                raise ValueError(
                    "adaptive snippet interval would be evicted from bounded ADC ring: "
                    f"segment={seg} requested=[{lo},{hi}) "
                    f"available=[{self.ring_start},{self.ring_start + self.ring.shape[1]}) "
                    f"callback_block_samples={self.callback_block_samples} "
                    f"pending_requests={len(self.requests)}")
        if self.ring.shape[1] > self.ring_limit:
            self.ring = self.ring[:, -self.ring_limit:]
            self.ring_start = self.end - self.ring.shape[1]

    def request(self, segment, start, stop):
        if stop <= start:
            return
        self._reset_segment(segment)
        self.requests.append((int(segment), int(start), int(stop)))

    def flush(self, force=False):
        if not self.requests or self.segment is None:
            return
        requests = sorted(self.requests, key=lambda x: (x[0], x[1], x[2]))
        merged = []
        for seg, lo, hi in requests:
            if merged and merged[-1][0] == seg and merged[-1][2] >= lo:
                merged[-1] = (seg, merged[-1][1], max(merged[-1][2], hi))
            else:
                merged.append((seg, lo, hi))
        cutoff = self.end if force else self.end - self.holdback
        keep = []
        for seg, lo, hi in merged:
            if hi > cutoff:
                keep.append((seg, lo, hi))
                continue
            a, b = lo - self.ring_start, hi - self.ring_start
            if seg != self.segment or a < 0 or b > self.ring.shape[1]:
                raise ValueError(
                    "adaptive snippet interval fell outside bounded ADC ring: "
                    f"segment={seg} requested=[{lo},{hi}) "
                    f"available_segment={self.segment} "
                    f"available=[{self.ring_start},{self.ring_start + self.ring.shape[1]}) "
                    f"callback_block_samples={self.callback_block_samples} "
                    f"pending_requests={len(self.requests)}")
            data = np.ascontiguousarray(self.ring[:, a:b].T)
            self.file.seek(0, 2)
            data.tofile(self.file)
            self.index.append((seg, lo, hi, self.offset))
            self.offset += hi - lo
        self.requests = keep

    def fetch(self, intervals):
        if self.requests:
            self.flush(force=True)
        index = np.asarray(self.index, dtype=np.int64).reshape(-1, 4)
        for segment, lo, hi in intervals:
            segment, lo, hi = int(segment), int(lo), int(hi)
            row = 0
            while row < len(index) and not (index[row, 0] == segment and index[row, 2] > lo):
                row += 1
            chunks = []
            while lo < hi:
                if row == len(index) or index[row, 0] != segment or index[row, 1] > lo:
                    raise ValueError(f"adaptive ADC coverage missing at {segment}:{lo}")
                _, start, stop, offset = index[row]
                end = min(int(stop), hi)
                self.file.seek(int(offset + lo - start) * 12)
                data = np.fromfile(self.file, dtype=np.int16, count=(end - lo) * 6)
                if len(data) != (end - lo) * 6:
                    raise ValueError("truncated adaptive ADC store")
                chunks.append(data)
                lo, row = end, row + 1
            if chunks:
                yield np.concatenate(chunks).reshape(-1, 6).T

    def close(self):
        self.file.close()


class AdaptiveStreamer:
    """Causal adaptive detector and exact retained-snippet writer."""
    def __init__(self, directory, config, args):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.config, self.args = config, args
        self.pairs = None
        self.scale = None
        self.fs = None
        self.store = None
        self.training = {m: [] for m in MODES}
        self.training_words = []
        self.training_start = None
        self.training_count = 0
        self.processed_samples = 0
        self.training_target = int(config.get("processing", {}).get("training_samples", max(2 * int(args.welch_nfft), 2 * max(
            int(np.ceil(args.template_decay_multiples * config["matched_filter"]["decay_times_s"][m] * 5_000_000))
            for m in MODES))))
        self.filters = {}
        self.detectors = {}
        self.diagnostics = {}
        self.stats = {m: [0, 0., 0., 0.] for m in MODES}
        self.recent = [deque() for _ in MODES]
        self.threshold = Rows(self.directory, EPISODE)
        self.matched = Rows(self.directory, MATCHED)
        threshold_cfg = config.get("threshold", {})
        self.rms_multiples = tuple(threshold_cfg["rms_multiples"]) if "rms_multiples" in threshold_cfg else tuple(threshold_cfg.get("catalog_rms_multiples", (3, 5, 7)))
        self.catalog_thresholds = self.rms_multiples
        self.aggregate_thresholds = self.rms_multiples
        self.adaptive_noise_rejection_rms = float(threshold_cfg.get("adaptive_noise_rejection_rms", 3))
        self.strict_exceedance = bool(threshold_cfg.get("strict_exceedance", True))
        if threshold_cfg.get("waveform_retention", "matched_only") != "matched_only":
            raise ValueError("active Revision 5 requires matched_only waveform retention")
        self.mode_sinks = [EpisodeRows(self.directory, i) for i in range(3)]
        self.aggregate_rows = []
        self.raw_requests = 0
        self.policy = "adaptive-causal-v1"

    def configure(self, pairs, scale, fs, coordinates):
        self.pairs = {m: tuple(pairs[m]) for m in MODES}
        self.scale = np.asarray(scale, dtype=float)[:6]
        self.fs = float(fs)
        self.models = {m: [float(coordinates["modes"][m]["center_digital_IQ_hz"]),
                           float(self.config["matched_filter"]["decay_times_s"][m])] for m in MODES}
        radius = max(int(round(self.config["matched_filter"]["local_max_radius_s"] * self.fs)), 1)
        self.store = SelectedADCStore(self.directory / "adaptive_adc.bin", holdback=radius + round(self.args.post_us * 1e-6 * self.fs) + 256, ring_limit=int(self.config.get("processing", {}).get("ring_limit_samples", 1 << 20)))

    def _voltage(self, words, mode):
        ci, cq = self.pairs[mode]
        return (words[ci].astype(np.float32) * np.float32(self.scale[ci])
                - 1j * words[cq].astype(np.float32) * np.float32(self.scale[cq])).astype(np.complex64)

    def _fit(self, segment, start):
        for mode in MODES:
            train = np.concatenate(self.training[mode])[:self.training_target]
            mean = train.mean(dtype=np.complex128)
            centered = train - np.complex64(mean)
            model = ImpulseFilter(centered, self.fs, *self.models[mode],
                                  template_decay_multiples=self.args.template_decay_multiples,
                                  psd_floor_relative_to_median=self.args.psd_floor_relative_to_median,
                                  welch_nfft=self.args.welch_nfft)
            self.filters[mode] = model
            self.detectors[mode] = Episodes(
                float(np.sqrt(np.mean(np.abs(centered) ** 2))),
                thresholds=self.rms_multiples,
                aggregate_thresholds=self.rms_multiples,
                strict_exceedance=self.strict_exceedance)
            self.diagnostics[(int(segment), mode)] = (int(start), len(train), model)
            self.stats[mode] = [len(train), float(centered.real.mean()), float(centered.imag.mean()), float(np.sum(np.abs(centered) ** 2))]
        self.training.clear()

    def _update_state(self, mode, z, clean):
        if not np.any(clean):
            return
        values = z[clean].astype(np.complex128)
        n0, mi, mq, m2 = self.stats[mode]
        n1 = n0 + len(values)
        bi, bq = values.real.mean(), values.imag.mean()
        vi, vq = values.real.var(), values.imag.var()
        old_i, old_q = mi, mq
        mi = (n0 * mi + len(values) * bi) / n1
        mq = (n0 * mq + len(values) * bq) / n1
        m2 += len(values) * (vi + vq) + n0 * len(values) / n1 * ((bi-old_i)**2 + (bq-old_q)**2)
        self.stats[mode] = [n1, mi, mq, m2]
        self.detectors[mode].rms = float(np.sqrt(max(m2 / n1, np.finfo(float).tiny)))

    def _requests_for_peaks(self, segment, peaks):
        pre = round(self.args.pre_us * 1e-6 * self.fs)
        post = round(self.args.post_us * 1e-6 * self.fs)
        for peak in peaks:
            self.store.request(segment, max(0, int(peak) - pre), int(peak) + post + 1)
            self.raw_requests += 1

    def _process(self, segment, start, words, z_by_mode):
        distance = max(1, round(self.args.dead_us * 1e-6 * self.fs))
        threshold_peaks = [[] for _ in MODES]
        for mi, mode in enumerate(MODES):
            z = z_by_mode[mode]
            n, mean_i, mean_q, m2 = self.stats[mode]
            center = np.complex64(complex(mean_i, mean_q))
            centered = z - center
            rms = float(np.sqrt(max(m2 / max(n, 1), np.finfo(float).tiny)))
            self.detectors[mode].rms = rms
            amp = np.abs(centered)
            before = len(self.mode_sinks[mi].rows)
            self.detectors[mode].feed(amp, int(start), int(segment))
            for cut in self.rms_multiples:
                peaks = []
                mask = (amp > cut * rms) if self.strict_exceedance else (amp >= cut * rms)
                edges = np.flatnonzero(np.diff(mask, prepend=False, append=False))
                for lo, hi in zip(edges[::2], edges[1::2]):
                    peak = int(start + lo + np.argmax(amp[lo:hi]))
                    peaks.append(peak)
                if cut == self.rms_multiples[0]:
                    threshold_peaks[mi].extend(peaks)
            model = self.filters[mode]
            carry = getattr(model, "_adaptive_carry", np.empty(0, dtype=np.complex64))
            carry_start = getattr(model, "_adaptive_start", int(start))
            joined = np.concatenate((carry, centered))
            global_start = int(start) - len(carry)
            lo = model.radius + distance
            hi = len(joined) - model.radius - distance
            if hi > lo:
                for index, snr, value, residual in model.search(joined, lo, hi, self.args.trigger, distance):
                    absolute = global_start + int(index)
                    if absolute > getattr(model, "_adaptive_emitted", -1):
                        self.matched.append((segment, mi, absolute, snr, value.real, value.imag, np.angle(value), residual))
                        self._requests_for_peaks(segment, [absolute])
                model._adaptive_emitted = global_start + hi - 1
            model._adaptive_carry = joined[-(model.radius + distance):].copy()
            model._adaptive_start = int(start + len(z) - len(model._adaptive_carry))
            self._update_state(mode, z, amp <= self.adaptive_noise_rejection_rms * rms)
        if self.config.get("schema") != "root-v32-production-5":
            width = round(self.args.coincidence_us * 1e-6 * self.fs)
            for mi, peaks in enumerate(threshold_peaks):
                for peak in peaks:
                    for oi in range(mi):
                        for old in self.recent[oi]:
                            if abs(peak - old) <= width:
                                self._requests_for_peaks(segment, [peak, old])
                    self.recent[mi].append(peak)
                    while self.recent[mi] and peak - self.recent[mi][0] > width:
                        self.recent[mi].popleft()

    def consume(self, segment, start, channels):
        if self.store is None:
            raise RuntimeError("adaptive streamer was not configured")
        words = np.asarray(channels[:6], dtype=np.int16)
        self.processed_samples += int(words.shape[1])
        self.store.feed(segment, start, words)
        z = {m: self._voltage(words, m) for m in MODES}
        if not self.filters:
            if self.training_start is None:
                self.training_start = int(start)
            take = min(len(z[MODES[0]]), self.training_target - self.training_count)
            self.training_words.append(words[:, :take].copy())
            for mode in MODES:
                self.training[mode].append(z[mode][:take])
            self.training_count += take
            if self.training_count < self.training_target:
                self.store.trim()
                return
            training_words = np.concatenate(self.training_words, axis=1)
            training_z = {m: np.concatenate(self.training[m]) for m in MODES}
            self._fit(segment, self.training_start)
            self._process(segment, self.training_start, training_words, training_z)
            if take < len(words[0]):
                tail_start = start + take
                self._process(segment, tail_start, words[:, take:], {m: z[m][take:] for m in MODES})
            self.store.trim()
            return
        self._process(segment, start, words, z)
        self.store.trim()

    def finish(self):
        for mode, sink in enumerate(self.mode_sinks):
            detector = self.detectors[MODES[mode]]
            for row in detector.finish():
                sink.append(row)
            for row in sink.rows:
                self.threshold.append(tuple(row))
            live_time = max(float(self.processed_samples) / self.fs, 0.0)
            self.aggregate_rows.extend(detector.aggregate_rows(mode, live_time))
        self.store.flush(force=True)
        self.threshold.flush(); self.matched.flush()
        return self.threshold, self.matched, self.diagnostics, self.store, self.scale

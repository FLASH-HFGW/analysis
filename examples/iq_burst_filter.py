"""Provisional complex impulse filters and sample-indexed event catalogs."""
from itertools import combinations

import numpy as np
from scipy.ndimage import maximum_filter1d
from scipy.signal import fftconvolve, welch

MODES = ("TM010", "TM011", "TM012")
THRESHOLDS = (3, 5, 7)


class ImpulseFilter:
    """Finite-support approximation to the two-sided GLS correlation."""

    def __init__(self, noise, fs, center_hz, decay_s, average="mean", *, psd=None, template_decay_multiples=8, psd_floor_relative_to_median=1e-4, welch_nfft=8192):
        if not (0 < decay_s and abs(center_hz) < fs / 2):
            raise ValueError("invalid ringdown coordinates")
        t = np.arange(int(np.ceil(template_decay_multiples * decay_s * fs))) / fs
        self.template = np.exp((-1 / decay_s + 2j * np.pi * center_hz) * t)
        nfft = max(int(welch_nfft), 8 * len(t))
        if psd is None:
            if len(noise) < 2 * nfft:
                raise ValueError("insufficient training data for the template")
            _, psd = welch(noise, fs, nperseg=nfft, return_onesided=False, average=average)
        self.psd = np.asarray(psd)
        if self.psd.shape != (nfft,) or not np.all(np.isfinite(self.psd) & (self.psd >= 0)):
            raise ValueError("invalid PSD grid or density")
        self.floor = float(np.median(self.psd) * psd_floor_relative_to_median)
        if not np.isfinite(self.floor) or self.floor <= 0:
            raise ValueError("degenerate noise PSD")
        inverse = np.fft.ifft(np.fft.fft(self.template, nfft) /
                              np.maximum(self.psd, self.floor))
        self.radius = len(t)
        weights = np.r_[inverse[-self.radius:], inverse[:self.radius + 1]]
        gain = np.vdot(weights[self.radius:self.radius + len(t)], self.template)
        self.kernel = (weights.conj()[::-1] / gain).astype(np.complex64)
        self.sigma = float(np.sqrt(fs / nfft * np.sum(
            self.psd * abs(np.fft.fft(self.kernel, nfft))**2)))
        response = fftconvolve(self.template, self.kernel)
        self.predicted_neighbor = response[self.radius + 1]

    def search(self, z, start, stop, threshold, distance):
        """Own [start, stop) in local indices, with context on both sides."""
        estimate = fftconvolve(z, self.kernel, mode="same")
        snr = abs(estimate) / self.sigma
        winners = maximum_filter1d(snr, 2 * distance + 1, mode="constant")
        indices = np.flatnonzero((snr[start:stop] >= threshold) &
                                 (snr[start:stop] == winners[start:stop])) + start
        for index in indices:
            # Break exact adjacent ties using the earliest sample.
            if snr[index] == snr[index - 1]:
                continue
            value = estimate[index]
            residual = abs(estimate[index + 1] - value * self.predicted_neighbor)
            yield index, float(snr[index]), complex(value), float(residual / self.sigma)


class Episodes:
    """Join adjacent above-threshold samples within a continuity segment."""

    def __init__(self, rms, rows=None):
        self.rms = rms
        self.rows = [] if rows is None else rows
        self.pending = {}

    def feed(self, amp, start, segment):
        for threshold in THRESHOLDS:
            mask = amp > threshold * self.rms
            edges = np.flatnonzero(np.diff(mask, prepend=False, append=False))
            pending = self.pending.pop(threshold, None)
            for lo, hi in zip(edges[::2], edges[1::2]):
                peak = lo + np.argmax(amp[lo:hi])
                row = (segment, threshold, start + lo, start + hi,
                       start + peak, float(amp[peak]))
                if pending:
                    if pending[0] == segment and pending[3] == row[2]:
                        row = (*row[:2], pending[2], row[3],
                               *(pending[4:] if pending[5] >= row[5] else row[4:]))
                    else:
                        self.rows.append(pending)
                    pending = None
                if hi == len(amp):
                    self.pending[threshold] = row
                else:
                    self.rows.append(row)
            if pending:
                self.rows.append(pending)

    def finish(self):
        return self.rows + list(self.pending.values())


def coincidences(streams, width, *, annotate=False):
    """Enumerate ID pairs and triples with max time minus min time <= width."""
    for first, second in combinations(range(3), 2):
        locations, ids = streams[first].T
        times = streams[second][:, 0]
        lo = np.searchsorted(times, locations-width)
        hi = np.searchsorted(times, locations+width, side="right")
        for index in np.flatnonzero(lo < hi):
            t, i = locations[index], ids[index]
            for u, j in streams[second][lo[index]:hi[index]]:
                pair = i, j, -1, abs(t-u)
                if annotate or (first, second) == (0, 1):
                    third = streams[3-first-second]
                    times3 = third[:, 0]
                    left = np.searchsorted(times3, max(t,u)-width)
                    right = np.searchsorted(times3, min(t,u)+width, side="right")
                yield (*pair, (1 << first) | (1 << second), left < right) if annotate else pair
                if (first, second) == (0, 1):
                    for v, k in third[left:right]:
                        triple = i, j, k, max(t,u,v)-min(t,u,v)
                        yield (*triple, 7, False) if annotate else triple

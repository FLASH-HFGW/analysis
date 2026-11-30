"""Compact decoded staging for candidate-adjacent ADC samples."""
import time

import numpy as np


class CandidateSpool:
    tile = 256

    def __init__(self, file, pre, post, profile, limit=None):
        self.file = file
        self.pre, self.post = pre, post
        self.profile = profile
        self.pending = None
        self.requests = np.empty((0, 2), dtype=np.int64)
        self.index = []
        self.samples = 0
        self.limit = limit

    def feed(self, segment, start, words, candidates):
        begin = time.perf_counter()
        if self.pending is not None and self.pending[0] != segment:
            self._write()
            self.requests = self.requests[:0]
        tiles = np.unique(np.concatenate(candidates) // self.tile)
        left = start + tiles*self.tile - self.pre
        right = start + (tiles+1)*self.tile + self.post
        self.requests = np.concatenate((self.requests, np.column_stack((left, right))))
        if self.pending is not None:
            self._write()
        self.pending = (segment, start, words)
        self.profile["spool_write_s"] += time.perf_counter()-begin

    def _write(self):
        _, start, words = self.pending
        stop = start + words.shape[1]
        self.pending = None
        left = np.clip(self.requests[:, 0]-start, 0, stop-start)
        right = np.clip(self.requests[:, 1]-start, 0, stop-start)
        edges = np.zeros(stop-start+1, dtype=np.int32)
        np.add.at(edges, left, 1)
        np.add.at(edges, right, -1)
        mask = np.cumsum(edges[:-1]) > 0
        boundaries = np.flatnonzero(np.diff(mask, prepend=False, append=False))
        for a, b in zip(boundaries[::2], boundaries[1::2]):
            self.index.append((start+a, start+b, self.samples))
            self.samples += b-a
        if self.limit is not None and 12*self.samples > self.limit:
            raise ValueError(f"candidate ADC scratch would exceed the {self.limit:,}-byte limit")
        np.ascontiguousarray(words[:, mask].T).tofile(self.file)
        self.requests = self.requests[self.requests[:, 1] > stop]

    def finish(self):
        begin = time.perf_counter()
        if self.pending is not None:
            self._write()
        self.profile["spool_write_s"] += time.perf_counter()-begin

    def fetch(self, intervals):
        index = np.asarray(self.index, dtype=np.int64).reshape(-1, 3)
        batch, size = [], 0
        for _, lo, hi in intervals:
            begin = time.perf_counter()
            row = np.searchsorted(index[:, 1], lo, side="right")
            while lo < hi:
                if row == len(index) or index[row, 0] > lo:
                    raise ValueError(f"decoded candidate coverage missing at {lo}")
                start, stop, offset = index[row]
                end = min(stop, hi)
                self.file.seek(int(offset + lo-start)*12)
                data = np.fromfile(self.file, dtype=np.int16, count=int(end-lo)*6)
                if len(data) != (end-lo)*6:
                    raise ValueError("truncated candidate spool")
                batch.append(data)
                size += len(data)
                lo, row = end, row+1
            self.profile["spool_fetch_s"] += time.perf_counter()-begin
            if size >= 6*262144:
                yield np.concatenate(batch).reshape(-1, 6).T
                batch, size = [], 0
        if batch:
            yield np.concatenate(batch).reshape(-1, 6).T

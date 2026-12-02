"""Audit original VNA traces and identify distinct measurement sessions."""
from collections import Counter
from datetime import datetime
import re

import numpy as np

from fitting import MODES, PORTS, digest, trace


NAME = re.compile(r"(S12|S21|S22)cav_mod[eo]([123])_(\d{4}-\d{2}-\d{2})_(\d{2}-\d{2}-\d{2})\.txt", re.I)


def identify(files, archived, explicit_sets):
    records, arrays, rejected = [], {}, []
    counts = Counter(r["sha256"] for r in files)
    for row in files:
        match = NAME.fullmatch(row["filename"])
        if not match:
            rejected.append(dict(files=[row], reason="Unrecognized mode or port"))
            continue
        row = dict(row, port=match[1].upper(), mode=MODES[int(match[2]) - 1])
        try:
            values = trace(row)
        except (OSError, ValueError) as error:
            rejected.append(dict(files=[row], reason=str(error)))
            continue
        if counts[row["sha256"]] > 1 or row["sha256"] in archived:
            rejected.append(dict(files=[row], reason="Duplicate or archived trace digest"))
            continue
        row["grid_sha256"] = digest(values[:, 0].astype("<f8").tobytes())
        row["grid_first_hz"], row["grid_last_hz"] = map(float, values[[0, -1], 0])
        records.append(row)
        arrays[row["filename"]] = values

    records.sort(key=lambda row: row["filename_time"])
    assigned = set()
    sessions = []

    def add(block, method):
        if len(block) != 3 or {r["port"] for r in block} != set(PORTS):
            return False
        if len({(r["mode"], r["grid_sha256"]) for r in block}) != 1:
            return False
        names = {r["filename"] for r in block}
        if names & assigned:
            return False
        start, end = (datetime.fromisoformat(r["filename_time"]) for r in (block[0], block[-1]))
        by_port = {r["port"]: r for r in block}
        identifier = digest("".join(by_port[p]["sha256"] for p in PORTS).encode())
        sessions.append(dict(id=identifier[:16], input_key=identifier, mode=block[0]["mode"],
                             files=by_port, start_unzoned=start.isoformat(), end_unzoned=end.isoformat(),
                             elapsed_seconds=(end - start).total_seconds(), grouping=method))
        assigned.update(names)
        return True

    # Accept an unbroken S22/S21/S12 cycle only when the file grid and
    # observed acquisition cadence also agree. Never bridge another trace.
    for index in range(len(records) - 2):
        block = records[index:index + 3]
        times = [datetime.fromisoformat(r["filename_time"]) for r in block]
        deltas = [(b - a).total_seconds() for a, b in zip(times, times[1:])]
        if ([r["port"] for r in block] == ["S22", "S21", "S12"]
                and 0 < deltas[0] <= 20 and 0 < deltas[1] <= 100
                and len({t.date() for t in times}) == 1):
            names = frozenset(r["filename"] for r in block)
            method = ("ordered sweep cycle with exact grid and recorded completion pointer"
                      if names in explicit_sets else "ordered sweep cycle with exact grid")
            add(block, method)

    remaining = [row for row in records if row["filename"] not in assigned]
    buckets = {}
    for row in remaining:
        key = row["mode"], row["filename_time"][:10], row["grid_sha256"]
        buckets.setdefault(key, []).append(row)
    for block in buckets.values():
        names = frozenset(r["filename"] for r in block)
        if names not in explicit_sets or not add(block, "recorded completion pointer with exact grid"):
            rejected.append(dict(files=block, reason="Incomplete or ambiguous sweep cycle"))
    assert sum(len(s["files"]) for s in sessions) + sum(len(r["files"]) for r in rejected) == len(files)
    return sessions, arrays, rejected

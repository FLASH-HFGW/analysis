"""Read-only Run3 campaign inventory from logbook and MIDAS BOR metadata."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / name) for name in ("examples", "autoreco")]
from iq_acquisition_metadata import extract_coordinates


def capture():
    import gspread
    from googletool import open_google_sheet, read_all_records

    factory = gspread.service_account
    with patch.object(gspread, "service_account",
                      lambda **options: factory(**options, scopes=gspread.auth.READONLY_SCOPES)):
        return read_all_records(open_google_sheet())


def utc(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def bor(path, run):
    with gzip.open(path, "rb") as stream:
        kind, _, serial, stamp, length = struct.unpack("<HHIII", stream.read(16))
        if (kind, serial) != (0x8000, run) or not 0 < length < 32 << 20:
            raise ValueError("Invalid MIDAS BOR header")
        payload = stream.read(length)
        if len(payload) != length:
            raise ValueError("Truncated BOR")
    odb = json.loads(payload.rstrip(b"\0"))
    info = odb["Runinfo"]
    if int(str(info["Run number"]), 0) != run or int(str(info["Start time binary"]), 0) != stamp:
        raise ValueError("BOR event and ODB identity differ")
    return stamp, odb, hashlib.sha256(payload).hexdigest()


def inspect(raw, run, rows):
    path = raw / f"run{run:05d}.mid.gz"
    result = dict(run=run, path=str(path), eligible=False, logbook_occurrences=len(rows))
    try:
        if len(rows) != 1:
            raise ValueError("Missing or duplicate logbook row")
        row, = rows
        start, end, events = (int(row[k]) for k in ("start_epoch", "end_epoch", "events"))
        label = re.search(r"\bSubRun[ _-]*(\d+)\b", row["description"], re.I)
        result.update(description=row["description"], end_description=row["end_description"],
                      subrun=int(label[1]) if label else None, logbook_bor=utc(start),
                      logbook_eor=utc(end) if end > 0 else None, duration_s=end-start,
                      logbook_events=events, rucio_status=str(row["rucio_status"]),
                      rucio_messages=row["rucio_messages"], adler32=None,
                      eor_source="official acquisition logbook")
        if row["filename"] != path.name or int(row["run"]) != run or not label:
            raise ValueError("Inconsistent run identity or missing subrun")
        if events <= 0 or end <= start:
            raise ValueError("Incomplete logbook acquisition")
        if not path.is_file():
            raise ValueError("Canonical archive file absent")
        result["input_bytes"] = path.stat().st_size
        if result["input_bytes"] <= 0:
            raise ValueError("Empty archive input")
        if result["rucio_status"] not in ("0", "2"):
            raise ValueError("Rucio status does not meet the acquisition release gate")
        stamp, odb, sha = bor(path, run)
        if stamp != start:
            raise ValueError("MIDAS BOR epoch differs from logbook")
        coords = extract_coordinates(odb)
        fs = coords["fs_hz"]
        if any(abs(v["center_digital_IQ_hz"]) >= fs / 2 for v in coords["modes"].values()):
            raise ValueError("Recorded nominal IF is outside Nyquist")
        equipment = odb["Equipment"]
        lo = equipment["LocalOscill"]["Variables"]
        selected = {k: v for k, v in lo.items()
                    if not k.endswith("/key") and k.startswith(("freq ", "power ", "onoff ", "Vpp "))}
        switches = {k: v for k, v in equipment.get("CryoSwitch", {}).get("Variables", {}).items()
                    if not k.endswith("/key")}
        settings = dict(lo=selected, switches=switches, adc=coords["ADC_peak_V_by_channel"],
                        fs_hz=fs, modes=coords["modes"])
        key = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
        result.update(eligible=True, bor_sha256=sha, configuration_sha256=key, settings=settings,
                      config=dict(run=run, fs_hz=fs, lo=selected,
                                  modes={m: [v["center_digital_IQ_hz"], 2e-6]
                                         for m, v in coords["modes"].items()}))
    except (OSError, ValueError, KeyError, TypeError, struct.error) as error:
        result["reason"] = str(error)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--first", type=int, default=5000)
    parser.add_argument("--last", type=int, default=5205)
    args = parser.parse_args()
    matches = defaultdict(list)
    for row in capture():
        if str(row["run"]).isdigit() and args.first <= int(row["run"]) <= args.last:
            matches[int(row["run"])].append(row)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(inspect, args.raw, run, matches[run])
                   for run in range(args.first, args.last+1)]
        rows = [future.result() for future in futures]
    with args.output.open("x") as stream:
        json.dump(dict(captured_utc=datetime.now(timezone.utc).isoformat(), runs=rows), stream, indent=2)
        stream.write("\n")
    print(Counter("eligible" if r["eligible"] else r["reason"] for r in rows), flush=True)


if __name__ == "__main__":
    main()

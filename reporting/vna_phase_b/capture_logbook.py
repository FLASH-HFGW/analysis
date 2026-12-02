"""Capture FLASH worksheet records using the existing account and read-only scopes."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from unittest.mock import patch

import gspread

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "autoreco"))
from googletool import SHEET_KEY, open_google_sheet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    factory = gspread.service_account
    with patch.object(gspread, "service_account",
                      lambda **options: factory(**options, scopes=gspread.auth.READONLY_SCOPES)):
        sheet = open_google_sheet()
    headers, *values = sheet.get_all_values()
    fields = ("run", "filename", "description", "end_description", "start_date",
              "start_epoch", "end_date", "end_epoch", "beam_status")
    if not set(fields) <= set(headers):
        raise ValueError("The live worksheet is missing one or more required fields")
    rows = []
    for index, row in enumerate(values, 2):
        record = dict(zip(headers, row))
        run = record.get("run", "").strip()
        match = re.fullmatch(r"run(\d+)\.mid(?:\.gz)?", record.get("filename", "").strip(), re.I)
        numbers = sorted({int(value) for value in (run, match[1] if match else "") if value.isdecimal()})
        if any(number >= 1148 for number in numbers):
            rows.append(dict(sheet_row=index, run_identifiers=numbers,
                             **{field: record.get(field, "") for field in fields}))
    with args.output.open("x") as stream:
        json.dump(dict(retrieved_utc=datetime.now(timezone.utc).isoformat(),
                       spreadsheet_id=SHEET_KEY, sheet=sheet.title, gid=sheet.id,
                       headers=headers, rows=rows), stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()

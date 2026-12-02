"""Reproduce the November TWPA chronology and fit appendix from archived values."""
import argparse
import json
import re
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vna_calibration_20261125"))
from generate import Deck, HERE, append_slides, build_table, export, write_table
from chronology import HISTORICAL, plot_timelines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    snapshot = json.loads((HERE / "source_snapshot.json").read_text())
    acquisition = json.loads((HERE / "acquisition_snapshot.json").read_text())
    appendix = snapshot["appendix"]
    appendix["fits"] = [f for f in appendix["fits"] if f["scope"] != HISTORICAL]
    acquisition["rows"] = [r for r in acquisition["rows"] if r["run"] >= 1148]
    table = build_table(appendix, acquisition)
    old = {r["fit_id"]: r for r in json.loads(
        (HERE / "chronological_calibrations.json").read_text()) if r["scope"] == "In scope"}
    assert len(table) == len(old) == 38 and {r["fit_id"] for r in table} == old.keys()
    for row in table:
        reference = old[row["fit_id"]]
        for field in ("f0_MHz", "loaded_Q", "fitted_Abs21_dB", "chi2_ndof",
                      "trace_sha256", "trace_files", "delta_f0_MHz"):
            assert row[field] == reference[field], (row["fit_id"], field)
    args.output.mkdir()
    write_table(table, args.output)
    (args.output / "archived_fit_records.json").write_text(json.dumps(appendix["fits"], indent=2))
    plot_timelines(appendix, args.output)
    deck = Deck()
    append_slides(deck, table, HERE / "figures")
    assert len(deck.slides) == 42
    for slide in deck.slides:
        slide["title"] = slide["title"].replace(" / 41", " / 38")
        for item in slide["items"]:
            if item["kind"] == "text":
                item["text"] = re.sub(r"\s*·\s*H:\s*Run 680 historical\s+reference", "",
                                      item["text"].replace(" / 41", " / 38"))
    export(deck, args.output, "november25_run1148_appendix", prepared="25 November 2026")


if __name__ == "__main__":
    main()

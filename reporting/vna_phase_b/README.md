# VNA Phase B programs

Phase B audits the frozen calibration inventory against read-only logbook and
ROOT boundary evidence. It does not fit traces. Run from the repository root;
use fresh output paths.

| Program | Actual interface | Responsibility and outputs |
| --- | --- | --- |
| `capture_logbook.py` | `capture_logbook.py OUTPUT.json` | Uses `gspread` and `autoreco/googletool.py` with read-only scopes; captures worksheet rows at/above run 1148. This is live read-only acquisition. |
| `audit.py` | `audit.py SNAPSHOT WORK RAW OUTPUT` | Audits snapshot/raw files and writes run/subrun, mode evidence, calibration associations, discovered files and `summary.json`. |
| `configurations.py` | `configurations.py INVENTORY ROOT_ARCHIVE OUTPUT [--workers N] [--group-boundaries] [--reuse PATH]` | Reads ROOT v3.1 BOR/EOR products through `examples/iq_products.py`; writes endpoint/configuration evidence and `bor_eor.jsonl`. |
| `summarize.py` | `summarize.py INVENTORY CONFIGURATION` | Combines audit/configuration evidence, adds completion pointers, and writes group evidence, associations and `group_summary.md`. |
| `reproduce_baseline.py` | `reproduce_baseline.py OUTPUT` | Reproduces the frozen November chronology/fit appendix from archived values; no acquisition or new fitting. |

Frozen-data workflow is `audit.py`, `configurations.py`, then `summarize.py`.
Run `capture_logbook.py` first only when a new read-only capture is explicitly
required. `reproduce_baseline.py` is a separate presentation reproduction.
Dependencies are the Python standard library plus gspread/Google helper for
capture, uproot and the repository IQ-product reader for ROOT, and the frozen
presentation dependencies described in
[the historical bundle](../vna_calibration_20261125/README.md).

Use the repository-selected environment before these commands:
`source ../vna_environment.sh development` when invoked from this directory,
or `source reporting/vna_environment.sh development` at the root. The setup
selects one CVMFS repository and disables user-site packages. The current
production CVMFS repository lacks gspread; the preflight reports that instead
of falling back to a temporary package directory. The current development
repository supplies gspread 6.2.1, uproot 5.6.9 and NumPy 2.0.2.

Outputs preserve digests, membership, configuration fields, BOR/EOR epochs and
missing-product evidence. Classifications remain conditional, ambiguous or
unassigned; no label or timestamp alone proves operational applicability.

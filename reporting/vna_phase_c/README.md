# VNA Phase C programs

Phase C identifies immutable S12/S21/S22 sessions, reuses or validates fit
records, performs the adaptive cross-check, and records association evidence.
The interfaces below are taken from the implementations.

| Program | Actual interface | Responsibility |
| --- | --- | --- |
| `fitting.py` | Imported module; no CLI | Defines ports/modes, trace validation/digests, hash-checked `Fitter`, replay and immutable fit support. |
| `sessions.py` | Imported module; no CLI | Validates traces/grids and groups ordered cycles or explicit completion pointers. |
| `process.py` | `process.py WORK REFERENCE OUTPUT` | Replays archived fits, audits sessions, writes immutable fit JSON/residual NPZ, provenance and unresolved measurements. Existing records are checked and reused. |
| `adaptive.py` | Imported module; no CLI | Computes the transmission half-power seed and two-window/two-start adaptive fit. |
| `refresh.py` | `refresh.py WORK REFERENCE RAW DATABASE OUTPUT [--inventory-snapshot PATH]` | Audits the archive, identifies incremental sessions, runs pilot/cross-check and writes inventory, sessions, provenance and adaptive results. |
| `associate.py` | `associate.py PHASE_B DATABASE [--decisions PATH]` | Writes association decisions, ODB witnesses, subrun membership and configuration transitions; `--decisions` selects a separate destination. |
| `live_links.py` | `live_links.py PHASE_B REFRESH LEGACY ROOT RAW OUTPUT` | Reads supplied ROOT/MIDAS endpoint evidence and writes live association products; inputs are read-only. |
| `validation.py` | `validation.py PHASE_B DATABASE OUTPUT [--decisions PATH]` | Writes validation tables/plots for timing, coverage and fit diagnostics. |
| `report_refresh.py` | `report_refresh.py DATABASE REFRESH OUTPUT [--decisions PATH]` | Writes chronology/configuration/association CSVs, anomaly/comparison tables, summary JSON and PNGs. |
| `test_adaptive.py` | `python -m unittest discover -s reporting/vna_phase_c` | Tests adaptive configuration/fit behavior; skips without pinned reference source. |

## Environment and order

Use `source reporting/vna_environment.sh development` (or `production`) from
the repository root. It selects one CVMFS repository, exports Python 3.9
site-packages and MIDAS Python, disables user-site packages, and runs the
version/import-path preflight. The verified development environment now has
Python 3.9.25, NumPy 2.0.2 and iminuit 2.33.0; matplotlib 3.9.4 and uproot
5.6.9 are also available there. No `/tmp` fallback is permitted. The reference tree must
also be supplied through the `REFERENCE` argument; its source hashes are
checked by `Fitter`.

```text
Phase B evidence + raw traces -> process.py -> immutable database
                                      |-> refresh.py -> adaptive results
                                      |-> associate.py -> decisions
                                      |-> live_links.py -> endpoint evidence
                                      `-> validation.py/report_refresh.py -> reports
```

Normal frozen order is `process.py`, `associate.py`, optional `live_links.py`,
then `validation.py` and `report_refresh.py`. An incremental refresh uses a
fresh output directory, `refresh.py`, the frozen logbook when reproducing the
checkpoint, then the association/live/report stages. The test command is an
independent preflight.

Use fresh output directories. Existing fit JSON and NPZ files are immutable:
`process.py` reuses them only after input-key, fitter-provenance and residual
digest checks. Reuse frozen inventory/logbook for deterministic reproduction;
put revised association decisions in a separate `--decisions` directory.
The reporting schema is shared through `fitting.scientific_summary()`. Every
chronology, fit-configuration, fit-comparison and calibration-association row
explicitly includes `f0_hz`, `loaded_q`, `q0`, `beta1`, `beta2`, `chi2_ndof`,
`fit_status` and `quality_flags`, while preserving legacy aliases. Values are
recovered from archived `parameters` or adaptive `selected.values` records;
this is schema normalization, not refitting. `fit_status` is distinct from
association evidence status. `Q0` and `beta2` remain conditional on the fixed
mode-specific `beta1` gauge used to remove the model degeneracy.

The 4 December replay matched records exactly apart from optimizer elapsed-time
text. The 147 adaptive results contain 92 validated and 55 questionable fits;
systematic TM010 residuals, gauge-dependent Q0/couplings, routing/mode
selection and interior transitions remain scientific limitations.

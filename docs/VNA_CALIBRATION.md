# FLASH/QUAX VNA calibration

This is the scientific and operational entry point. It documents frozen
evidence and versioned software; it does not certify a calibration for arbitrary
runs.

## Scope and history

The project characterizes TM010, TM011 and TM012 cavity modes from VNA traces,
provides reproducible fit parameters, and tests association with FLASH
acquisition configurations. Phase A recovered the historical inventory and 38
TWPA fit triplets. Phase B added frozen/read-only logbook, ROOT BOR/EOR and
configuration evidence. Phase C added session identity, deterministic replay,
adaptive fitting and incremental association evidence. The verified checkpoint
is `/home/mazzitel/HFGW/analysis-work/vna-phase-c-refresh-20261204/`.

The three Run 680 FET references are historical and separate from TWPA data.
See the [historical presentation bundle](../reporting/vna_calibration_20261125/README.md),
[Phase B](../reporting/vna_phase_b/README.md), [Phase C](../reporting/vna_phase_c/README.md),
[change report](VNA_PHASE_C_CHANGE_REPORT.md), and [recovery context](CALIBRATION_CONTEXT.md).

## Measurements, model and fit

Each TWPA session has one `S12`, one `S21` and one `S22` text trace with 2,001
finite, increasing `frequency, Re, Im` rows. The parser recognizes
`S12cav_Mode[1-3]_...txt`, `S21cav_Mode[1-3]_...txt` and
`S22cav_Mode[1-3]_...txt`; modes map to TM010/TM011/TM012. Sessions require
the observed `S22,S21,S12` cycle and a common grid, or an exact-grid completion
pointer. SHA-256 trace digests are retained.

The reference magnitude functions fit S12/S21/S22 simultaneously with relative
weights 5%, 2%, 2%, using MIGRAD then HESSE. Adaptive fitting smooths the
geometric mean of normalized S12/S21 with a nine-point kernel, finds measured
half-power crossings, tests ±1.5 and ±3 linewidth windows and beta2 starts 0.5
and 1.5, and reports the wider-window result.

Conventions are: `f0` resonance frequency; `Q0` intrinsic/unloaded model
parameter; `Q_loaded` (QL) = `Q0/(1+beta1+beta2)`; and `beta1` and `beta2` the
two coupling coordinates. The implemented VNA parameter list has no `tau`
parameter: its eighth reflection/asymmetry coordinate is named `q22` (and is
not a time constant). Adaptive fitting fixes beta1 to a mode-specific gauge (`0.001122`,
`0.071` or `0.0566`). An exact scale symmetry makes Q0, couplings and related
amplitudes gauge-dependent; f0 and Q_loaded remain invariant. Formal errors are
conditional on model, weights and gauge.

### Stable scientific output schema

Every VNA fit row emitted by the reporting software carries the explicit fields
`f0_hz`, `loaded_q`, `q0`, `beta1`, `beta2`, `chi2_ndof`, `fit_status` and
`quality_flags`. This applies to JSON chronology records, chronological CSVs,
fit-configuration and comparison tables, and calibration-to-run association
products. Existing aliases such as `f0_MHz`, `loaded_Q`, `status` and `flags`
are preserved. The fields are flattened from the archived `parameters` object
or the archived adaptive `selected.values` object; no fit is rerun and no
historical product is overwritten.

The adaptive comparison records use the same schema. `fit_status` is the fit
classification (`validated`, `questionable` or `failed`); association `status`
remains the separate evidence classification. `Q0` and `beta2` are not
independent absolute measurements: both depend on the fixed, mode-specific
`beta1` convention used to remove the exact model degeneracy.

The schema audit found the previous omissions in four places: the historical chronology exposed `f0_MHz`/`loaded_Q` but not the explicit Hz/Q0/coupling/status fields; Phase C chronological and anomaly rows exposed only `f0_hz`, loaded Q and χ²; fit-configuration and legacy-comparison tables omitted the fit scalars; and association CSV/JSON rows carried evidence status without fit scalars. The normalizer now fills these fields from existing archived records while retaining every prior field and identifier.

`validated` means the implemented minimum/covariance/bound/residual/window and
seed checks passed. `questionable` means a fit exists with diagnostic flags; it
is not an automatic rejection. The relative residual threshold is a model
diagnostic, not an absolute calibration uncertainty.

## Verified checkpoint results

The archived 4 December products contain 185 TWPA triplets (38 historical, 100
Phase C and 47 refresh increment), three FET references, 147 adaptive fits, of
which 92 are validated and 55 questionable (54 TM010 and one TM011). The
inventory contains 660 files with no missing prior entries or duplicate
digests. The systematic TM010 residual anomaly remains unresolved. Deterministic
replay matched scientific records exactly apart from human-readable optimizer
times.

Association is evidence classification, not automatic selection. It compares
filename timing, subrun groups, BOR/EOR epochs, VNA array prefixes, sweep
setpoints and configuration signatures. There are 186 decision rows: 38
conditional, 22 ambiguous and 126 unassigned. No link is verified for general
operational applicability. RF routing, mode-qualified selection and interior
transitions remain unresolved. Intrinsic Q and couplings are not independently
identifiable, and no absolute RF-to-ADC calibration is certified.

## CVMFS environment

Use Python 3.9 from exactly one selected CVMFS repository. Do not mix
repositories or add temporary/user-local paths:

```bash
source reporting/vna_environment.sh development  # or: production
```

The script exports the selected `package/python3.9/site-packages` and
`package/midas/python`, disables user-site packages, and runs the preflight.
An absolute repository path may be passed. The preflight reports versions and
import locations and fails on unavailable or mismatched required packages; it
does not install anything.

The development repository now provides NumPy 2.0.2, iminuit 2.33.0, matplotlib
3.9.4, uproot 5.6.9, Pillow 11.3.0, python-pptx 1.0.2, lxml 6.2.1,
XlsxWriter 3.3.6, typing-extensions 4.16.0 and gspread 6.2.1. The full
preflight passes from this repository. Production CVMFS was not accessed during
this verification. The complete verified dependency manifest is
[reporting/vna_dependencies.json](../reporting/vna_dependencies.json).

The historical environment used Python 3.9.25, NumPy 2.0.2 and iminuit 2.33.0,
with temporary `/tmp/vna-phase-c-fit`, `/tmp/flash-vna-presentation-deps` and
`/tmp/vna-phase-b-uproot`; these remain provenance only and are not fallbacks.
The current lxml and XlsxWriter versions are newly verified publication
versions, not claims about the historical numerical environment. Functional
preflight modes are not yet implemented; the existing full preflight covers the
union of core, logbook and presentation dependencies.

## Operational checkpoint: 16 December 2026

The first operational incremental update processed 185 existing calibrations and
207 new sessions, completing 205 fits and recording two failed sessions. It
processed 1,176 trace files, retained 41 pending measurements, found no
conflicting modified inputs, and retrieved 7,928 logbook records. A subsequent
dry run found no new complete sessions.

The operational coordinator now preserves the VNA measurement completion time in
`sessions.completion_utc`; fit execution time remains in
`fits.completed_utc` and is exported separately. The existing operational
database was backed up through SQLite's backup API before a targeted repair.
Measurement times were recovered from stored session metadata and trace
timestamps, normalized to UTC using the Europe/Rome convention, and marked as
ambiguous where the source clock was not verified. Associations were recomputed
for 7,928 distinct runs and 23,784 association rows. Failed sessions are present
in `fit_anomalies.csv` with their errors, and a recent failed measurement is
explicitly represented by association status rather than silently falling back
to an older fit. No new fits were run, historical fit results were preserved,
and cron remains inactive.

## External products and reproducibility

Raw traces are in `/home/mazzitel/flash-data/data/LNF/calib`; Phase B/C archives
and reports are under `/home/mazzitel/HFGW/analysis-work/`; ROOT endpoint inputs
are under `/home/mazzitel/flash-data/analysis/autoreco/Run3`; and the hashed
reference implementation is under `comparison/root-pilot`. Source hashes,
trace/session digests, fit trials and ODB snapshot digests are in archived
products. Use fresh output directories and immutable-record checks for future
reproduction. No new fits, live captures or report regeneration belong to this
checkpoint.

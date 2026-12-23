# FLASH/QUAX VNA calibration context

## November 25 recovery baseline

The dedicated worktree starts at presentation commit
`707e30c32d21402917713c73cb121ac92b461807`. Its
`reporting/vna_calibration_20261125/` directory contains the 57-slide
PowerPoint, PDF, frozen acquisition and source snapshots, individual fit
plots, chronology tables, and the original generator.

The original raw files are under
`/home/mazzitel/flash-data/data/LNF/calib`. Phase A matched all 123 input
trace SHA-256 digests across 41 triplets. The current campaign retains
38 triplets (16 TM010, 11 TM011, 11 TM012). Run 680 supplies three
historical fits stored separately from TWPA results.

Under `/home/mazzitel/HFGW/analysis-work/`, the recovery sources are:

- `calibration-phase-a-20261125/` contains the 205-file inventory,
  calibration sets, comparison tables, run mappings, and BOR/EOR evidence.
- `vna-fit-extension-20261125/` contains 32 fits, optimizer and covariance
  diagnostics, residual arrays, and the batch reproduction script.
  Two groups lack S12 and remain incomplete.
- `vna-validity-intervals-20261125/` contains clock witnesses, fit
  references, configuration intervals and documented transitions.
- `cavity-characterization-timeline-20261125/` contains
  `conditional_run_intervals.csv`, `run_mode_characterizations.csv`
  and `successive_fit_changes.csv`.
- `run1429-vna-pilot/` preserves the independent spectral comparison.

The existing reference implementation and fit details reside under
`/home/mazzitel/HFGW/worktrees/run2-run3-pilot/comparison/root-pilot/`
in `frontend-source/` and `rf-calibration/`. Phase A checked the
source hashes for FitCall.py, FitFunctions.py and fit_files.py.
The extension used iminuit 2.33.0, simultaneous magnitude fits with
relative weights of 5%, 2% and 2%, and three Q0 starts. Keep the
reference files and hashes intact. No selected fit has accurate covariance.

The frozen logbook has 1,387 dated runs at or above 1148. The archived
scientific mapping contains 1,357 such runs and 4,071 run-mode rows
(321 conditional, 276 ambiguous, 3,474 unassigned, zero verified).
Archived TM012 conditional intervals are 1148–1219, 1426–1428 and
1429–1669. At 1426 the shared pointer and stored arrays disagree.
There is an archived configuration transition at 1670.

## Scientific decisions and remaining work

Use exact trace digests and archived numerical values. Preserve clock
hypotheses and separate trace identity from operational applicability.
Current-campaign coverage starts at 1148 and must carry the observed
receiver and acquisition settings. A matching label or timestamp alone
cannot establish applicability. Keep the work separate from ROOT v3.2
and production autoreco.

The two frozen logbook snapshots omit Description. Phase B requires
a read-only live capture, checks for reused and ambiguous labels, and
an evidence-backed mapping with configuration boundaries. Incremental
updates and the final revised scientific deck follow in later phases.

## Phase B snapshot and audit

The final read-only capture is
`/home/mazzitel/HFGW/analysis-work/vna-phase-b-20261202/logbook_validation_read.json`.
It was acquired at 11:24:17 UTC on 2 December 2026 using the existing
`autoreco/googletool.py` account with read-only scopes. The worksheet
row ID is scoped to the capture. The archived and current epochs agree
for all 1,387 shared runs. The current snapshot contains 3,365 runs,
including 1,977 acquired after the previous snapshot and Run 2560,
whose start predates the previous capture but whose record was absent.

There are 39 explicitly labelled groups, containing 3,141 runs.
The 224 runs without a label remain outside the group assignments.
No run has multiple labels, and each label occupies a single block
in acquisition order in this snapshot. SubRuns 12–39 are absent
from the November acquisition snapshot. SubRuns 10, 11 and 32
contain gaps in run numbering.

The final association table classifies the 38 archived fits as
five conditional, nine ambiguous and 24 unassigned. No fit
has verified subrun applicability. These totals use each fit's
strongest group link. Across individual links the count is five
conditional and ten ambiguous. The three unlabeled test runs
1426–1428 retain their archived evidence separately.

The ROOT audit read the first and last run of each explicit group.
Seventy-four of 78 endpoint runs had paired BOR/EOR records matching
the live logbook epochs. The endpoint files for 2536, 2561, 2562
and 4538 were absent in the audited ROOT v3.1 directory. Settings
differed across group endpoints for 35 groups. The group inventory
also carries within-run changes and the existing archived per-run
configuration intervals. Interior changes in groups without archived
coverage remain unresolved. Switch, LO/pump, sweep, recorded bias/gain,
and ADC settings are retained where present. These fields do not
establish receiver hardware identity for every run.

The audit retains 148 shared fit-output observations from epoch-matched
endpoints, including 38 naming archived fit triplets. The observations
are distinct from verified array identity or per-mode selection.
Seven additional ambiguous fit-to-group links in subruns 04–10
come from those endpoint pointers. Groups without an archived fit
retain the named pending files and available hashes as evidence.

The raw directory differed from the recovered inventory by 300
new basenames and zero changed digests in the scanned measurement
classes. Of the 300, 282 postdate the November acquisition snapshot
under both filename-clock hypotheses, with 94 each of S12, S21 and
S22. The other 18 names are from earlier on November 25. These are
file counts. Session identity and fit readiness await Phase C.
No newly discovered measurement was fitted or parsed for scientific
processing.

The persistent Phase B directory above contains:

- `november25-validated-subset/` with the original generator's 42-slide
  chronology and fit appendix, two regenerated timeline plots and the
  full archived fit records. The 38 IDs, numerical summary values,
  original file names and SHA-256 digests match the November archive.
- `current_inventory/` with the complete captured run-to-subrun
  inventory, archived run-mode evidence, and file discovery results.
- `results/` with the reconciled calibration-to-subrun table,
  per-group summary, configuration evidence and completion pointers.
- `phase_b_sha256.json` with provenance digests.

The one-off Phase B scripts are under `reporting/vna_phase_b/`.
Run capture_logbook.py with a fresh destination, then audit.py with
the capture, prior analysis-work directory, raw calibration directory
and a fresh output directory. configurations.py reads an existing
ROOT v3.1 archive with uproot, and its group-boundaries option selects
the first and last run in each group. summarize.py takes the inventory
and configuration directories to produce the evidence tables.
reproduce_baseline.py takes a fresh output directory and uses the
original presentation dependencies and rendering functions.

The Phase C audits below carry the observed configuration boundaries,
unresolved interior changes and acquisition selection forward.

## Phase C measurement and association audit

Phase C extends the November TWPA archive from 38 to 138 fitted triplets.
Its data directory is
`/home/mazzitel/HFGW/analysis-work/vna-phase-c-20261202/`.
The Phase A/B evidence and November fit records are preserved.

### Measurement identity and numerical validation

The audit rehashed and parsed all 300 Phase B discoveries. All had finite,
increasing 2,001-point frequency/Re/Im traces. It recovered 100 complete
and distinct triplets. Of these, 94 postdate the November snapshot and
six were measured earlier on November 25. Three same-day, same-mode,
same-grid buckets contained two sessions each. The actual file order
and the repeated S22/S21/S12 sweep cycle separated those sessions.
The cycles took 80–82 seconds and each used one identical frequency grid
and three distinct port digests. Shared completion pointers independently
name 33 cycles. No duplicate trace digests, incomplete groups, or
unresolved competing groupings remained within the 300-file input.

The preflight replay covered one November extension fit in each mode
(073231742e491479, 38f6d64224c8b99a, 46764bdf344d1744). All fitted
values, loaded Q, and chi-square per degree of freedom agreed exactly.
A diagnostic replay also matched the formal errors, covariance, seeds,
bounds and all trial records. The remaining 35 archived TWPA fits
were reused directly. The new fits used the validated source hashes,
NumPy 2.0.2 and iminuit 2.33.0.

| Mode | New fits | Valid minima | Accurate covariance | Chi-square / ndof |
| --- | ---: | ---: | ---: | --- |
| TM010 | 38 | 38 | 0 | 3.323–9.136 |
| TM011 | 31 | 31 | 0 | 0.701–4.458 |
| TM012 | 31 | 31 | 0 | 0.486–0.746 |

Thirty-nine fits exceed the archived relative-residual threshold of
chi-square/ndof >= 3, including every TM010 fit. Three show more than
1 kHz spread in fitted f0 across seeds. The covariance limitation applies
to all 100 fits. Parameter errors and successive changes are descriptive.

### Subrun associations and configuration limits

Phase C used the 39 explicit groups and kept 224 unlabeled runs separate.
The association audit checked 144 endpoint observations where all six ODB
array write epochs matched the file clocks. The ODB snapshot digests
and all stored interleaved array prefixes matched. These establish
measurement storage and the Europe/Rome clock for the witnessed traces.
In 134 observations the nominal setpoint also matched the exact sweep
midpoint. The other ten observations concern mismatches in SubRun03
(TM010, -9 kHz), SubRun06 (TM012, +4 kHz), and SubRun10 (TM012, -8 kHz).

The 117 subrun-mode cells contain 38 conditional, 22 ambiguous and
57 unassigned cells. None has verified operational applicability.
Thirty-five groups have at least one conditional mode, leaving SubRuns
03, 06, 10 and 20 without conditional coverage. Relative to Phase B,
four existing ambiguous links became conditional, 29 previously
unassigned links became conditional and 16 became ambiguous. Among the
100 new fits, 28 have conditional group links, 16 have ambiguous links
and 56 remain unassigned. Six new sessions fall within group acquisition
windows under the Europe/Rome interpretation. Those timing observations
are recorded separately from association evidence.

The field-by-field endpoint audit found switch differences in 35 groups,
LO or pump differences in 33, shared fit metadata differences in five,
and VNA sweep menu differences in two. Switch routing and pump state
can change applicability. Shared pointer changes record fit completion,
and ADC settings concern readout. Recorded endpoint values do not
establish sweep-time routing or continuous operating conditions.
Interior transitions remain unresolved where Phase B has no archival
coverage, and four endpoint ROOT records were absent. This limits
the conditional links to their recorded evidence.

### Reproduction and persistent outputs

Run the following scripts from the dedicated worktree. The Python
environment needs NumPy 2.0.2, iminuit 2.33.0, matplotlib and uproot.

```bash
work=/home/mazzitel/HFGW/analysis-work
reference=/home/mazzitel/HFGW/worktrees/run2-run3-pilot/comparison/root-pilot
database="$work/vna-phase-c-20261202"
phase_b="$work/vna-phase-b-20261202"
python reporting/vna_phase_c/process.py "$work" "$reference" "$database"
python reporting/vna_phase_c/associate.py "$phase_b" "$database"
python reporting/vna_phase_c/validation.py "$phase_b" "$database" "$database/validation"
```

Validation requires a fresh output directory. To revise an association
without changing fit products, pass the same fresh `--decisions`
directory to the association and validation commands. The fit command
validates trace hashes, fitter provenance and residual file digests
before skipping existing records. A second execution completed zero
new fits.

The database stores session records and hashes in
`measurement_sessions.json`, with per-input fit JSON and residual NPZ
files in `fits/`. Experimental decisions and their supporting evidence
are separate in `association_decisions.json`, `odb_witnesses.json`,
`subrun_membership.json` and `configuration_transitions.json`.
The validation directory contains date and coverage tables, successive
differences, the two timing hypotheses, and the f0, loaded-Q and fit
diagnostic plots. No final presentation was generated.

## Phase C archive refresh on 4 December 2026

The dedicated calibration worktree now carries an incremental archive
audit and an adaptive fit verification. The results are under
`/home/mazzitel/HFGW/analysis-work/vna-phase-c-refresh-20261204/`.
The 38 November TWPA results, three Run 680 FET references, and the
existing 100 Phase C fit records remain in their original stores.

The refresh hashed 660 files, found all previously inventoried
basenames with their recorded digests, and identified 47 additional
complete triplets from 155 additional traces. The 14 remaining traces
are retained in five incomplete or ambiguous sets. No trace digest
duplicates were observed. The adaptive fit validated 31 of the 47
new triplets and flagged 16 TM010 fits for review. The adaptive
cross-check of the original 100 Phase C triplets validated 61. The
other 39 warrant review. See the [scientific change report](VNA_PHASE_C_CHANGE_REPORT.md).

The new read-only logbook capture contains 4,061 runs and 49 explicit
subrun groups. The 39 Phase B groups remain the historical comparison
set. SubRun39 gained ten runs and SubRuns40–49 are newly documented.
Across the eleven changed groups, 22 BOR and ten EOR snapshots
matched the logbook times. Nine additional sessions have conditional
links to SubRuns41–49. These links rely on array content, write epochs,
and sweep setpoints. Thirty-eight sessions remain unassigned. Direct
mode selection, RF routing at sweep time and unobserved interior
configuration transitions remain open. The November presentation
remains the validated presentation pending operational associations.

The numerical method uses a common measured S12/S21 peak and its
half-power width, bounds the resonance by the two crossings, and checks
two windows and two coupling starts. It keeps the reference magnitude
functions and relative residual weights. A fixed beta1 coordinate
removes an exact scale degeneracy. Frequencies and loaded Q are
invariant under this choice. Intrinsic Q and couplings from the fixed
coordinate remain model diagnostics.

### Regeneration commands

The reference files are hash-checked. On ui.cloudcnaf, the local analysis
environment used NumPy 2.0.2, iminuit 2.33.0, matplotlib and uproot. The
temporary dependency paths below reflect that environment. Equivalent
environments can supply the same versions. Use a fresh output directory.
Reuse the frozen logbook for reproduction. To take a new read-only
capture, run the Phase B capture command separately.

```bash
export PYTHONPATH="/tmp/vna-phase-c-fit:/tmp/flash-vna-presentation-deps:/tmp/vna-phase-b-uproot"
work=/home/mazzitel/HFGW/analysis-work
baseline="$work/vna-phase-c-20261202"
phase_b="$work/vna-phase-b-20261202"
frozen="$work/vna-phase-c-refresh-20261204"
raw=/home/mazzitel/flash-data/data/LNF/calib
root_archive=/home/mazzitel/flash-data/analysis/autoreco/Run3
reference=/home/mazzitel/HFGW/worktrees/run2-run3-pilot/comparison/root-pilot
regen=$(mktemp -d /tmp/vna-phase-c-regenerate.XXXXXXXX)
refresh="$regen/refresh"

PYTHONPATH="$PYTHONPATH:$reference/frontend-source" \
  python3 -m unittest discover -s reporting/vna_phase_c
python3 reporting/vna_phase_c/refresh.py \
  "$work" "$reference" "$raw" "$baseline" "$refresh" \
  --inventory-snapshot "$frozen/archive_inventory.json"
cp "$frozen/logbook_readonly.json" "$refresh/"
python3 reporting/vna_phase_c/associate.py "$phase_b" "$refresh"
python3 reporting/vna_phase_c/live_links.py \
  "$phase_b" "$refresh" "$refresh" "$root_archive" "$(dirname "$raw")" \
  "$refresh/live_associations"
python3 reporting/vna_phase_c/report_refresh.py \
  "$baseline" "$refresh" "$refresh/report" --decisions "$refresh/live_associations"
```

Omit `--inventory-snapshot` to audit the directory as it exists at the
time of execution. A fresh capture can be obtained with
`PYTHONPATH=/cvmfs/mazzitel-personalrepo.infn.it/package/python3.9/site-packages /usr/bin/python3 reporting/vna_phase_b/capture_logbook.py OUTPUT.json`.
Raw paths, file digests, time provenance, fit trials and ODB snapshot
digests are preserved in the refresh directory. A missing ROOT product
can later acquire an EOR snapshot. Operational re-audits can therefore
add evidence even with a fixed measurement inventory and logbook.

The frozen replay matched the inventory and session files byte for byte.
All fit settings, fitted values, residuals, uncertainties, flags and
classification fields matched exactly. Only optimizer elapsed times
differed in the human-readable diagnostics. The comparison and replay
source hashes are recorded in `adaptive_replay_verification.json`.

## Documentation and environment checkpoint — 15 December 2026

The VNA documentation was consolidated on the synchronized `vna-calibration`
branch. The root README links to `docs/VNA_CALIBRATION.md`, and the Phase B and
Phase C directories now document every program and its actual interface. A
configurable CVMFS setup and dependency preflight were added in
`reporting/vna_environment.sh` and `reporting/vna_preflight.py`. The recommended
environment selects exactly one CVMFS repository and disables user-site and
temporary dependency fallbacks.

Post-publication verification on the CNAF host confirmed the development CVMFS
environment. Python 3.9.25, NumPy 2.0.2, iminuit 2.33.0, matplotlib 3.9.4,
uproot 5.6.9, Pillow 11.3.0, python-pptx 1.0.2, lxml 6.2.1, XlsxWriter 3.3.6,
typing-extensions 4.16.0 and gspread 6.2.1 all imported from the development
repository. The existing full preflight passed. `iminuit` and `lxml` CPython
3.9 x86-64 ELF extensions had no unresolved shared libraries. No temporary,
user-local or production-CVMFS dependency path was used. This establishes CVMFS
readiness for a targeted numerical-equivalence test, but does not itself claim
numerical equivalence. Functional preflight modes are not yet implemented.

The verified dependency manifest is `reporting/vna_dependencies.json`. The
historical `/tmp` paths remain provenance only. Scientific context is unchanged:
185 TWPA triplets, three FET references, 147 adaptive fits (92 validated, 55
questionable), and unresolved operational applicability, routing,
identifiability and absolute RF-to-ADC calibration.


## Repository cleanup checkpoint - pre-cleanup commit b91bf7c31382f43d3e846222ed6d3d4151043b84

The repository cleanup began from exact synchronized commit b91bf7c31382f43d3e846222ed6d3d4151043b84 on branch vna-calibration. The focused tree preserves VNA software, VNA-specific historical measurements and products, presentation material, ROOT/MIDAS readers, logbook dependency references, and external fitter provenance. Unrelated FLASH analysis sources and configuration were removed without rewriting Git history; they remain accessible through the original Git history and branches. The root entry point and operational tutorial now describe external paths, the CVMFS environment, and the known credential and reference-fitter exceptions. h5py 3.14.0 is available in development CVMFS, and the obsolete slide-deck temporary package fallback was removed; no CVMFS or scientific product was modified.

## Scientific output schema checkpoint — 16 December 2026

The VNA reporting software now normalizes archived fit records into a stable
explicit schema without recomputation or modification of historical products.
Chronology JSON/CSV, Phase C fit-configuration and comparison tables, and
calibration-to-run association products carry `f0_hz`, `loaded_q`, `q0`,
`beta1`, `beta2`, `chi2_ndof`, `fit_status` and `quality_flags`. Existing
identifiers and aliases (`f0_MHz`, `loaded_Q`, `status`, `flags`) are retained.
The values are recovered from archived `parameters` or adaptive
`selected.values`; missing values are represented explicitly rather than
silently inferred.

`fit_status` is distinct from association evidence status. `Q0` and `beta2`
depend on the fixed, mode-specific `beta1` convention adopted to remove the
exact model degeneracy, so they are not independently identifiable absolute
quantities. The current three-record CVMFS comparison uses the same archived
fields for its TM010/TM011/TM012 scalar records; no new fit is required to
populate them.


## Incremental updater checkpoint - 16 December 2026

The standalone `reporting/vna_fit.py` functionality is now exposed through the
non-interactive `reporting/vna_update.py` coordinator and
`reporting/vna_update.sh` launcher. The external SQLite database is
`/home/mazzitel/HFGW/analysis-work/vna-operational/vna.sqlite3`; it is outside
Git and uses WAL locking. Initialization imported 185 TWPA fit results, three
separate Run 680 FET references and 186 historical association rows without
refitting. The actual raw-directory dry-run found 207 new complete sessions, 40
pending measurements and no modified known inputs. No new fits were executed.

The updater stores complete numerical results and explicit scientific fields,
uses SHA-256 session keys and stable-file checks, persists each new fit before
association/export, and records temporal candidates separately from verified
operational applicability. Logbook failures are non-fatal. The 207 complete
sessions remain unprocessed pending explicit authorization for the fitting
backlog.

## Targeted CVMFS numerical-equivalence checkpoint — 16 December 2026

Using the development CVMFS environment and the existing `vna_fit.fit_paths`
implementation, the three authorized archived Phase C witness records were
recomputed for a scalar comparison only. No comparison files were written and
no historical products were changed.

| Record | Mode and archived classification | f0 difference | QL relative difference | chi2/ndof | Computed classification |
| --- | --- | ---: | ---: | --- | --- |
| `3e3199895a8f9970` | TM010, questionable | 0 Hz | 0% | 4.132966376656512 | questionable |
| `b1bff66906574ead` | TM011, validated | 0 Hz | 0% | 0.7008195866848098 | validated |
| `d82170dc08985170` | TM012, validated | 0 Hz | 0% | 0.4858821066384934 | validated |

The archived and computed values were: f0 = 8746926072.9805775 Hz and
QL = 22148.353574286753 for TM010; f0 = 8789707129.6654701 Hz and
QL = 22572.281848328341 for TM011; and f0 = 8848281328.1740208 Hz and
QL = 10588.086115956581 for TM012. Q0, beta1 and beta2 were explicitly not
included in this reported comparison. Covariance matrices, residual arrays,
optimizer trials and floating-point equality tests were also excluded.

The operational commands, using the configured default paths, are:

```bash
source reporting/vna_environment.sh development
python3 reporting/vna_update.py update --dry-run
python3 reporting/vna_update.py update
python3 reporting/vna_update.py status
python3 reporting/vna_update.py export
```

The previously executed actual-directory dry-run reported 185 already
processed calibrations, 207 new complete sessions, 40 pending measurements and
no modified known inputs. It performed no fits. The live `update` command and
cron activation remain intentionally unexecuted.


## MariaDB publication and Grafana checkpoint - 16 December 2026

A separate read-only publication layer is implemented in reporting/vna_publish.py.
It reads one SQLite snapshot and transactionally replaces four InnoDB products in
flash_vna, preserving scientific parameters, UTC timestamps, ambiguity flags,
errors, pending records, and association evidence. The launcher sources
development CVMFS, keeps its lock and UTC logs under the operational directory,
and uses an on-demand verified SSH tunnel through ~/.ssh/flash_psge.

The publisher now also exposes the fitted `abs12`, `abs21`, and `abs22`
coefficients in the three fit-bearing MariaDB products. They are recovered from
stored fit JSON without rerunning fits; missing values remain NULL. Existing
databases use the idempotent `reporting/mariadb/migrate_abs_coefficients.sql`
migration before the next publication.

The dashboard reporting/grafana/vna_dashboard.json is UTC, point-based,
completed-session-only, and defaults to 30 days. Counters and anomaly/pending
tables are database-wide; associations are temporal evidence, not verified
operational applicability. No MariaDB connection, dashboard deployment, SSH
connection, or publication cron activation has been performed.

## First live publication attempt — 17 December 2026

The operator initialized the four InnoDB tables in flash_vna on flash01 and
verified the dedicated vna_publisher account restricted to the flash_sql
subnet and SELECT/INSERT/UPDATE/DELETE on flash_vna. The global binary log
remained enabled. The PSGE dry run reported 406 chronological sessions,
23,784 run associations, 114 anomalies and 53 pending measurements.
The first live attempt connected to MariaDB but failed with error 1054
because the publisher used SQLite's first_seen/last_seen column names rather
than the destination's first_seen_utc/last_seen_utc. The publisher's exception
path rolls back the InnoDB transaction; actual remote row counts still need
verification. The mapping is corrected in software, without a schema migration.
The environment script no longer enables errexit/nounset/pipefail in a caller's
interactive shell. The SSH configuration example now matches the deployed
flash01-vna alias and internal mariadb endpoint. A successful live reload and
Grafana datasource/dashboard deployment remain to be verified.

## Live VNA publication and Grafana acceptance — 17 December 2026

The operator confirmed the corrected publisher succeeded against flash01, and the VNA dashboard and homepage navigation worked in Grafana. Flash01's read-only datasource was configured manually with its own restricted SQL account. See FLASH-HFGW/services commit 1f5b0b114719cf394ef62488b05f858bf5d45ab0 and docs/PSGE.md for deployed topology, credential boundaries and deployment-specific dashboard JSON. The previously reported 406/23784/114/53 counts are from a dry run; actual final SQL counts were not pasted in this checkpoint. The canonical dashboard remains in reporting/grafana; no scientific data or fitting code changed. No new cron activation was performed.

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

Phase C remains pending. Preserve the observed configuration boundaries
when evaluating candidate calibrations and carry unresolved interior
changes and acquisition selection forward. The original November
deck and all fit results remain preserved.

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

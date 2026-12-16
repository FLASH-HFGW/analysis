# VNA calibration tutorial

This tutorial is an operational index for a new collaborator. Commands are
read-only unless noted and do not imply permission to access a live logbook or
run a fit.

## Environment

Use Python 3.9 and select exactly one CVMFS repository:

    cd /home/mazzitel/HFGW/worktrees/vna-calibration
    source reporting/vna_environment.sh development
    python3 reporting/vna_preflight.py
    export PYTHONPATH="$PWD/reporting/vna_phase_b:$PWD/reporting/vna_phase_c:$PWD/reporting/vna_calibration_20261125:$PWD/reporting:$PWD/examples:$PYTHONPATH"

The development repository is /cvmfs/mazzitel-personalrepo.infn.it/; production
is /cvmfs/sft-flash.infn.it/. The package paths are
package/python3.9/site-packages and package/midas/python. The verified
development environment includes Python 3.9.25, NumPy 2.0.2, iminuit 2.33.0,
matplotlib 3.9.4, uproot 5.6.9, Pillow 11.3.0, python-pptx 1.0.2, lxml 6.2.1,
XlsxWriter 3.3.6, typing-extensions 4.16.0, gspread 6.2.1 and h5py 3.14.0.
The preflight fails if dependencies are missing, mixed between repositories,
loaded from user-site directories or loaded from temporary paths.

## Inputs and provenance

VNA traces are text files with 2001 rows on a common frequency grid and columns
frequency_hz, Re, Im. A measurement is identified as an S12/S21/S22 triplet;
FET references and TWPA measurements are kept distinct. Raw calibration data are
under /home/mazzitel/flash-data/data/LNF/calib; the December 4 archive is
/home/mazzitel/HFGW/analysis-work/vna-phase-c-refresh-20261204. ROOT v3.1 and
MIDAS endpoint data are external, including
/home/mazzitel/flash-data/analysis/autoreco/Run3 and the corresponding MIDAS area.
Do not copy data products into this repository.

The Phase B logbook helper uses the local credential filename hard-coded by
autoreco/googletool.py (/home/mazzitel/.logbook-478712-cffc1d289aa8.json) and a
spreadsheet key. It is an external, read-only operational dependency; credentials
are never committed. The reference fitter is external at
/home/mazzitel/HFGW/worktrees/run2-run3-pilot/comparison/root-pilot; its source
hashes are recorded in rf-calibration/source_hashes.json there and must be
checked before reproduction. The worktree is not modified here.

## Single-session fit

After sourcing the verified CVMFS environment, fit one complete S12/S21/S22
triplet directly from the command line:

    source reporting/vna_environment.sh development
    python3 reporting/vna_fit.py --mode TM010 \
      --s12 /path/to/S12cav_Mode1_YYYY-MM-DD_HH-MM-SS.txt \
      --s21 /path/to/S21cav_Mode1_YYYY-MM-DD_HH-MM-SS.txt \
      --s22 /path/to/S22cav_Mode1_YYYY-MM-DD_HH-MM-SS.txt

The command validates the three 2,001-row traces and their identical frequency
grid, then calls the existing adaptive.py and fitting.py implementation. It
prints f0, Q0, QL, beta1, beta2, q22, linewidth, separately defined amplitude
and energy decay times, chi2/ndof, status, flags and available formal errors.
Use --reference PATH to select the hash-checked external reference fitter.
Optional --plot FILE.png writes measured/fitted magnitudes and residuals;
optional --json FILE.json writes the complete numerical result and provenance.
Without either option, no output files are created.

The reported linewidth is f0/QL. The amplitude decay time is QL/(pi f0),
while the stored resonator energy decay time is QL/(2 pi f0); they differ by
factor two and must not be conflated. The adaptive implementation exposes
formal errors for f0 and QL; unavailable per-parameter errors are reported as
unavailable rather than inferred.

## Incremental automatic update

The operational database is outside Git at
`/home/mazzitel/HFGW/analysis-work/vna-operational/vna.sqlite3`. Bootstrap it
from the preserved archive without fitting:

    source reporting/vna_environment.sh development
    python3 reporting/vna_update.py init

Inspect the actual raw directory without changing the database or running fits:

    python3 reporting/vna_update.py update --dry-run

A real non-interactive update scans stable files, fits only new complete
sessions, commits each result immediately, attempts read-only logbook
association, and writes atomic CSV exports:

    python3 reporting/vna_update.py update
    python3 reporting/vna_update.py status
    python3 reporting/vna_update.py export

The database stores trace paths, timestamps, SHA-256 digests, session keys,
complete adaptive results, formal uncertainties, f0_hz, loaded_q, q0, beta1,
beta2, q22, chi2_ndof, fit status, quality flags, provenance, run timestamps
and temporal associations. Exports are `chronological_calibrations.csv`,
`run_calibrations.csv`, `fit_anomalies.csv` and `pending_measurements.csv`
under `analysis-work/vna-operational/exports/`. Historical FET references and
historical association evidence remain in separate tables and are never used
as operational TWPA associations. A temporal candidate uses the latest
completed calibration before run start; it is not proof of operational
applicability. Runs spanning the next calibration completion are flagged.

The launcher uses absolute paths, an exclusive lock and daily logs. A crontab
entry can be installed later by an operator (installation is intentionally not
performed by this repository task):

    */15 * * * * /home/mazzitel/HFGW/worktrees/vna-calibration/reporting/vna_update.sh

If logbook access fails, completed fits remain stored and association is retried
on the next update. Incomplete or unstable files remain pending. The updater
does not call `refresh.py`, which repeats previous adaptive fits, and this task
does not process the 207 newly discovered complete sessions.

## No-fit report reproduction

To reproduce the archived baseline report without fitting, use the existing
Phase B program and an output directory outside Git:

    python3 reporting/vna_phase_b/reproduce_baseline.py /tmp/vna-baseline-report

This consumes preserved inputs and writes a report; it does not call the adaptive
optimizer. For Phase C report refresh, use existing archived records and follow
the Phase C README. Do not call refresh merely to regenerate a report: its
current implementation repeats previous adaptive fits after inventory processing
and is not yet a strictly incremental workflow.

## Single-measurement fitting

A single fit is an explicit scientific operation. There is no separate fit CLI;
the implementation is imported from reporting/vna_phase_c/adaptive.py and called
by the Phase C workflow. A typical authorized driver constructs the archived
Fitter(reference), loads one trace triplet, and calls adaptive.fit(...) with the
preserved configuration, windows, bounds, weights and seed. Record input SHA-256
digests and source provenance first. Never use this example as permission to fit
new data.

## Archive refresh

The actual refresh interface is:

    python3 reporting/vna_phase_c/refresh.py WORK REFERENCE RAW DATABASE OUTPUT --inventory-snapshot INVENTORY_SNAPSHOT

The command processes the inventory and currently repeats earlier adaptive fits;
it is therefore a refresh/reproduction operation, not a strictly incremental
no-refit update. Preserve output in a fresh external directory and do not
overwrite the December 4 archive.

## Calibration-to-run association

The association workflow uses existing snapshots and archived results:

    python3 reporting/vna_phase_c/audit.py SNAPSHOT PHASE_B_WORK RAW OUTPUT
    python3 reporting/vna_phase_c/configurations.py INVENTORY ROOT_ARCHIVE OUTPUT
    python3 reporting/vna_phase_c/summarize.py INVENTORY CONFIGURATION
    python3 reporting/vna_phase_c/associate.py PHASE_B_DATABASE --decisions DECISIONS

Optional live_links.py support is for explicitly authorized read-only endpoint
inspection. Association evidence must distinguish direct links, configuration
evidence, temporal evidence and unresolved cases; it does not turn a calibration
into a certified absolute RF-to-ADC calibration.

## Scientific products

Chronology JSON/CSV, fit-configuration and comparison tables, calibration-to-run
association products, summaries and presentation exports preserve identifiers and
include f0_hz, loaded_q (QL), q0 (Q0), beta1, beta2, chi2_ndof, fit status and
quality flags. The implemented model reports resonance frequency f0, loaded QL,
intrinsic Q0, coupling coefficients beta1 and beta2, and delay tau. Q0 and beta2
depend on the fixed beta1 convention adopted to remove the exact model
degeneracy; they are not independently identifiable absolute quantities.

Do not run fits, refreshes, live logbook acquisition or report generation without
an authorized scientific task. Lightweight checks are safe:

    python3 reporting/vna_preflight.py
    git diff --check

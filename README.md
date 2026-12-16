# FLASH/QUAX VNA calibration

This branch is the focused home for the FLASH/QUAX VNA calibration workflow,
its reproducible software and VNA-specific historical products.

- [Scientific and operational overview](docs/VNA_CALIBRATION.md)
- [Copy-and-paste tutorial](docs/VNA_TUTORIAL.md)
- [Standalone single-session fitter](reporting/vna_fit.py)
- [Incremental updater](reporting/vna_update.py) and [cron launcher](reporting/vna_update.sh)
- [MariaDB publisher and tunnel launcher](docs/VNA_PUBLICATION.md)
- [Grafana dashboard](reporting/grafana/vna_dashboard.json)
- [Phase B software](reporting/vna_phase_b/README.md)
- [Phase C software](reporting/vna_phase_c/README.md)
- [Historical presentation and products](reporting/vna_calibration_20261125/README.md)
- [Phase C scientific change report](docs/VNA_PHASE_C_CHANGE_REPORT.md)

The recommended Python 3.9 environment is selected by
reporting/vna_environment.sh; run reporting/vna_preflight.py before using the
workflow. It selects one CVMFS repository, disables user-site packages and does
not use temporary dependency fallbacks. Measurements, archived results, raw
MIDAS data, ROOT/MIDAS endpoint data and logbook credentials remain outside
Git. The branch records their paths, hashes and provenance without claiming a
certified absolute RF-to-ADC calibration or universal run applicability.

## Incremental operation

The automatic coordinator is [reporting/vna_update.py](reporting/vna_update.py).
It uses the external SQLite database under
`/home/mazzitel/HFGW/analysis-work/vna-operational/`, never stores operational
data in Git, and does not change the historical archives. Run `init` once, use
`update --dry-run` to inspect discovery, and use `update` only when new fits are
authorized. The launcher
[reporting/vna_update.sh](reporting/vna_update.sh) adds an exclusive lock,
timestamped logging and development-CVMFS setup; it is not installed in cron.

The updater imports 185 TWPA results and three separate historical Run 680 FET
references. New sessions are keyed by the ordered S12/S21/S22 SHA-256 tuple.
Completed, questionable and failed results are persisted transactionally and
are not automatically refit.

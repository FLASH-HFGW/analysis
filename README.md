# FLASH/QUAX VNA calibration

This branch is the focused home for the FLASH/QUAX VNA calibration workflow,
its reproducible software and VNA-specific historical products.

- [Scientific and operational overview](docs/VNA_CALIBRATION.md)
- [Copy-and-paste tutorial](docs/VNA_TUTORIAL.md)
- [Standalone single-session fitter](reporting/vna_fit.py)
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

# FLASH/QUAX ROOT v3.2 Revision 5

## Status

Revision 5 is the configurable production consolidation. It is implemented in the active source path but has not yet been validated on a new real acquisition; no HTCondor job or RAW reconstruction is authorized by this change. Revision 4 Run 06753 remains the scientific baseline.

## Contract

The authoritative configuration is `config/root_v32_production.json`, schema `root-v32-production-5`, policy `3.2-production-revision5-configurable`. It retains the Revision 4 primary products: one-Hz bilateral run-averaged PSDs, exact streaming scalar statistics, distributions, covariance, matched-filter candidates and exact six-channel int16 ADC snippets, random-noise snippets, timing, calibration, VNA and provenance. ADC decoding is one sequential RAW pass.

One authoritative threshold list is `threshold.rms_multiples`, defaulting to `[5, 7, 9]` RMS and used for episode catalogs, counts, occupancy, aggregates, coincidence/background summaries and random-snippet overlap masks. The adaptive noise-rejection parameter remains an independent 3 RMS setting and is not an event threshold; matched-filter SNR defaults to 6. Threshold events never request ADC waveforms. ADC waveform retention is matched-only, with merged segment-clipped intervals and exact int16 samples.

The default Revision 5 output does not retain `BurstV32/tags`, `BurstV32/threshold_coincidences`, `BurstV32/threshold_clusters`, `BurstV32/threshold_parents`, or `BurstV32/coincidences`. No online cross-method, coincidence, cluster, parent, triple or time-shift products are computed or retained in active Revision 5; these analyses are reconstructed offline from primary catalogs and configuration. These derived associations remain reconstructable offline from the retained primary catalogs and configuration; statistics-only thresholds are not reconstructable as individual events.

## Operations

Production uses the CVMFS Python/dependency paths, disables user-site imports, retrieves RAW and publishes only the independently validated compact ROOT through the established IAM-T1/GFAL workflow. The native ROOT is an intermediate. Publication is collision-safe and verifies size plus supported ADLER32; no remote SHA-256 is claimed where GFAL exposes only ADLER32. Resource targets remain at most 4 GiB application RSS and 4 GiB temporary analysis storage excluding explicitly accounted RAW/final output.

Resolved configuration, original configuration digest, software Git commit, source-bundle SHA-256, RAW identity, schema and policy are recorded in ROOT/provenance and receipts. Run-dependent sampling and RF/LO values are resolved from BOR/acquisition metadata; they are not hardcoded.

## Verification status

Passed: existing focused Revision 3/4 suites, Revision 5 contract tests, syntax checks and `git diff --check`. The actual producer → projector → independent validator synthetic integration passes for the default and an alternative threshold list using ten 5 MHz production-sized callbacks, deterministic nonzero noise, boundary injections, one RAW decode pass, nonzero catalogs, exact snippets, random snippets, one-Hz PSD and inventory validation. No new real-data result is claimed.

## References

See [Revision 5 configuration reference](ROOT_V32_REVISION5_CONFIG.md), [operational checkpoint](ANALYSIS_CONTEXT.md), and the preserved historical record in `docs/development/ROOT_V32_HISTORY.md`.

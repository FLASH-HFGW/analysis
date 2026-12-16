# FLASH ROOT v3.2 — Operational Checkpoint

**Last updated:** 2026-12-16 (Europe/Rome)
**Status:** Stage 2 source-bundle layout and integrity correction committed and tested; no adaptive production ROOT has been validated or published.

## Authority and scope

- This file is the concise operational checkpoint. The complete chronological record is preserved in [ROOT_V32_HISTORY.md](development/ROOT_V32_HISTORY.md).
- The governing scientific specification is [FLASH_ROOT_v3.2 Revision 3](FLASH_ROOT_v3.2_proposta_rev3.md).
- Later decisions supersede contradictory historical instructions; historical evidence, paths, checksums and failure records remain unchanged in the archive.
- Current work is limited to the approved adaptive implementation and the two authorized jobs below. No other run is authorized.

## Current objectives and approved decisions

- Process exactly Runs 06753 and 06890 through the adaptive-causal-v1 Revision 3 pipeline.
- Decode RAW sequentially once, retain only required products, independently validate each compact ROOT, and publish only a validated production-compact ROOT to `Run3/v3.2`.
- Keep the validated scientific format and retention intent; do not reconstruct Run 05003 again.
- Native v3.1 anomaly processing is disabled for Revision 3 production. The six native anomaly trees are excluded from COMPACT.
- VNA records are diagnostic-only and must not alter templates, IFs, thresholds or event selection.

## Output contract

- Schema: `root-v32-production-3`; policy: `3.2-production-revision3-compact-v3-no-native-anomalies`.
- One final production-compact ROOT per run; native ROOT, if needed, is a temporary intermediate and is not published.
- Preserve metadata, BOR/EOR/ODB and calibration provenance, native statistics, timing/data quality, VNA information, PSDs, distributions, BurstV32 catalogs, coincidences/background and exact ADC references.
- Store two run-averaged bilateral PSD products per mode: archived 10 Hz mean PSD and power-conserving `305.17578125 Hz` (`fs/16384` at 5 MHz) mean PSD.
- Preserve exact six-channel `int16` ADC snippets and correct merged/shared interval references.

## Scientific retention and matched filtering

- Retain required 5/7-RMS threshold waveforms, matched-filter candidates, associations, coincidences and diagnostics; retain 3-RMS aggregates under the approved policy.
- Thresholds are strict 3/5/7-RMS exceedances; matched SNR threshold is 6; local maximum radius is 8 us.
- Template decay times are TM010/TM011 0.8 us and TM012 0.4 us; eight decay multiples.
- Coincidence windows are 1/2/3 us, primary 2 us, with eight time shifts.
- Event snippets use 16 us pre-trigger and 24 us post-trigger, six channels, exact integer samples.
- Random-noise snippets are 5,000 samples at 1 ms; Run 05003’s corrected policy retained 209 complete acquisition seconds, excluding the partial second.
- Excluded from Stage 2 COMPACT: `TM010/011/012/Anomalies/{episodes,population}`. All other required scientific products remain required.

## Adaptive-causal-v1 architecture

- `AdaptiveStreamer` decodes each block once, updates causal Welford noise state, runs the existing `ImpulseFilter`/`Episodes` logic, builds matched candidates and threshold catalog rows, and requests only selected intervals.
- `SelectedADCStore` is a bounded ring/request store for selected six-channel ADC data; it replaces full-acquisition replay and massive CandidateSpool staging.
- The adaptive branch uses bounded training, causal selection and exact `int16` storage. Existing deferred/CandidateSpool logic remains available when adaptive streaming is disabled for historical compatibility.
- Final spectra are accumulated without retaining per-second FFT/PSD products.
- Current configuration markers: `config_version=3.2.0-revision3-adaptive-causal-v1`, `adaptive_streaming=true`, `adaptive_selection_policy=adaptive-causal-v1`, `native_anomalies=false`, `max_scratch_gib=4`, sample rate 5 MHz, `mean_bin_hz=10`.

## Active implementation map

- `examples/analyze_midas_iq_v3.py`: `process`, `decode`, `measure`, coordinate/configuration callback.
- `examples/iq_adaptive_stream.py`: `SelectedADCStore`, `AdaptiveStreamer`.
- `examples/reconstruct_iq_v32_single.py`: `main`, `baseline`, `DeferredADC`, adaptive branch and provenance.
- `examples/reconstruct_iq_v32.py`: `scan`, `write_extension`, schema/provenance and selected-ADC fetch.
- `examples/iq_burst_filter.py`: `ImpulseFilter`, `Episodes`.
- `examples/iq_v32_catalog.py`: catalog association and retention mapping.
- `examples/iq_compact_spectra.py`: 10 Hz and 305.17578125 Hz run-averaged PSD construction.
- `campaign/root_v32/project_production_compact.py`: compact projection and provenance.
- `campaign/root_v32/validate_production_compact.py`: independent schema, retention, provenance and ADC validation.
- `campaign/root_v32/stage2_worker.py`: per-run diagnostics, child resource accounting, validation and compact-only GFAL publication.

## Verified results

- Run 05003 Stage 2 compact is independently validated: 224,189,458 bytes; SHA-256 `2dbaf62f126ccf064075284c6027c43aabe2d94b95b8810cf857a7fabea3be5c`; 96,101 intervals; 23,042,725 ADC rows; 209 random snippets; 272 matched candidates.
- Its immutable native input was 1,866,538,165 bytes, SHA-256 `aada1631f44ff1ba25136377949d302d8c39e4b7dd84547b0e5943c59a768257`.
- Focused adaptive/Revision 3/worker/validator suites: **38 tests, OK (1 skipped)**. The skip was the `/usr/bin/time`-dependent worker test unavailable in the submit-host sandbox. Syntax checks and `git diff --check` passed.
- Historical Run 05003 native measurements: about 1,628.90085 s, peak RSS 1,589,808 KiB, staging high-water 8,756,532,782 bytes; these are not adaptive measurements.

## Unvalidated implementation and current jobs

- `adaptive-causal-v1` has not yet been run against a full RAW acquisition; no output ROOT, validator result or publication result exists for it.
- Run 06753: HTCondor job **11579.0**, failed during native reconstruction.
- Run 06890: HTCondor job **11580.0**, failed during native reconstruction.
- Confirmed failure: reconstruct_iq_v32_single.py:418 passed the bound adaptive.consume method as the only callback; analyze_midas_iq_v3.py:251 therefore skipped configuration and the fail-fast guard raised RuntimeError: adaptive streamer was not configured before initialization.
- No compact ROOT, validator PASS, or GPFS publication was produced by either job.
- The jobs use the established T1 OAuth/CredMon mechanism, per-run diagnostics, 5,500 MB RAM, 120/80 GB Condor disk respectively, and compact-only publication. Do not claim completion from submission.

## Software provenance

- Verified Git software commit: `8ffb0f2bd7cc4a12b0fec877a72113f988e23e27` (source-bundle correction; pushed to `origin/experimental/root-v32`).
- Historical pre-fix adaptive source bundle: `.stage2-submit-20261215/source.tar.gz`; SHA-256 `20588818c0e771005cb52f08342582cafaeece3e9f503756f252ae06c988f00f`; do not reuse.
- Dependency bundle SHA-256: `a52f9d15b29cbcb0614ddda47c6f6757140c7cfa7d1d1ecfda7aed5256d8fc3a`.
- Git commit identity and source-bundle digests are distinct provenance fields; neither digest is a Git commit.
- Callback correction commit: a1ef06f (full commit is recorded by Git) is pushed to origin/experimental/root-v32. The pre-fix .stage2-submit-20261215/source.tar.gz must not be reused.

## Open issues and immediate next actions

- No full adaptive-causal-v1 reconstruction has completed successfully; no production ROOT, validator PASS, or GPFS result exists for Runs 06753/06890.
- Pilot evidence: HTCondor 11906.0 (Run 06753) and 11907.0 (Run 06890) passed source integrity, RAW download and RAW identity checks, then failed in native reconstruction with `ValueError: adaptive snippet interval fell outside bounded ADC ring` after 4.30 s and 5.53 s; peak RSS was approximately 334 MiB.
- Root cause and correction: `SelectedADCStore.feed()` truncated the ring without advancing `ring_start`, violating `ring_start + ring.shape[1] == end`. The corrected implementation flushes pending requests before truncation, rejects any request that would be evicted, and recomputes `ring_start` from the retained ring end.
- Pilot 06753 retry: HTCondor 11908.0 failed after 63.303 s at `SelectedADCStore.flush()` because `feed()` evicted the previous block before `_process()` registered a new near-boundary request. The correction now separates ingestion from `trim()`: `AdaptiveStreamer.consume()` detects and registers requests while the joined overlap is present, then flushes and evicts; coverage errors include segment, requested/available ranges, callback block size and pending count.
- Focused ring verification passed: exact six-channel `int16` identity across multiple rollovers and adjacent-block snippets, invariant checks, and explicit pending-coverage failure behavior. Callback blocks remain event-sized and are handled without changing ring capacity or scientific retention.
- The current Stage 2 worker automatically publishes a validated compact ROOT to its canonical destination. This behavior is unchanged but requires operational review before resubmission.
- The worker now also supports an explicit manifest-only mode, `publication_mode: "validation_only"`: it runs reconstruction, projection and validation, skips GFAL publication, records validation PASS/publication NOT_REQUESTED, retains the compact ROOT for HTCondor transfer, and removes RAW/native intermediates after receipt creation. Production publication remains unchanged.
- Prepare a new bundle only from a clean detached worktree at the exact committed Git snapshot below; do not reuse the pre-fix bundle.
- User will independently prepare manifests, run Condor dry-runs, and submit the pilot jobs. No submission is authorized by this checkpoint.

## Callback correction and reproducibility

- process() now accepts explicit on_adc_config and invokes it once, after BOR-derived mapping, ADC scale, sampling rate and RF/LO coordinates are available, before the first on_adc block.
- baseline() forwards the separate configuration callback; adaptive production passes adaptive.configure and adaptive.consume separately. Ordinary callbacks and the AdaptiveStreamer.consume() fail-fast guard remain intact.
- Focused verification after the correction: **45 tests, OK (1 skipped)**; /usr/bin/time-dependent worker test skipped because it is unavailable in the submit-host sandbox. py_compile and git diff --check passed.
- campaign/root_v32/build_source_bundle.py now refuses dirty worktrees and creates a repository-relative source.tar.gz, commit, and source.sha256 from exact committed HEAD. The worker verifies the manifest digest before extraction and re-verifies the archive/layout before execution. A source-bundle digest is never used as the Git commit.
- The fixed archive has repository-relative entries (examples/, config/, campaign/, autoreco/), matching the worker tar extraction convention; the erroneous source/source/ layout is rejected.
- Regression verification: 50 tests, OK (1 skipped), Python syntax checks, worker shell syntax, and git diff checks passed. The one skip is the /usr/bin/time-dependent worker test unavailable in the submit-host sandbox.

## Immutable packaging procedure

Use a unique output directory outside the packaging worktree:

    git worktree add --detach /home/mazzitel/HFGW/analysis-v32/.git-worktree-package-8ffb0f2 8ffb0f2bd7cc4a12b0fec877a72113f988e23e27
    /usr/bin/python3.9 /home/mazzitel/HFGW/analysis-v32/.git-worktree-package-8ffb0f2/campaign/root_v32/build_source_bundle.py /tmp/root-v32-bundle-8ffb0f2 --repo /home/mazzitel/HFGW/analysis-v32/.git-worktree-package-8ffb0f2
    cat /tmp/root-v32-bundle-8ffb0f2/commit
    cat /tmp/root-v32-bundle-8ffb0f2/source.sha256
    tar -tzf /tmp/root-v32-bundle-8ffb0f2/source.tar.gz | sed -n '1,20p'

The output directory must remain outside the detached worktree. The builder must report the full commit and archive SHA-256; place those exact values in each future manifest. Preserve existing diagnostic artifacts and do not modify existing ROOT products.

## Guardrails

No additional runs, RAW reconstructions, projections, code/configuration changes, ROOT modifications, deletion, Condor submissions, GPFS publication outside the two jobs, commits or pushes are authorized by this checkpoint.

# FLASH ROOT v3.2 — Operational Checkpoint

**Updated:** 2026-12-19 (Europe/Rome)
**Repository:** `/home/mazzitel/HFGW/analysis-v32`
**Branch:** `experimental/root-v32`
**Current committed snapshot:** `1d55e5b36ac2f9d4bc1178ee9b8cc348f856a569`

This is the concise operational checkpoint. The complete prior chronology is preserved in [ROOT_V32_HISTORY.md](development/ROOT_V32_HISTORY.md). The authoritative Revision 4 specification is [FLASH_ROOT_v3.2_proposta_rev4.md](FLASH_ROOT_v3.2_proposta_rev4.md); Revision 3 remains historical reference at [FLASH_ROOT_v3.2_proposta_rev3.md](FLASH_ROOT_v3.2_proposta_rev3.md). Later approved decisions supersede contradictory historical instructions.

## Current objective and decisions

Revision 4 consolidates the adaptive-causal-v1 production path: one sequential RAW decode, bounded memory and temporary state, one independently validated production-compact ROOT per run, and authenticated publication only after validation. No real RAW reconstruction, HTCondor submission, GPFS publication or prior ROOT modification has occurred in this Revision 4 implementation turn.

The active scientific identifiers are `root-v32-production-4` and `3.2-production-revision4-adaptive-causal-v1`. Native v3.1 anomaly computation remains disabled and all six native anomaly catalog families remain excluded. Threshold detection remains catalog-only for ADC retention: only matched-filter candidates request waveforms.

## Revision 4 output contract

- Complete one-second rectangular FFT windows; float64 accumulation and float32 archive.
- One run-averaged bilateral 1 Hz PSD per mode at the native frequency grid; archived 10 Hz and 305.17578125 Hz products are removed and derivable offline.
- Strict 3/5/7-RMS episode catalogs and aggregates, matched-filter candidates, associations, coincidences/background, distributions, covariance and metadata are retained.
- Matched-only ADC snippets are six-channel exact int16, nominally 16 microseconds pre-trigger plus 24 microseconds post-trigger, merged and segment-aware.
- One reproducible 5,000-sample random interval per complete acquisition second, with timing and overlap provenance.
- BOR/EOR/ODB, calibration, RF/LO/IF, VNA diagnostics, PPS/timing quality, RAW identity and software/configuration provenance are required.
- Target resources: at most 4 GiB application RSS and 4 GiB temporary analysis storage excluding RAW/final output; target typical size approximately 250 decimal MB.

## Active architecture and files

`examples/analyze_midas_iq_v3.py` (`process`, `decode`, `measure`) performs the single reader pass and invokes the explicit BOR-derived ADC configuration callback before ADC callbacks. `examples/iq_adaptive_stream.py` (`AdaptiveStreamer`, `SelectedADCStore`) performs causal training, threshold/matched detection and bounded exact-ADC retention. `examples/root_v32_revision3.py` (`Revision3Accumulator`) writes one-pass Revision 4 statistics/distributions. `examples/iq_compact_spectra.py` writes the native 1 Hz mean PSD.

`examples/reconstruct_iq_v32_single.py` (`baseline`, `main`) connects the callback, accumulator, ROOT serialization and provenance. `examples/reconstruct_iq_v32.py` (`scan`, `write_extension`) writes BurstV32 schema/catalogs. `campaign/root_v32/project_production_compact.py` projects matched-only snippets and preserves all threshold catalogs. `campaign/root_v32/validate_production_compact.py` independently checks schema, references, catalogs and exact ADC. `campaign/root_v32/stage2_worker.py` records child resource metrics and publishes only validated compact output; remote verification records supported ADLER32 metadata and never invents a remote SHA-256.

Historical deferred/CandidateSpool and v3.1 paths remain compatibility code, not the active Revision 4 path.

## Verified versus unvalidated

Verified historical baseline: Run 05003 Stage 2 compact is 224,189,458 bytes, SHA-256 `2dbaf62f126ccf064075284c6027c43aabe2d94b95b8810cf857a7fabea3be5c`, 96,101 intervals, 23,042,725 ADC rows, 209 random snippets and 272 matched candidates. Its native input is 1,866,538,165 bytes with SHA-256 `aada1631f44ff1ba25136377949d302d8c39e4b7dd84547b0e5943c59a768257`.

Latest real-data evidence: Run 06753 job 11909.0 completed adaptive native reconstruction in 902.334 seconds (CPU 823.073 seconds, peak RSS 3,207,536 KiB, native ROOT 156,843,935 bytes, 132 matched, zero threshold candidates, 26,532 retained ADC samples) but compact projection failed. Preserve `.stage2-submit-20261216-pilot03/results/run06753/` unchanged.

The Revision 4 implementation is not yet real-data validated. The synthetic/focused tests listed below are evidence of code contracts only, not production scientific acceptance.

## Known corrections embodied

- Completed `Episodes` rows are connected to bounded catalog sinks at `finish()`.
- Active adaptive callbacks feed `Revision3Accumulator`; the deferred replay is no longer required for active distributions.
- The bounded ADC ring retains joined overlap until detection registers requests, then flushes/trims with invariant and detailed coverage errors.
- Compact projection preserves all threshold records but retains ADC only for matched candidates under Revision 4.
- Worker publication compares verified remote size and supported ADLER32 fields, while the local compact SHA-256 remains the authoritative local identity.

## Test evidence

With the personal CVMFS Python paths, focused command:

```text
R3_REPO_ROOT=$PWD PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 PYTHONPATH=$PWD/examples:$PWD/campaign/root_v32:/cvmfs/mazzitel-personalrepo.infn.it/package/python3.9/site-packages:/cvmfs/mazzitel-personalrepo.infn.it/package/midas/python:/cvmfs/mazzitel-personalrepo.infn.it/FLASH/lib/flli python3 -m unittest -v examples.test_iq_adaptive_stream campaign.root_v32.test_validate_revision3 campaign.root_v32.test_stage2_worker_diagnostics
```

Result: **23 tests OK, 1 skipped** (the worker `/usr/bin/time`-dependent case is unavailable in this sandbox). The suite includes production-scale 5 MHz/1,048,576-sample ring boundaries, exact six-channel checks, baseline callback ordering, one-pass accumulator output and the Revision 4 no-10/305-PSD contract. `py_compile` and `git diff --check` pass. Configuration loading resolves schema `root-v32-production-4`, policy `3.2-production-revision4-adaptive-causal-v1`, digest `09d0a5a82a7c132320071d770b0c56ec31106ef3c33d9b61332d916528d54afd`.

## Jobs and provenance

Authorized historical jobs 11579.0 (Run 06753) and 11580.0 (Run 06890) failed during native reconstruction and must not be resubmitted by this task. No current jobs are authorized.

Git commit identity and source-bundle SHA-256 are separate fields. The Revision 4 software commit is `1d55e5b36ac2f9d4bc1178ee9b8cc348f856a569`; the next source bundle must be generated from this committed Revision 4 snapshot using the clean detached-worktree procedure in the historical record. Never package modified/untracked source under an existing commit identifier.

## Open issues and next actions

1. Complete a true end-to-end synthetic MIDAS test through the production entry point, including nonzero threshold catalogs, matched boundary signals, PPS/timing, ROOT inventory, one-pass counting and mocked publication collision/failure paths.
2. Add/verify R4-specific projector/validator fixtures against a complete synthetic ROOT, including all 3/5/7 catalogs and matched-only ADC references.
3. Keep the pushed snapshot as the sole packaging source; build the next bundle only from a clean detached worktree at this commit.
4. Only after explicit separate authorization should a real pilot be submitted.

No real RAW, HTCondor, GPFS or ROOT-file modification has been performed for Revision 4. The verified implementation is committed as `1d55e5b36ac2f9d4bc1178ee9b8cc348f856a569` and pushed to `origin/experimental/root-v32`. Existing diagnostic and staging directories remain preserved and untracked.

## Revision 4 acceptance follow-up

Three Revision 4 acceptance integration defects are corrected in the pending changes:

- `stage2_worker.py` now constructs validation without the invalid bare `--official` flag; the optional official reference remains available only when an explicit Path is supplied.
- Revision 4 compact projection remaps `parent_3rms` through the preserved complete threshold catalog instead of resetting it to `-1`.
- Revision 4 publication calls storage with strict identity mode. Existing and newly promoted destinations must match exact local size and ADLER32; the historical ROOT comparison fallback is not used.

Focused acceptance tests: **7 OK, 1 skipped**; full campaign discovery: **62 OK, 1 skipped**. Syntax, shell syntax and `git diff --check` pass. The skip is the existing `/usr/bin/time`-dependent diagnostic test unavailable in this sandbox.

A corrected deterministic synthetic acquisition was attempted through the actual producer path with ten 1,000,000-sample callbacks at 5 MHz (two complete seconds), nonzero Gaussian ADC noise, no event limit, boundary-crossing exponentially decaying injections, and the unchanged projector/validator. Unique preserved directories were `/tmp/root-v32-r4-e2e-2h966dnd/` and `/tmp/root-v32-r4-e2e-q8_jeer4/`. The first fixture was rejected by the fake reader constructor; the second reached the producer and wrote a baseline HDF5 of approximately 100 MB but the sandbox terminated the process before native ROOT finalization, with no Python traceback and no compact or validator result. Therefore nonzero threshold/matched catalogs, exact snippets, random catalog, full 1 Hz ROOT inventory and validator PASS are **not claimed** from this attempt. No production algorithm was changed to accommodate the fixture. A worker/UI environment with sufficient memory is required to complete this end-to-end acceptance test.


## Run 06753 Revision 4 validation and storage audit

The existing real-data files from HTCondor job 11910.0 were validated read-only; neither ROOT file was modified. Native input: `533750550` bytes, SHA-256 `4114fb486a7a9c2427f9f3d7a9650d351d45e67883cd4e7410a730689f516837`. Final compact: `363381892` bytes, SHA-256 `be678296996f10bc8c38cd2bcc5257efbf854a018ed42569e92b553677ba522d`.

The validator defect was that Revision 4 `expected_parents()` discarded `parent_3rms`; it now preserves and remaps those references, while historical Revision 3 continues to normalize them to `-1`. It validates candidate and parent bounds and requires each nonnegative Revision 4 parent to reference a same-mode, same-segment 3-RMS episode. The real native catalog had 9,745,338 in-bounds parent references, all semantically valid.

Corrected independent validation: **PASS**. Result: policy `3.2-production-revision4-adaptive-causal-v1`, 9,745,338 threshold rows, 132 matched candidates, 132 snippets, 26,532 retained event-ADC rows, 21 aggregate rows, live time `209.7152 s`. Regression suite: **13/13 PASS**; syntax and `git diff --check` pass.

Recorded job metrics: native reconstruction PASS, 2,058.496 s wall, peak RSS 4,313,192 KiB; compact projection PASS, 39.918 s wall, peak RSS 412,840 KiB; original failed validator 10.811 s wall, peak RSS 561,300 KiB. The corrected local validator completes successfully. The original failure record is preserved in `.stage2-submit-20261216-rev4-pilot01/results/run06753/`.

Read-only storage audit: 89 TTrees; total tree payload 363,047,827 compressed bytes / 2,269,936,904 uncompressed bytes. Dominant compressed categories are threshold/coincidence catalogs 299,858,580 bytes, run-averaged 1 Hz PSDs 49,810,223 bytes, random-noise ADC/catalog 9,457,774 bytes, and acquisition axes/metadata 2,943,244 bytes. The largest trees are `BurstV32/threshold` 146,597,978 bytes, `BurstV32/tags` 49,254,082, `BurstV32/threshold_coincidences` 42,720,214, `BurstV32/threshold_clusters` 31,323,937, and `BurstV32/threshold_parents` 21,746,628.

Threshold counts by mode (TM010/TM011/TM012) and RMS are: 3-RMS `5,811,049 / 1,516,088 / 2,260,663`; 5-RMS `149,519 / 1,309 / 5,467`; 7-RMS `1,240 / 0 / 3`. Each PSD has 5,000,000 float32 bins at 1 Hz from -2.5 MHz through +2,499,999 Hz. Timing contains 209 PPS and 209 SPGP records, 213 TGPS records, and 0 PPS waveforms; timing is indexed by received samples, sourced from SPGP, with `utc_quality=unanchored`, so absolute UTC/GPS precision is not asserted. Random retention is 209 catalog rows and 1,045,000 six-channel ADC samples; matched retention is 132 candidates, 132 snippets and 26,532 ADC rows.

The complete decreasing-size tree/branch inventory and metadata are in [/tmp/run06753-r4-storage-audit.json](/tmp/run06753-r4-storage-audit.json). The principal storage contributors are threshold/coincidence catalogs and the three derivable run-averaged PSD arrays; no scientific content was removed or recut by this audit.


## Revision 5 configurable-production checkpoint (2026-12-16)

Revision 5 active production changes are implemented in the working tree; no real RAW reconstruction, HTCondor submission, GPFS publication or ROOT modification was performed. The validated Revision 4 Run 06753 baseline remains preserved (compact 363381892 bytes; SHA-256 `be678296996f10bc8c38cd2bcc5257efbf854a018ed42569e92b553677ba522d`).

The authoritative configuration is `config/root_v32_production.json` (`root-v32-production-5`, policy `3.2-production-revision5-configurable`). It now has one threshold list, `threshold.rms_multiples=[5,7,9]`; all active threshold catalogs, aggregates, overlap masks and association summaries consume that list. Adaptive noise rejection remains a separate 3 RMS parameter. Arbitrary sorted positive lists, including `[3,5,7]`, `[5,7,9]`, `[4,6,8,10]` and a single threshold, are validated without source changes.

Active production is single-pass adaptive streaming: CVMFS supplies Python and external dependencies; no `deps.tar.gz` is created, transferred, extracted or used. The worker resolves Python, module, certificate, CVMFS paths, GFAL retry/timeout and storage destination from the authoritative configuration. Only validated compact ROOT is published in production mode; validation-only mode remains explicit. The submission generator `campaign/root_v32/generate_submission.py` builds from a clean committed source snapshot and generates manifests/submit files without submitting jobs.

The output contract retains one-Hz bilateral run-averaged PSDs, exact streaming statistics/distributions/covariance, configured threshold and matched primary catalogs, aggregate coincidence/background products, exact matched six-channel int16 snippets, random snippets, timing, metadata, VNA/calibration and provenance. Active R5 omits individual `tags`, `threshold_coincidences`, `threshold_clusters`, `threshold_parents` and `coincidences`; offline reconstruction remains available from primary catalogs and archived configuration. The native ROOT is an intermediate.

Verified focused tests: adaptive/configuration tests 12/12 OK; actual producer → projector → independent validator synthetic integration 1/1 OK, run twice with default `[5,7,9]` and alternative `[4,6,8,10]`. Each case used ten 1,000,000-sample callbacks at 5 MHz (five complete one-second FFT windows), deterministic nonzero Gaussian six-channel noise, boundary injections, 1 RAW decode pass, nonzero threshold and matched catalogs, exact retained ADC, random snippets, 1-Hz PSD and R5 inventory validation. Measured synthetic producer wall time was about 13–18 s per case and peak RSS about 1.0–1.2 GiB; no real-data acceptance is inferred.

The full relevant suite and source-bundle tests must be rerun with the personal CVMFS paths; the prior local attempt without those paths failed imports and is not a production result. Remaining work is configuration-consumption review, mocked worker/GFAL failure/collision coverage, final documentation review, selective commit and push. No real jobs are authorized by this task.

Detailed specification: `docs/FLASH_ROOT_v3.2_proposta_rev5.md`; configuration mapping: `docs/ROOT_V32_REVISION5_CONFIG.md`; complete historical evidence: `docs/development/ROOT_V32_HISTORY.md`.


## Revision 5 configuration/publication audit follow-up (2026-12-17)

Corrected the active Revision 5 worker contract without changing scientific selection: the transferred `run-config.json` is authoritative, its canonical run-resolved SHA-256 is checked before RAW retrieval, the original and resolved configuration identities are recorded, and run/resource/digest mismatches fail closed. The generator now explicitly supports `production` and `validation_only`; the source configuration is no longer read as the worker runtime configuration.

Configured CNAF storage is now explicit: endpoint `davs://xfer-archive.cr.cnaf.infn.it:8443`, RAW directory `flash/data/LNF`, and production directory `flash/analysis/autoreco/Run3/v3.2`. The generated Run 06753 destination is `davs://xfer-archive.cr.cnaf.infn.it:8443/flash/analysis/autoreco/Run3/v3.2/run06753_iq_v3.2.root`. Strict size/ADLER32 verification, atomic promotion and collision rejection remain active; local SHA-256 is kept distinct from remote ADLER32.

Threshold coincidence aggregates now include an explicit RMS tier and calculate threshold-threshold counts independently per configured threshold; matched-involving rows use tier `-1`. Random interval annotations are derived from the actual threshold and matched catalogs, while exact six-channel int16 payload retention and one complete-second interval policy remain unchanged. The Revision 5 validator now compares preserved scientific TTrees/TObjStrings (including timing, PSD/statistics/calibration metadata) and validates random catalog offsets and payloads, in addition to retained event references.

Verification: `campaign.root_v32.test_revision5_operational` **4/4 PASS**; combined focused suite (`test_revision5_contract`, synthetic E2E, operational, source bundle, compact projector, storage, validator and worker diagnostics) **44 PASS, 1 skipped**. Synthetic E2E ran default `[5,7,9]` and alternative `[4,6,8,10]`, with nonzero threshold/matched catalogs, exact ADC/random payloads, 1 Hz PSD and one-pass synthetic decoding. No real RAW, HTCondor job, GPFS publication or ROOT modification was performed.

Dry submission verification completed from clean detached worktree commit `a6fb0f7b7809569df70148f52474889fd13ecab5`: `/tmp/root-v32-r5-dryrun-06753/`. It contains production-mode `job.json`, transferred `run-config.json` with run 6753, matching resolved digest `e09251a8f021ab82b0d68758bdbb36f0cb235f568c41fde5c3470ffafcd54c84`, source archive SHA-256 `b320e245520e4a734e58e16b0be35c2b339e2d86145f415ef4a5a05e98b334bf`, and no nested `source/source/` directory. No submit, RAW download or publication was performed. No real-data acceptance is claimed.


## Revision 5 offline-coincidence production decision (2026-12-17)

Active Revision 5 production no longer computes or serializes inter-mode coincidences, coincidence aggregates, triples, clusters, time-shift backgrounds or cross-method association catalogs. Primary threshold and matched catalogs remain complete and are the inputs for offline reconstruction. The former coincidence settings are now explicitly under `offline_analysis`; they are not consumed by production reconstruction. Historical Revision 3/4 paths remain available.

The random-snippet validator now accepts intervals spanning contiguous callbacks and rejects genuine segment gaps. Regression coverage uses the exact Run 06753 interval `[987755475, 987760475)` crossing callback boundary `987758592`, plus a one-sample discontinuity case.

Verification after this change: broader Revision 5 suite **45 PASS, 1 skipped**; synthetic producer-projector-validator integration passed for default `[5,7,9]` and alternative `[4,6,8,10]`. Synthetic outputs contained nonzero threshold/matched catalogs, exact ADC/random payloads, 1 Hz PSD and no online coincidence-derived objects. No real RAW, HTCondor, GPFS or existing ROOT file was accessed or modified.


## Shared HTCondor configuration audit (2026-12-17)

Added the versioned authoritative deployment file config/htcondor.json (schema flash-htcondor-v1). It records the established schedd condor.psge.cloud.infn.it, CredMon OAuth service t1, exact permissions profile,email,openid,offline_access, credential filename t1.use, and transfer policy YES/ON_EXIT; it contains no token or secret. campaign/htcondor_config.py validates it, renders common submit directives, computes its canonical SHA-256, and archives resolved settings.

Active Revision 5, scheduler, autoreco/noise, repair, thermometer and promotion paths now consume the shared loader. Generated submission directories include htcondor-resolved.json and a config digest/ClassAd. Python and shell credential consumers resolve the configured credential filename; the Stage 2 worker uses the bundled source configuration. Static examples/htc/submit*.sub files remain manual historical examples and were not treated as active generators. A repository audit also identified examples/noise_temperature_pilot.py, examples/thermometers_batch.py, autoreco/repair_noise_continuity.py and campaign/root_v32/promote_canonical.py as credential/submission consumers.

Verification: Python compilation and shell syntax checks pass. Shared-config regression tests: **2/2 PASS**. Combined shared-config, Revision 5 operational and thermometer generator tests: **12/12 PASS** (one existing autoreco noise assertion is not included in this result because it checks a pre-existing script-content expectation; one broader autoreco test also requires unavailable h5py in the UI interpreter). No HTCondor jobs were submitted, no credentials were changed, and no RAW/ROOT/GPFS operation was performed.

Next actions: run the full relevant suites in the production CVMFS environment, inspect generated OAuth/transfer directives and archived digests, then selectively commit and push.


## Revision 5 production pilots and scientific inspector (2026-12-19)

Revision 5 production successfully produced and published the final compact ROOT products for Runs 06753 and 06890. The production files are read-only analysis inputs:

- Run 06753: `66,007,659` bytes, SHA-256 `63cb33d0e5b78500550dc48f84b1234c349e0887acbea8c7ed3773b40285e892`; 157,538 threshold rows and 132 matched candidates.
- Run 06890: `66,359,327` bytes, SHA-256 `97ca6164a04d717e858b588abf499cf281d2fee3fb7debd8a3091491e6f43b7a`; 168,682 threshold rows and 248 matched candidates.

Both files contain 5 MHz acquisition data, 209.7152 s acquisition live time, 209.0 s spectral exposure, 5,000,000-bin native bilateral 1 Hz PSDs per mode and 209 random snippets. Acquisition live time is derived from `Timing/digitizer_events.samples / fs`; spectral exposure is derived independently from `spectral_psd.samples_used / fs`. Event rates use acquisition live time. PPS/absolute UTC remains explicitly unanchored: the missing PPS records are a confirmed upstream DAQ block-boundary issue affecting 22 runs, including historical v3.1 files, and are not corrected by this analysis work.

`examples/inspect_root_v32.py` now provides the focused scientific report workflow. The separate analysis configuration is `config/inspect_root_v32.json`; it controls display PSD rebins (10 Hz, 100 Hz and fs/16384), default ±500 kHz zoom, offline coordinate coincidence windows and matched-event detail count. Reports generated read-only on 2026-12-19:

- Run 06753: [`report.html`](/tmp/flash-root-v32-analysis-20261219-final/run06753/report.html) (43 figures; 132 matched candidates; 2,219,892 KiB peak RSS in the first run, 880,408 KiB after display downsampling).
- Run 06890: [`report.html`](/tmp/flash-root-v32-analysis-20261219-final/run06890/report.html) (43 figures; 248 matched candidates; 876,080 KiB peak RSS).

The reports recover the six-channel ADC scale (`6.103608758678569e-05 V/count`), 5 MHz sampling, channel pairs `[0,1]`, `[2,3]`, `[4,5]`, `I-iQhardware`, embedded BOR/EOR/ODB, LO/TWPA and thermometer metadata, all three embedded VNA fit records, native PSD axes and stored histograms. VNA QL and decay times are labeled derived where supported; no VNA value changes production templates or event selection. Optional W/Hz, dBm/Hz and noise-temperature conversion remains disabled unless explicit resistance, gain and I/Q power-factor values are supplied in the analysis configuration.

Representative report results: Run 06753 native PSD integrated RMS is 32.987 mV, 22.839 mV and 10.724 mV for TM010/TM011/TM012; Run 06890 is 32.592 mV, 23.062 mV and 9.742 mV. All native PSDs have 5,000,000 finite positive bins; 10 Hz, 100 Hz and 305.17578125 Hz rebins conserve integrated power to approximately 1.2e-15 relative error or better. The matched browser ranks all candidates and uses exact retained ADC offsets; offline coincidence summaries use segment/sample coordinates, never shared snippet IDs, and do not claim statistical significance.

Focused inspector tests: `campaign.root_v32.test_inspect_root_v32`, **4/4 PASS**; `py_compile` and `git diff --check` PASS. No RAW, projection, publication, production ROOT or HTCondor operation was performed by the inspector. Existing production ROOT files and all prior diagnostic artifacts remain unchanged.

## Parallel Revision 5 autoreco stream (2026-12-21)

Revision 5 real-data pilots for Runs 06753 and 06890 are complete, independently validated and published to GPFS under `flash/analysis/autoreco/Run3/v3.2/`. The v3.1 autoreco workflow remains authoritative and unchanged.

A separate v3.2 scheduling lane is implemented in `autoreco/run3_v32_cycle.py`, configured by `config/autoreco_run3_v32.json`, and invoked manually through `autoreco/run_autoreco_v32_configured.sh`. It reuses `campaign/root_v32/generate_submission.py` and the validated `campaign/root_v32/stage2_worker.sh`/worker. It has separate runtime state, per-run attempts, locks, logs and retry accounting; it never reads or writes v3.1 `reco_done`, `reco_version` or `reco_output_path` fields.

The lane defaults to disabled, activation boundary 6753, no historical backfill, maximum 10 concurrent jobs and maximum 10 submissions per cycle. It discovers released RAW rows independently of v3.1 completion, checks existing v3.2 destinations, avoids duplicate active/state attempts, and skips existing products for reconciliation rather than overwriting them. Notifications use the existing `Notifier` with a distinct `autoreco-v32` incident prefix.

RAW identity is fail-closed. The authoritative manifest source is the remote GFAL endpoint: `gfal-stat` supplies size and `gfal-sum SHA256` plus `gfal-sum ADLER32` supply checksums. If remote SHA-256 is unsupported or unavailable, the run is blocked; no checksum is invented and no weaker identity is substituted. The worker still verifies the downloaded RAW against the transferred SHA-256 manifest and publishes only the independently validated compact ROOT through the existing atomic size/ADLER32 workflow.

The read-only dry-run performs no local runtime or lock writes. It reports eligible runs, v3.1 fields for audit only, v3.2 active jobs/state, existing products, checksum blockers, proposed submissions and exact v3.2 destinations. No active cron entry was modified and no job was submitted by this change.

Focused tests: new v3.2 scheduler suite **6/6 PASS**; existing autoreco suite **38/38 PASS**; syntax, shell syntax and `git diff --check` pass. The no-network fixture dry-run correctly refused to propose a job when remote identity checks were disabled.

Operator commands:

```bash
# Read-only production-host dry-run; requires the existing CredMon credential for GFAL queries.
export AUTORECO_V32_CONFIG=/home/mazzitel/HFGW/analysis/config/autoreco_run3_v32.json
/home/mazzitel/HFGW/analysis/autoreco/run_autoreco_v32_configured.sh --dry-run

# Prepare an activation copy outside Git, review/edit its range and limits, then enable it explicitly.
cp /home/mazzitel/HFGW/analysis/config/autoreco_run3_v32.json /home/mazzitel/analysis-runtime/autoreco/run3_v32.json
python3 -c 'import json; from pathlib import Path; p=Path("/home/mazzitel/analysis-runtime/autoreco/run3_v32.json"); x=json.loads(p.read_text()); x["enabled"]=True; p.write_text(json.dumps(x, indent=2)+"\\n")'
export AUTORECO_V32_CONFIG=/home/mazzitel/analysis-runtime/autoreco/run3_v32.json
/home/mazzitel/HFGW/analysis/autoreco/run_autoreco_v32_configured.sh --dry-run
# Only after reviewing that output:
/home/mazzitel/HFGW/analysis/autoreco/run_autoreco_v32_configured.sh --activate
```

Activation is deliberately separate from the existing v3.1 cron and does not enable historical backfill unless the copied runtime configuration explicitly sets `historical_backfill=true`.

## v3.2 autoreco scheduler integration correction (2026-12-21)

Reviewed commit `a1ca25718ac7ab31c03413e8674365f80f6143ea` without changing the v3.1 autoreco workflow, scientific reconstruction, ROOT files, cron or production state. The v3.2 scheduler now uses activation boundary/run minimum `9667`, derived from the live logbook as the first released run currently pending reconstruction (`09664`–`09666` are already marked v3.1 complete; `09667` is the first released `reco_done=0` row observed). `historical_backfill` remains false and the v3.2 lane remains disabled. This is scheduler evidence, not a change to the v3.1 boundary.

Operational corrections implemented in `autoreco/run3_v32_cycle.py`: the RAW object passed to `write_job()` is exactly `{url, bytes, sha256, adler32}`; checksum provenance is recorded separately in scheduler state/provenance. HTCondor queries use the shared configured schedd `condor.psge.cloud.infn.it` and `-json`; queue failures fail closed. The planner counts all queued v3.2 jobs before applying the global limit of 10, reconciles durable attempts through `condor_q`, `condor_history`, `condor_transfer_data`, production receipt validation, terminal states and bounded retry exhaustion, and persists reconciliation state only in activation mode. Existing products are reconciled/skipped; incompatible or unavailable remote identity is never treated as absent.

Verification: the focused scheduler/lifecycle suite passes `12/12`; the existing autoreco suite passes `45/45`. Python syntax checks pass. The live read-only dry-run completed with `queue_ok=true`, `active_v32_jobs=0`, configured limit `10`, six candidate rows at/after run `09667`, and zero proposed submissions. All six were fail-closed as `remote_product_query_failed` because `_CONDOR_CREDS` is unavailable in this UI environment; no runtime state, queue, RAW or GPFS object was modified.

Deployment audit: the active v3.1 deployment remains `/home/mazzitel/HFGW/analysis/autoreco/run_autoreco_cron_configured.sh` and was not changed. The deployed v3.2 source/launcher/config files are not present in that checkout, so v3.2 activation requires a separate reviewed deployment of the committed scheduler and launcher; no activation is safe before that. CVMFS import audit under `/usr/bin/python3.9` succeeded for numpy 2.0.2, scipy 1.13.1, uproot 5.6.9, h5py 3.14.0, cramjam 2.11.0, midas and gspread. The read-only GFAL SHA-256 probe for `run09664.mid.gz` could not execute because `_CONDOR_CREDS` is absent; no SHA-256 support claim is made.

Immediate next actions: deploy the committed v3.2 scheduler/config/launcher through the established controlled path, provision/use the existing CredMon `t1` credential, rerun the read-only dry-run, inspect remote SHA-256 capability, and review its proposed destinations before enabling the independent v3.2 switch. Do not modify the v3.1 cron or start historical backfill.

## v3.2 scheduler deployment blockers and archive policy (2026-12-21)

The v3.2 launcher now resolves its own Git repository from the launcher path, sets repository-local import paths plus the approved CVMFS paths, disables user-site imports, and executes `/usr/bin/python3.9`. The v3.1 checkout and cron remain untouched. Production submission packaging now creates a detached worktree from committed `HEAD` under local runtime storage; dirty source and operational worktrees are neither staged nor packaged. Submission intent is persisted before bundle generation/submission, `condor_submit` uses the shared configured schedd, and each attempt carries a unique `FlashV32Attempt` ClassAd.

Scheduler-side archive policy is explicit: `/home/mazzitel/flash-data` is accessed read-only by the submit-host scheduler for RAW inventory, cached RAW SHA-256/ADLER32/size identities, and existing ROOT identity checks. Cache/state/logs remain under local runtime storage. Workers never receive or access this mount; worker RAW retrieval and ROOT publication remain authenticated GFAL operations. The scheduler verifies the archive mount exists and records its access mode. The mount may be `ro` or `rw` on the UI host, but this lane has an explicit no-direct-write contract: archive helpers only stat/read/hash; all scheduler state, logs and identity caches are local runtime files, and runtime paths under `/home/mazzitel/flash-data` are rejected. Workers never receive or access this mount; worker RAW retrieval and ROOT publication remain authenticated GFAL operations.

Completed Condor jobs that remain in `condor_q` with `JobStatus=4` are now treated as terminal successes: receipts are retrieved with `condor_transfer_data`, validated against the production destination and local size/ADLER32 identity, and the durable state is closed as `verified`.

Focused verification after these changes: scheduler/lifecycle suite `15/15 PASS`; full autoreco suite `48/48 PASS`; Revision 5 operational/source-bundle suites `10/10 PASS`; Python syntax, shell syntax and `git diff --check` pass.

Historical live status: an earlier dry-run was blocked by the then-required `ro` check when the escalated UI environment reported `rw,nosuid,nodev,relatime,user_id=1002,group_id=1003`; no RAW identities were accepted in that earlier attempt. The policy is now corrected to allow the mount mode while forbidding direct writes by this lane.

Current operational action: rerun/review the full live dry-run on the actual UI host with the existing CredMon credential, then inspect actual RAW identities, existing outputs and proposed destinations. Do not modify the v3.1 cron or enable v3.2 until that review passes.
## v3.2 autoreco logbook and notification isolation (2026-12-21)

The v3.2 scheduler now reuses the existing Google Sheets service-account/logbook and Discord `notify.py`/webhook infrastructure without touching the v3.1 lane. After a durable attempt has a validated production receipt (`validation=PASS`, `publication=PASS`, canonical URL, size and ADLER32 match), activation reconciles only these independent fields, idempotently: `reco_v32_done`, `reco_v32_version`, and `reco_v32_output_path`. It never writes `reco_done`, `reco_version` or `reco_output_path`; dry-run never opens or updates the Sheet.

Notification state is local and v3.2-specific (`discord-notifications-v32.json`) with the `autoreco-v32` incident prefix, preserving deduplication separately from v3.1. Failure diagnostics are sanitized through the existing notifier helpers; recognized HTCondor IAM authorization URLs are preserved as actionable links, while tokens and arbitrary log text are not sent. Recovery notifications clear the matching v3.2 incident only after verified publication. `condor_submit` stderr/stdout is retained in the failure message so an authorization challenge can be surfaced safely.

Focused v3.2 scheduler/lifecycle tests: **19/19 PASS**; Python syntax and `git diff --check` pass. The archive RW policy and runtime guard are covered by regression tests. No v3.1 deployment, production ROOT, job, GPFS object or cron entry was modified.

The 2026-12-21 live dry-run accepted the RW mount and populated 27 cached RAW identities before the external queue/product phase stopped responding; it was interrupted without submissions or notifications. Rerun it once on the UI host after confirming the configured schedd responds.

## v3.2 scheduler planning optimization (2026-12-21)

The v3.2 planning phase now uses configurable positive timeouts for `findmnt`, HTCondor queue/history queries, transfer retrieval and submission (`config/autoreco_run3_v32.json`, schema `flash-autoreco-v32-scheduler-v1`). External operations emit elapsed-time progress records to stderr and include the run number where applicable.

Planning order is fail-closed and deliberately avoids unnecessary large-file reads: it verifies the archive mount and HTCondor queue first, reconciles durable v3.2 attempts, counts all active v3.2 jobs, checks existing v3.2 products and per-run active/state occupancy, then applies the submission limits. RAW identities are computed only for runs that are actually selected for submission. Each uncached RAW identity is produced by one streaming read updating SHA-256 and ADLER32 together; the persistent local identity cache is reused when size and mtime match. No scheduler operation writes to `/home/mazzitel/flash-data`; workers continue to use authenticated GFAL for RAW transfer and compact publication.

Live read-only dry-run result: `queue_ok=true`, `active_v32_jobs=0`, configured `max_active=10`, archive mount verified (`rw` on this host, with direct writes forbidden), ten proposed submissions (`09667`–`09676`) and later rows marked `not_submitted_limit` without RAW hashing. The ten selected RAW identities were cache hits and were reported with exact size, SHA-256 and ADLER32; all inspected v3.2 destination products were absent. No job, notification, RAW file, ROOT file or GPFS object was modified.

Focused scheduler regression suite: **21/21 PASS**; Python syntax, shell syntax and `git diff --check` pass. The v3.1 workflow, scientific settings, Google Sheets reconciliation and Discord notification paths are unchanged. Production remains disabled until the operator reviews the dry-run and explicitly enables a reviewed runtime configuration copy.

## Closing operational and scientific checkpoint — 2026-12-21

**Resume from this section first.** Earlier sections document historical development and may contain superseded settings or blocked deployment states. Production science remains Revision 5; no further changes to event selection, FFT normalization, timing, matched templates, or ROOT schema are proposed before the next scientific review.

### Verified production state

- Scheduler/software baseline: `87ebfdddbad9eb11a1e76f443e0420da04104806` on `experimental/root-v32`. Successful real dry-run: queue inspection PASS, 0 initially active v3.2 jobs, 10 selected with cached exact RAW SHA-256/ADLER32/size, no existing v3.2 products for selected runs. Scheduler tests 21/21 PASS; CVMFS-only environment.
- First activation on the UI submitted runs 09667–09676, clusters 13351–13360, all ten `JobStatus=4`, `ExitCode=0`. All ten compact ROOTs appeared at the canonical GPFS location; sizes 64,347,156–65,553,881 bytes. Two earlier pilot products 06753 and 06890 are preserved.
- Second real activation: retrieved ten worker receipts using `condor_transfer_data`; all ten durable states `verified`, `validation=PASS`, `publication=PASS`, existing archive identities present. Google Sheets reconciliation reported `{"errors":[],"skipped":0,"updated":10}`, creating independent columns `reco_v32_done`, `reco_v32_version`, `reco_v32_output_path` (columns 19–21). Then successfully submitted ten further runs 09677–09686. Do not infer completion of these ten from submission alone.
- Evidence: operator terminal transcript in project Library `Pasted text(1).txt` (libfile_79cd0f1119e08191ae9bd8baee0a3967). It contains the full second-cycle plan and reconciliation evidence. The v3.1 production workflow was intentionally left unchanged; some v3.2 verified runs had v3.1 reconstructions still pending, demonstrating independent eligibility.
- User subsequently proposed/approved operational JSON with `enabled=true`, `activation_boundary=9667`, `historical_backfill=true`, `run_min=6753`, `run_max=null`, `max_active=40`, `max_submit_per_cycle=40`, `max_attempts=2`, `retry_days=7`. User reports 50 nodes available; actual concurrent job slots and contention with v3.1 need monitoring. The actual saved runtime configuration and installed crontab were not independently inspected after this change; verify on UI before assuming the backfill is running. Scheduler sorts by run number, so historical recovery may delay newer runs. At a mean 42.8 min/job, 3,000 eligible jobs are theoretically ~53.5 hours at 40 continuously running slots, excluding contention, queue and staging overhead. About 195 GB compact ROOT output at 65 MB/run; actual eligible count depends on logbook/released RAW/existing products.

### Current deployment and configuration — authoritative paths

- v3.1 checkout: `/home/mazzitel/HFGW/analysis`; do not replace or alter its cron, fields or scientific configuration.
- v3.2 checkout: `/home/mazzitel/HFGW/analysis-v32` (separate branch/worktree). Launcher `autoreco/run_autoreco_v32_configured.sh`.
- Live scheduler settings: `/home/mazzitel/analysis-runtime/autoreco/run3_v32.json` (runtime copy of tracked `config/autoreco_run3_v32.json`). Local state, per-attempt manifests/receipts, notification state, cached RAW identities and logs under `/home/mazzitel/analysis-runtime/autoreco/Run3-v32/`.
- Scientific production: `config/root_v32_production.json` (schema `root-v32-production-5`). Scheduler packages it from a clean detached snapshot of committed HEAD, not arbitrary unstaged changes. A scientific settings change must be explicitly tested and committed; per-job resolved `run-config.json`, source commit and hashes are preserved.
- Scientific analysis/report: `config/inspect_root_v32.json` and `examples/inspect_root_v32.py`; pre-existing inspector/config edits may still be unstaged. Do not stage unrelated changes or diagnostic artifacts.
- Shared HTCondor `config/htcondor.json`: schedd `condor.psge.cloud.infn.it`, OAuth service `t1`, permissions `profile,email,openid,offline_access`, `YES/ON_EXIT`.
- **Mandatory storage policy:** scheduler may only read/stat/hash the mounted archive `/home/mazzitel/flash-data` (mount may be rw); never create, modify, rename or remove via this mount. Workers must not access the mount. RAW retrieval and all remote publication via authenticated GFAL only, size/SHA-256 verification of downloaded RAW, independent compact validator, atomic promotion and verified size/ADLER32; never silently overwrite existing incompatible products. Canonical remote: `davs://xfer-archive.cr.cnaf.infn.it:8443/flash/analysis/autoreco/Run3/v3.2/runNNNNN_iq_v3.2.root`.
- Scheduler reads released rows from Google Sheets, writes only the three independent v3.2 fields after verified production receipt; notification infrastructure shares the existing Discord webhook with independent incident state and safe IAM authorization links. No per-success spam.
- Proposed cron cadence 5 minutes with a separate nonblocking local `.cron.lock` and log `Run3-v32/cron.log`; confirmation of installation is pending. Preserve the existing v3.1 crontab. Check `crontab -l` and the live JSON on resume. Manual commands:

```bash
export AUTORECO_V32_CONFIG=/home/mazzitel/analysis-runtime/autoreco/run3_v32.json
/home/mazzitel/HFGW/analysis-v32/autoreco/run_autoreco_v32_configured.sh --dry-run
# --activate performs reconciliation and submission, not cron installation.
condor_q -name condor.psge.cloud.infn.it -constraint 'FlashV32Run isnt undefined' \
    -af:h ClusterId ProcId FlashV32Run JobStatus ExitCode RemoteWallClockTime RemoteUserCpu MemoryUsage
```

- Two diagnostics labels in reported plan still need correction: `dry_run:true` even during activation, and `checksum_source: GFAL remote gfal-sum` when scheduler computes exact source identity on the mounted archive in one read. These are provenance/reporting mismatches, not permission to change storage or scientific behavior. Audit completed-job cleanup and local log retention over several cron cycles; do not remove jobs or files before receipts are verified.

### Open operational question — why slower than pilots?

Pilot 06753/06890 wall times 1582/1567 s and RemoteUserCpu 1178/1174 s respectively (~26.2 min wall, ~19.6 min user CPU). First 10 automated production jobs:

| Run | Remote wall s | Remote user CPU s | Remote system CPU s |
|---|---:|---:|---:|
| 09667 | 1878 | 1584 | 168 |
| 09668 | 2237 | 1863 | 214 |
| 09669 | 3026 | 1284 | 133 |
| 09670 | 3044 | 1279 | 149 |
| 09671 | 3340 | 1330 | 167 |
| 09672 | 1886 | 1581 | 144 |
| 09673 | 2497 | 2049 | 228 |
| 09674 | 2805 | 2288 | 278 |
| 09675 | 2827 | 1836 | 215 |
| 09676 | 2136 | 1737 | 249 |

Mean 2567.6 s (42.79 min) wall, 1683.1 s (28.05 min) user CPU, 1877.6 s (31.29 min) user+system; wall increased ~63% relative to pilots. Example 09671 CPU efficiency ~45% vs 09667 ~93%, 09674 ~91%. Both increased CPU time and variable non-CPU time are observed. Cause is NOT established. Compare actual receipt stage metrics and native logs without rereading RAW, correlate worker host and software/config identity, acquisition samples/threshold counts, RAW retrieval/decompression, baseline FFT/statistics, adaptive filter, serialization, validation and publication. Distinguish total wall, user CPU, system CPU, I/O/wait; note not all stages have independent timers, add instrumentation only if needed. Build read-only benchmarking summary across pilots/production/backfill, stratify by node and load; no scientific optimization until measured.

### Scientific acceptance and open questions for the next chat

1. **PSD and noise-temperature normalization.** Native double-sided complex I/Q 1 Hz rectangular PSD has 5,000,000 float32 bins per mode; pilot Parseval ratio ~1.000000125, acquisition 209.7152 s vs complete-window exposure 209 s. Rebin conservatively offline, including 305.17578125 Hz; no per-window FFT matrix is stored. Establish physical PSD units, 50-ohm and I/Q power conventions, chain gain, calibration reference plane and frequency-dependent k-factor, separate per-mode calibrations. Existing normalization discussion concerned TM010 only; trial shared `k_factor_Mode0_2026-12-19_10-47-42.txt` under `flash/data/LNF/calib/` was not verified (prior GFAL 404). It is a provisional choice, not a validated calibration for TM011/TM012. Never invent absent curves or label uncalibrated data as kelvin.
2. **VNA online calibrations** are recoverable from `Calibration/Attributes` embedded `odb_fields_json` and raw BOR/EOR ODB snapshots. Inspector `vna_fit_audit` prefers BOR, falls back to EOR, parses `/Equipment/VNA/Fit/Result_mode1`, `Result_mode2`, `Result_mode3` for TM010/011/012; f0, Q0, beta1, beta2, parameter errors, reduced chi2, fit-valid flags if present. Derived QL=Q0/(1+beta1+beta2), tau_amplitude=QL/(pi*f0), tau_energy=QL/(2*pi*f0). Compare online vs independent offline fits, check timestamp/run association and missing/invalid fits, quantify drift and template mismatch. VNA is diagnostic-only in R5; fixed matched decay defaults 0.8/0.8/0.4 us and SNR 6 are not automatically replaced by fit results. These snapshots are not continuous VNA measurement history.
3. **Threshold/matched validation.** Default single threshold list [5,7,9] RMS; independent causal adaptive noise-rejection setting 3 RMS must not be interpreted as catalog threshold. Pilot counts at 5 RMS (TM010/TM011/TM012): run 06753 = 149519/1309/5467; run 06890 = 161945/1068/4282. Large TM010 tail population, matched counts 132/248. Investigate actual amplitude/RMS definition, non-Gaussian tails, drift, interference, I/Q covariance, causal normalization and event rates. Estimate matched filter efficiency and false alarm rates using injections/background, not simply SNR ranking. Retain only adaptive matched event ADC snippets of all six channels; threshold events retain searchable times and statistics. Evaluate template tau and IF from VNA/LO data before any production change.
4. **Offline coincidences.** Majority 2-of-3 (TM010, TM011, TM012), configurable windows, distinguish threshold–threshold, threshold–matched and matched–matched, deduplicate appropriately by segment/sample coordinates across distinct modes, separate tiers and methods; quantify accidentals with time shifts preserving live exposure and nonstationarity. Coincidence is not significance. No online derived coincidence catalogs are needed. Compare peak amplitudes, phases and SNR of coincident events against random-noise and all-event distributions; visualize selected matched snippets in amplitude/phase/IQ for all three modes. No waveform reconstruction for threshold-only events unless covered by a retained snippet.
5. **Timing.** SPGP PPS missing near 95 s in block 452, verified identical between v3.1/v3.2 on two pilots and same gap/cross-boundary pattern on 20 sampled historic v3.1 runs. Upstream acquisition/bank problem strongly supported; absolute UTC unanchored, no silently inserted pulse or claimed GPS precision. Relative sample coordinates enable within-run coincidences; correct/validate upstream separately. Preserve raw timing evidence and quality flags for future UTC mapping.
6. **Noise, phase, stability.** Use stored statistics, histograms, covariances, constellation distributions, exact random six-channel ADC snippets and matched snippets. 209 random 1 ms snippets = 0.209 s (~0.1% acquisition); assess representativeness and overlap flags. Need clear three-mode constellation and phase diagnostics, event and noise overlays, spectra full and zoom with calibrated temperature axes when available. Run-average PSD and stored windows cannot recover continuous phase or full time-resolved spectrogram; 209 independent 1 Hz FFT windows or 305 Hz per-window spectra are not archived. Do not silently substitute synthetic waveforms/spectrograms.
7. **Scientific report and inspector.** End-user wants focused spectra with dual scales, phase, clear constellations, amplitude/phase/IQ for representative matched events in all modes, distributions and coincidences, rather than a generic HTML inventory. Prior report raised `KeyError: 'policy'` in final summary printing; inspector changes may be unstaged (verify current checkout). Use real examples from run 06753 and later production. Ten-slide English deck `FLASH_ROOT_v3.2_Revision5.pptx` in project Library (libfile_84fbded4db2881918536fcddd67fc669) summarizes format and representative events.

### Next session

First verify the runtime JSON/crontab and current queue/product/logbook status on UI. Then do performance benchmarking from receipts and report on VNA/PSD calibration and event science using existing ROOTs. Keep production Revision 5 running and stable; do not reprocess RAW or alter the scientific contract without explicit review. Update this checkpoint after decisions and measured results. Record verified evidence separately from hypotheses and pending actions.

# FLASH ROOT v3.2 — Operational Checkpoint

**Updated:** 2026-12-16 (Europe/Rome)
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

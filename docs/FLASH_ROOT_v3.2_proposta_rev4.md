# FLASH ROOT v3.2 — Revision 4 scientific specification

Status: implementation specification; real-data validation is still required.
Identifier: `root-v32-production-4`
Policy: `3.2-production-revision4-adaptive-causal-v1`

## Scope

Revision 4 consolidates the adaptive-causal production path. Each acquisition is decoded once, sequentially, with bounded analysis state. A native ROOT may be used as a temporary serialization intermediate, but the only scientific product is the independently validated production-compact ROOT. No real-data production or GPFS publication is authorized by this specification alone.

## Spectra

Each mode archives one incoherent, run-averaged bilateral PSD from complete one-second rectangular FFT windows. Accumulation is float64 and archived values are float32 at the native 1 Hz grid (`fs / 1 s`, nominally 5,000,000 bins at 5 MHz), in V²/Hz at the ADC plane. Frequency ordering, window count, sample coverage, Parseval and integrated-power diagnostics are metadata. Individual FFTs, per-second PSDs, and archived 10 Hz or 305.17578125 Hz products are not retained; those presentation products are lossless offline derivations from the 1 Hz mean PSD. Matched-filter training PSDs and kernels remain separate required diagnostics.

## Threshold and matched filtering

Strict complex AC RMS exceedances at 3, 5 and 7 RMS remain independent catalogs, with episode coordinates, duration, peak, centering/RMS state, timing quality and complete-second/run aggregates. Nested episodes are not collapsed. Threshold detection never requests ADC waveforms. The adaptive matched filter retains the approved three-mode decay constants (0.8, 0.8 and 0.4 microseconds), eight decay multiples, run-specific IF, SNR threshold 6, 8 microsecond local maximum radius, Welch 8192/Hann/50% overlap and PSD floor 1e-4 of median. Its causal training/noise-state evolution is recorded; a fixed training kernel is not described as continuously adaptive.

## ADC retention and timing

Only matched candidates request six simultaneous original int16 ADC channels, nominally 16 microseconds before through 24 microseconds after the central sample (201 samples at 5 MHz). Requests merge within a continuity segment, clip only at known segment boundaries, and retain exact integer coordinates. The bounded ring preserves overlap until event detection has registered requests; missing coverage is an error. One uniformly selected 5,000-sample interval is retained for each complete acquisition second, with a reproducible run/policy seed and no discontinuity crossing.

Absolute timing uses integer sample coordinates plus segment/PPS anchors, clock corrections and explicit timing quality. MIDAS header times are not by themselves a GPS precision claim.

## Statistics and metadata

The active one-pass path preserves exact streaming global scalar means/covariance and per-second products, six-channel means/covariance, I/Q and native/AC amplitude histograms, phase, 256×256 I/Q constellation and all three inter-mode phase-difference histograms with axes and overflow conventions. Causal block-updated centering is explicitly labeled for centered distributions; it is not silently called exact global centering. BOR/EOR/ODB, acquisition configuration, calibration, RF/LO/IF, VNA diagnostics, temperatures, timing quality, RAW identity, software/configuration digests and schema/policy provenance are required. Online VNA fits remain diagnostic-only.

## Coincidences and exclusion policy

Threshold/matched associations, two- and three-mode coincidences, 1/2/3 microsecond windows, primary 2 microseconds, eight shifts and existing 50 ms strata are retained. Threshold coincidences never independently retain ADC. The six native v3.1 anomaly episode/population families remain excluded from Revision 4 production; their historical readers and products remain compatibility-only.

## Resource and publication contract

The target is approximately 250 decimal MB for a typical run, application RSS no greater than 4 GiB, and temporary analysis storage no greater than 4 GiB excluding RAW and explicitly accounted final output. Configuration is authoritative and versioned in `config/root_v32_production.json`; per-run manifests contain operational identity and credentials only.

Production verifies the source bundle and configuration, downloads and verifies RAW, performs one pass, validates independently, computes local identity, uploads compact output to a temporary authenticated GPFS object, verifies supported remote size/checksum, promotes atomically, writes a receipt, then cleans temporary local intermediates. Existing incompatible destinations fail safely. Validation-only mode remains available for diagnostics.

## Validation requirements

Synthetic end-to-end tests must exercise the actual production entry point with production-scale blocks, multiple complete windows and segments, injected threshold and matched signals, boundary/overlap snippets, random selection, PPS timing, exact six-channel identity, one reader pass, ROOT inventory and mocked publication success/failure/collision cases. Synthetic recovery is not a real-noise efficiency claim. A full RAW pilot remains mandatory before production acceptance.

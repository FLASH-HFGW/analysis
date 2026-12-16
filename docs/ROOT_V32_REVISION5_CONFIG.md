# Revision 5 configuration reference

`config/root_v32_production.json` is the single authoritative configuration. `examples/root_v32_config.py` validates its top-level and Revision 5 nested field sets before processing. Unknown or missing Revision 5 fields fail closed.

| Section | Active consumers |
|---|---|
| `spectra` | baseline spectral options and resolved PSD provenance |
| `threshold` | `AdaptiveStreamer`, `Episodes`, aggregate rows and producer retention |
| `matched_filter` | `AdaptiveStreamer`, `ImpulseFilter` and model provenance |
| `coincidences` | producer association width/background policy and provenance |
| `event_snippets` | six-channel snippet sizing/validation |
| `noise_snippets` | random interval selection and provenance |
| `histograms` | Revision 3 accumulator definitions |
| `vna_validation` | VNA diagnostic policy/provenance |
| `output` | schema/policy, compression and publication contract |
| `processing` | streaming, chunk/ring/training and scratch behavior |
| `resources` | worker/HTCondor resource requests and output transfer |
| `storage` | GFAL endpoint, collision, retries, checksum and timeout policy |
| `environment` | Python/CVMFS/module/thread requirements |

Structural invariants remain explicit: six ADC channels, int16 waveform storage, three named modes, one RAW pass, strict exceedance semantics, and the mathematical FFT/PSD normalization. Run-specific sample rate and RF/LO coordinates come from BOR metadata and are archived as resolved values.

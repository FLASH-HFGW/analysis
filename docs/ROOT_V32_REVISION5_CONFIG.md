# Revision 5 configuration reference

`config/root_v32_production.json` is the single authoritative configuration. `examples/root_v32_config.py` validates its top-level and Revision 5 nested field sets before processing. Unknown or missing Revision 5 fields fail closed.

| Section | Active consumers |
|---|---|
| `spectra` | baseline spectral options and resolved PSD provenance |
| `threshold` | `AdaptiveStreamer`, `Episodes`, aggregate rows, overlap masks and producer retention |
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

## Leaf consumption audit (active R5 path)

| Configuration leaves | Active consumer |
|---|---|
| `spectra.*` | `examples/reconstruct_iq_v32_single.py:main`, `examples/analyze_midas_iq_v3.py:process`, `examples/iq_compact_spectra.py:CompactSpectra`, resolved schema provenance |
| `threshold.rms_multiples`, `strict_exceedance`, `adaptive_noise_rejection_rms`, `waveform_retention`, centering/statistic policy | `examples/reconstruct_iq_v32_single.py:main`, `examples/iq_adaptive_stream.py:AdaptiveStreamer`, `examples/iq_burst_filter.py:Episodes`, `examples/root_v32_revision3.py:Revision3Accumulator`, `examples/reconstruct_iq_v32.py:write_extension` |
| `matched_filter.*` | `examples/reconstruct_iq_v32_single.py:main`, `examples/iq_adaptive_stream.py:AdaptiveStreamer/_fit`, `examples/iq_burst_filter.py:ImpulseFilter` |
| `coincidences.*` | `examples/reconstruct_iq_v32_single.py:main`, `examples/iq_v32_catalog.py:direct_cross_method/primary_coincidence_aggregate`, resolved provenance |
| `event_snippets.*` | `examples/reconstruct_iq_v32_single.py:main`, `examples/iq_adaptive_stream.py:AdaptiveStreamer`, `examples/reconstruct_iq_v32.py:write_extension` |
| `noise_snippets.*` | `examples/root_v32_revision3.py:Revision3Accumulator`, `campaign/root_v32/project_production_compact.py:project_revision5` |
| `histograms.*` | `examples/root_v32_revision3.py:Revision3Accumulator` |
| `vna_validation.*` | `examples/reconstruct_iq_v32_single.py:_write_r3_provenance`, `examples/root_v32_config.py:validate` |
| `output.*` | `examples/reconstruct_iq_v32.py:write_extension`, `campaign/root_v32/stage2_worker.py`, `campaign/root_v32/generate_submission.py`, `autoreco/run3_storage.py` publication contract |
| `processing.*` | `examples/reconstruct_iq_v32_single.py:main`, `examples/iq_adaptive_stream.py:AdaptiveStreamer`, worker resource checks |
| `resources.*` | `campaign/root_v32/generate_submission.py`, `campaign/root_v32/stage2_worker.py` |
| `storage.*` | `campaign/root_v32/stage2_worker.py`, `autoreco/run3_storage.py:gfal/publish/download_raw` |
| `environment.*` | `campaign/root_v32/stage2_worker.sh`, `campaign/root_v32/stage2_worker.py:environment` |

Schema invariants not exposed as tunable leaves are six ADC channels, three named modes, integer sample coordinates, one scientific MIDAS pass, and the mathematical FFT/PSD normalization. Unknown or missing fields are rejected by `examples/root_v32_config.py:validate`; the worker records imported module paths/versions before RAW retrieval.

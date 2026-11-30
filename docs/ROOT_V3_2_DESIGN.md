# Experimental ROOT v3.2 burst extension

The experimental entry point is `examples/reconstruct_iq_v32.py`. It copies a locally reconstructed v3.1 ROOT product into a new file and adds `BurstV32` trees under ZSTD level 4. The copy preserves the v3.1 manifest and logical reader. The extension decodes staged MIDAS once for both the burst scan and waveform extraction. A private temporary spool is removed when reconstruction exits. The output becomes visible after dataset comparison and row-count validation. Use a dedicated scratch directory and a v3.1 baseline reconstructed from the same verified staged byte stream. The supplied Adler-32 is recorded as provenance. Verify it independently before running.

## Threshold events

For each mode, the full acquired valid-sample population in v3.1 defines the mean and AC RMS. The mean is `mean_I_V - i mean_Qhardware_V`. The population AC RMS is the square root of the sum of population variances of I and Q in ADC volts. The scanned observable is `abs(z - mean(z))`. A strict exceedance of 3, 5 or 7 times AC RMS creates a maximal contiguous episode at that level. Episodes can cross MIDAS block boundaries within a segment. Stop is exclusive, duration is stop minus start, and peak ties use the first sample. All timestamps refer to received samples. The v3.1 anomaly catalog and its thresholds retain their original definitions.

## Filter and timing

The model is a causal single-pole complex ringdown, `exp(-t/tau + 2πi f_IF t)`, sampled at the native rate and truncated at eight amplitude decay times. Amplitude is defined at onset in ADC volts. Run 01429 uses the same nominal digital center of +1.25 MHz for each of its three RF modes. The 2 µs amplitude decay is a modeling choice for each mode. The acquisition configuration, including pump state, is checked against the run-specific configuration. The time constants and complete chain response require calibration.

Estimate a two-sided Welch PSD in V²/Hz independently per mode and continuity segment from the first half of the first digitizer event. Use a Hann window with 50% overlap and constant detrending. Define the inverse-noise weight using a PSD floor of 0.0001 times the median. Transform `H/S` to lag space and truncate the weights symmetrically at one template length. Correlate with the conjugated weights and divide by their complex inner product with the template to make the response at onset unity. Compute variance by integrating the measured PSD times the squared frequency response of the actual finite filter. The trigger statistic is `abs(estimated_amplitude)/sqrt(E[abs(noise_amplitude)^2])`. This is a complex RMS normalization. The filter uses the ordinary complex covariance and does not model complementary covariance. Check that approximation on held-out filtered noise.

Each block reads adjacent context from the same continuity segment. A sample has exactly one owning block. The search masks the training data and a guard around it, and requires full filter and peak-selection support. Local maxima within an 8 µs radius define candidates. The neighbor residual compares the next complex estimate with the predicted response to the fitted impulse and divides the magnitude by the modeled RMS. It is a consistency diagnostic. The trigger threshold of 6 is preliminary. Trials, possible noise nonstationarity and model error must be calibrated before assigning significance.

Run times use the received index divided by the BOR sampling rate. Use `timing/digitizer_events` to recover segment, MIDAS serial, header seconds and local sample offset. Across a gap, the received-index difference excludes unobserved samples. Inter-mode timing offsets, analog group delays and PPS-to-UTC alignment are uncalibrated. An anomaly peak and a filter onset estimate also have different physical meanings.

## ROOT readers

Use `iq_products.open_product` for unchanged v3.1 datasets. Open the same file with uproot or ROOT for the extension.

| ROOT object under BurstV32 | Content |
| --- | --- |
| `schema` | JSON with ADC scales, I/Q convention, run parameters, RAW checksum, retention rules, missing reference sentinel and waveform source |
| `threshold` | Segment, mode, RMS multiplier, start, exclusive stop, peak, voltage and snippet row |
| `matched` | Segment, mode, estimated arrival index, complex RMS statistic, amplitude components, phase, consistency residual and snippet row |
| `noise/<segment>/<mode>` | Template coordinates, training range, two-sided PSD in FFT order, kernel, PSD floor and predicted complex RMS |
| `snippets`, `adc` | Intervals and offsets into aligned original int16 channel columns in flat sample order |
| `tags` | Candidate references, sample index and method (0 for threshold, 1 for matched) |
| `coincidences` | Two- and three-mode tag row tuples and full span in samples. Third row ID is -1 for pairs |
| `cross_method` | Same-mode threshold-to-matched associations with signed matched minus threshold lag |
| `accidentals` | Within-segment shifted tuple counts by trial, multiplicity and method composition (0 threshold, 1 matched, 2 mixed) |

Mode indices 0–2 denote TM010, TM011 and TM012. A matched row identifies its template and noise model through its segment and mode. `examples/read_iq_burst_v32.py` exposes `read_snippet(file, id, mode)` for reconstructing complex ADC volts and received indices.

## Selective waveform retention

The default union is every matched-filter candidate, every 5 or 7 RMS
episode, and each threshold candidate participating in an all-threshold
two- or three-mode coincidence. Mixed-method tuples retain their matched
members through the matched rule. Isolated 3 RMS episodes remain in the
catalog with `snippet=-1`. The reader returns `None` for that sentinel
and raises `IndexError` for other invalid snippet IDs. A candidate without
retention eligibility keeps the sentinel even if a nearby retained waveform
overlaps its timestamp. Every retained candidate points to exactly one
merged interval.

Use `--retain matched high-threshold threshold-coincidences` to select the
default rules explicitly. Any subset is valid, and an empty `--retain`
disables waveforms. `--retain matched all-threshold` reproduces the
original retention policy. The schema records the rules and sentinel.
Intervals are clipped at continuity boundaries and merged across
thresholds and modes. Each retained time sample costs 12 uncompressed ADC
bytes plus interval metadata. The default request is 16 µs before and
24 µs after the peak or estimated onset, with extension to the end of a
threshold episode if needed.

The burst scan writes six interleaved native int16 channels to private
scratch in received-sample order as it consumes each decoded event.
After finalizing the unchanged catalogs and coincidences, it fetches
only the selected merged ranges at byte offset `12 * received_index`.
The spool stores 12 bytes per received sample and needs approximately
12.58 GB of temporary disk for Run 01429. It preserves event-sized
filtering and never supplies context across a discontinuity. The
optional `--replay-snippets` path trades the spool for another read of
MIDAS. The baseline reconstruction still needs its own pass because the
burst scan uses the finalized v3.1 population statistics and timing inventory.


The coincidence input uses 3 RMS peaks to avoid replicated detections at nested thresholds. The higher tiers are available in the threshold tree. A tuple passes when its maximum time minus its minimum fits the configured sample window (10 samples at the default 2 µs). Pairs within triples appear in the pair catalog. For an exploratory accidental estimate, each mode's tags are shifted together by a mode- and trial-dependent offset in 50 ms received-time strata, retaining local rates and same-mode cross-method dependence. Eight shifts are diagnostic. Fast common disturbances, stratum-edge effects and inter-mode correlations require further validation before interpreting a background or excess.

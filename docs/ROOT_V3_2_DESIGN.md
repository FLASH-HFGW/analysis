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

The previous full-spool path writes six interleaved native int16 channels
to private scratch in received-sample order.
After finalizing the unchanged catalogs and coincidences, it fetches
only the selected merged ranges at byte offset `12 * received_index`.
The spool stores 12 bytes per received sample and needs approximately
12.58 GB of temporary disk for Run 01429. It preserves event-sized
filtering and never supplies context across a discontinuity. The
optional `--replay-snippets` path trades the spool for another read of
MIDAS. The baseline reconstruction still needs its own pass because the
burst scan uses the finalized v3.1 population statistics and timing inventory.


The compatibility coincidence view uses 3 RMS peaks to avoid replicated detections at nested thresholds. The higher tiers are available in the threshold tree. A tuple passes when its maximum time minus its minimum fits the configured sample window (10 samples at the default 2 µs). Pairs within triples appear in the pair catalog. For an exploratory accidental estimate, each mode's tags are shifted together by a mode- and trial-dependent offset in 50 ms received-time strata, retaining local rates and same-mode cross-method dependence. Eight shifts are diagnostic. Fast common disturbances, stratum-edge effects and inter-mode correlations require further validation before interpreting a background or excess.

## Multithreshold coincidences

The original `coincidences`, `tags`, `cross_method` and `accidentals`
trees remain the compatibility view. The new threshold-only tables
repeat the peak-index full-span calculation independently for each of
3, 5 and 7 RMS at 1, 2 and 3 µs, and at an additional configured
primary window if supplied. A three-mode tuple requires a peak at the
specified threshold from each mode. The stored window is rounded to
samples. Episode onset and exclusive stop describe a threshold interval.
Its peak is the index used for coincidences. A matched-filter arrival
is the fitted onset of the modeled impulse response.

| Tree under BurstV32 | Meaning |
| --- | --- |
| `threshold_parents` | Original threshold row ID and the enclosing 3 RMS episode ID for the same mode and segment |
| `threshold_coincidences` | Same-level threshold row references, span, segment, window, mode bitmask, pair-in-triple flag and cluster ID |
| `threshold_clusters` | Unique temporal components across levels at each window, with an inclusive envelope, mode bitmask and threshold bitmask |
| `threshold_background` | Observed trial 0 and eight shifted counts per segment, window, cut and mode set, with a separate count excluding pairs present in triples |

Mode bits 1, 2 and 4 denote TM010, TM011 and TM012. Threshold bits 1,
2 and 4 denote 3, 5 and 7 RMS. Pair masks are 3, 5 and 6 and the
triple mask is 7. Pair rows within a same-level triple are retained and
flagged. A cluster is a connected component of overlapping closed
peak envelopes. Each tuple envelope includes the peaks of its members
and their 3 RMS ancestors. This makes related tuples across threshold
levels findable without counting nested episodes as independent events.
A cluster's union of modes may contain three modes even if it has no
three-mode tuple. Clusters are descriptive and may join unrelated nearby
activity. The eight displaced controls shift within 50 ms strata and
preserve same-mode local structure. Neither rare high-threshold zero
counts nor the exploratory shift counts justify a significance claim.

Use `python examples/recut_iq_threshold.py output.root 5.5` for a
read-only list of 3 RMS rows with peak voltage strictly above 5.5 times
the mode's stored AC RMS. A recut uses the available peak and reference
only. It cannot recover a new start, duration or split of an episode,
and may return missing snippet references. The exact 3/5/7 interval
trees remain authoritative for their respective cuts.

## Candidate-adjacent decoded spool

The default writer takes one burst-stage MIDAS pass. The fixed filter
and threshold detector receive the same blocks and context as before.
The writer stages 256-sample tiles intersecting any 3 RMS exceedance
or matched trigger, with padding for the configured pre/post durations.
The event immediately following a pending block can contribute
pre-trigger context. Ranges are clipped to their continuity segment.
Only covered original words are written to a packed spool. An index
maps received ordinals to spool offsets, and waveform extraction fails
if a requested sample is absent. The committed ROOT still contains
only the merged selected intervals. All above-threshold samples are
considered for staging, which covers long episodes even when the peak
arrives before the episode ends.

This retains only candidate-adjacent decoded data and keeps at most
adjacent digitizer blocks in the waveform stager. The sparse range
index grows with retained coverage. `--full-spool` selects the previous
reference writer. That path also handles unusually large configured
padding relative to the shortest digitizer event. The v3.1 replay
remains a separate pass. A direct live fusion would need the final
complex mean and RMS before assigning threshold crossings, while the
fixed filter and coincidence retention depend on their unchanged
global baseline and complete episodes. Capturing every decoded sample
during the baseline pass would exchange decompression for full-run
scratch again. Indexed compressed replay would require authenticated
seek checkpoints and decoder support. Neither alternative is part of
this iteration.

## Adaptive PSD study

`examples/study_iq_adaptive_psd.py` is a paired held-out study, separate
from reconstruction. The fixed reference uses the existing first-half
training region. The adaptive arm uses a median-averaged two-sided Welch
PSD on the preceding event's second half and evaluates the next whole
event with guarded edges. It uses the same complex template and unit
amplitude gain normalization as the reference. A training region with
a sample exceeding 7 RMS uses the fixed model instead. Robust averaging
reduces the impact of weaker short transients. The test never trains
on its own evaluation region or on synthetic injections. At segment
changes it restarts training and cadence.

The first eligible held-out block and subsequent 20 s sampling epochs
provide a low-duty-factor initial comparison. The cadence reflects the
small one-second noise-power variation seen in the initial benchmark
and is a study setting. The NPZ stores each modeled PSD and the JSON
records training and evaluation start indices, mode, update key,
normalization, noise-score summaries, injected amplitudes relative to
the fixed noise scale, and timing. This compares a preceding-block
robust update to the current fixed mean-Welch fit. It does not isolate
the effect of update cadence from the robust estimator. Reconstruction
continues to use the fixed model.

## Single-pass experimental producer

`examples/reconstruct_iq_v32_single.py` opens MIDAS once. An optional
callback on the existing v3.1 analyzer receives exactly the accepted ADC
lanes and continuity IDs after its layout, bank and serial checks.
The unchanged baseline code owns windowing, PSDs, exact population
statistics, event timing and auxiliary extraction. The callback never
reopens or reparses MIDAS. Native ZSTD-4 ROOT conversion keeps the
v3.1 manifest and API, with `BurstV32` written after burst finalization.
The existing two-pass producer remains a regression reference.

For a new acquisition, the single decoder saves lossless ZSTD-1 frames
of the six ADC lanes only. The batch files are deleted as the deferred
scan consumes them. Calibration, auxiliary banks, compressed MIDAS
headers and extra digitizer channels are absent from this cache.
The buffer contains a bounded number of event blocks in RAM and has
a configured disk limit on each ADC intermediate. Exact catalog
finalization replays these frames with the global mean and RMS. Then
the existing candidate-adjacent stage supplies selective waveforms.
The frame replay decodes a temporary ADC representation, with one
complete MIDAS decompression and bank-decoding pass.

The final AC RMS and centered mean are required inputs, not merely
metadata. An arbitrary later suffix can change the cutoff for earlier
samples, including splitting already observed episodes. For the fixed
filter the exact operation is voltage conversion, subtraction of
the final complex mean and rounding to complex64 *before* convolution.
A post-convolution DC correction cannot in general reproduce that
rounding at every sample. These dependencies make incompletely known
normalization unsafe as a basis for exact pruning. The lossless
deferred representation retains all accepted lane values in that
case. It is an exact fallback with substantial scratch use.

For repeat processing of a validated acquisition,
`--reference same_run_v31.root --certify-reference` uses that exact
statistics and timing certificate. A two-block queue hands accepted
raw ADC blocks to the burst worker while the baseline runs. The
worker keeps the candidate-adjacent spool, with no full deferred ADC
cache. Before publication the producer verifies the inventory,
configuration, per-mode means and AC RMS and all reference datasets
from the actual input. A mismatch fails without publishing the ROOT
result. This path is for the same acquisition and measured statistics.
A predecessor noise PSD can never serve as a current-run normalization
certificate. Separate timing counters account for overlapping
baseline and burst work.

## Noise initialization records

A run may export the current-run noise fit after successful ROOT
validation with `--export-noise runNNNNN-noise.json`. This is a
SHA-256-integrity-checked versioned JSON envelope. Each mode specifies
its ADC-referred two-sided unshifted frequency grid, density, estimator,
float32 representation, window and overlap, PSD-floor and complex-RMS
normalization conventions, training range and peak, template, and
local band-power stationarity. Its body includes acquisition timestamp,
UTC creation time, source run, RAW Adler-32, and receiver-state
fingerprint.

`--predecessor` tests an explicit record. `--noise-directory` tests
earlier records in descending run number and chooses the first
compatible one. Rejection reasons are recorded, and fresh in-run
training is the fallback. The policy requires a source within six
hours, matching ADC format and mapping, LO and IF coordinates,
TWPA/pump and CryoSwitch settings, attenuation and recorded FET,
gain and filter settings when available. It requires stable recorded
BOR/EOR state, exact estimator and template definitions, valid PSD
density and recomputed normalization, at least ten baseline windows,
a 95th-to-5th-percentile local power ratio at most 1.20, and a
training peak at most 7 times the source AC RMS. These are engineering
acceptance cuts, without an assertion of physical receiver equality
beyond available metadata.

The inherited model is applied from the first supported sample of the
first continuity segment, subject to the same convolution and peak
guards. Subsequent segments estimate fresh local noise. The initial
current-run measurement is made independently and never replaces
the inherited model during ordinary reconstruction. ROOT records
the applied model and, when inherited, the separate current-run PSD
measurement and its training range. Only the current measurement
is exported for potential future runs. Every acquisition resets
convolution, phase estimates, candidate state and coincidences.
The optional study compares current-run mean-Welch fixed PSD,
inherited fixed PSD, and inherited PSD followed by causal mean-Welch
updates. It uses the same estimator in all arms and guards
evaluation away from adjacent training. Adaptive operation remains
outside the normal reconstruction path.

For isolated repeat processing, supply the already verified file checksum
and a native v3.1 certificate for that same acquisition:

```sh
python examples/reconstruct_iq_v32_single.py run01430.mid.gz run01430-test.root run01430.json \
  --reference run01430_iq_v3.1.root --certify-reference --raw-adler32 4132e66e \
  --export-noise run01430-noise.json
python examples/reconstruct_iq_v32_single.py run01431.mid.gz run01431-test.root run01431.json \
  --reference run01431_iq_v3.1.root --certify-reference --raw-adler32 b6da8d79 \
  --predecessor run01430-noise.json --export-noise run01431-noise.json
```

Omit `--certify-reference` to derive normalization before deferred
catalog processing. A reference can still be supplied for dataset
comparison. The producer preserves the archived sample-rate scalar
type through Welch normalization. Passing the numerically equal JSON
rate can change float32 PSD rounding.

A non-TWPA configuration without recorded FET settings is ineligible
for inheritance. The TWPA comparison uses the recorded path switch,
enabled state and pump settings and records any separate FET settings
that are available.

## Operational entry point and certificate lifecycle

`examples/run_iq_v32_experimental.py` is a local staged-input launcher
for an experimental worker. It accepts a staged RAW, a new output
path and the run configuration, in that order. Supply the authoritative
RAW Adler-32. The preflight makes one sequential **compressed** byte
read to verify the Adler-32 and compute SHA-256. It does not decompress
MIDAS. The subprocess reports its complete MIDAS passes separately.
Use independent scratch output and a process exit check in the worker.

For a new acquisition, invoke the launcher without a certificate.
It selects the one-pass deferred implementation. The default cache
stores little-endian ADC byte planes compressed with ZSTD level 1 in
bounded event frames. During replay it rejoins the bytes as the exact
signed ADC words. Completed frame batches are unlinked, so lossless
deferred ADC and the whole candidate spool do not coexist at their
individual peaks. Use `--deferred-codec word` for the previous exact
representation. Neither path changes floating-point order, global
normalization, event grouping, overlap, nor selection. The configured
disk limits and block-buffer behavior otherwise remain unchanged.

A certificate is a previously validated **same-acquisition** native
ROOT baseline plus a registration manifest. The registry records run,
RAW size, Adler-32 and SHA-256, and the reference ROOT size and SHA-256.
The native baseline remains the source of the event inventory and
per-mode exact mean and RMS. Registration checks EOR, complete windows,
usable statistics and matching acquisition identity. It takes zero
MIDAS decodes. Only register a baseline for which scientific provenance
is already established. The manifest ties bytes to the chosen
baseline and is not an independent physics validation.

```sh
python examples/run_iq_v32_experimental.py input.mid.gz result.root run.json \
  --expected-adler32 CHECKSUM --reference validated-baseline.root \
  --certificate certificate.json --register-certificate
python examples/run_iq_v32_experimental.py input.mid.gz result.root run.json \
  --expected-adler32 CHECKSUM --reference validated-baseline.root \
  --certificate certificate.json
```

Registration leaves the result path unused. Keep the manifest and
baseline together. On each replay or retry the preflight checks their
identity against the staged bytes. An absent, unreadable or incompatible
certificate selects cold processing before decoding. A verification
failure after choosing the certified path fails the attempt without
publishing a result. An explicit cold retry would count as another
complete MIDAS read. Likewise, a prerequisite v3.1 reconstruction from
RAW counts as one full read before the certified replay adds its own.
A previously validated baseline can be used without creating it
again. A validated cold v3.2 product can also serve as the baseline
for a later retry through its native v3.1 manifest.

To build a baseline specifically for this workflow, run the standard
local v3.1 analyzer with compact spectra, auxiliary archiving, and the
appropriate digitizer pair mapping. Convert and validate it with
`examples/benchmark_iq_v32.py`. This is a separate baseline pass.
Use the autonomous path for the first v3.2 result when no same-run
baseline exists. Cross-run PSD reuse is separately gated and needs
no statistics certificate. The launcher can supply `--noise-directory`
and a fresh `--export-noise` path to either reconstruction path.

The validated impulse model stays unchanged. Experimental covariance
and VNA poles run in a separate held-out study.
[Matched-filter implementation audit and calibration evidence](ROOT_V3_2_MATCHED_FILTER_CALIBRATION.md)

## Finite December commissioning campaign

The [Runs 05000–05205 commissioning record](ROOT_V3_2_CAMPAIGN_05000_05205.md)
tracks acquisition eligibility, calibration provenance, staged Condor
admission, isolated publication and recovery. The historical benchmark
and template reports remain the design references.

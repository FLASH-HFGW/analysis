# ROOT v3.2 matched-filter calibration and provenance

The production-independent reference remains the provisional class A
impulse. Classes B and C below are offline shape hypotheses. Neither
changes the producer template or the predecessor PSD compatibility key.

## Run 01429 implementation audit

| Mode | Native I/Q | IF | Reference shape | Amplitude decay | Support | PSD floor (V²/Hz) | Complex amplitude noise RMS (V) |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: |
| TM010 | 5 MS/s, I − iQhardware, lanes 0/1 | +1.25 MHz | Causal exponential | 2 µs | 80 samples, 16 µs | 1.030 × 10⁻¹⁴ | 0.00978939 |
| TM011 | 5 MS/s, I − iQhardware, lanes 2/3 | +1.25 MHz | Causal exponential | 2 µs | 80 samples, 16 µs | 4.379 × 10⁻¹⁵ | 0.00625909 |
| TM012 | 5 MS/s, I − iQhardware, lanes 4/5 | +1.25 MHz | Causal exponential | 2 µs | 80 samples, 16 µs | 1.665 × 10⁻¹⁵ | 0.00385766 |

ADC sample rate and LO settings come from the BOR. The +IF is the
nominal digital coordinate under the archived nominal RF/LO mapping.
The causal shape is `h[n] = exp((-1/tau + 2πi f_IF)n/fs)` for
`0 <= n < ceil(8*tau*fs)`. The 2 µs value is provisional. The last
sample is at 15.8 µs. Numerical settings come from
[configuration](../config/root_v32_run01429.json),
[filter code](../examples/iq_burst_filter.py),
[scan and retention code](../examples/reconstruct_iq_v32.py),
[one-pass arguments](../examples/reconstruct_iq_v32_single.py),
and the validated `BurstV32/noise/0/*/model` records in
`/tmp/flash-v32-results/full-certified32.root`.

| Component | Actual reference setting |
| --- | --- |
| Noise estimate | Mean Welch, Hann, 50% overlap, segment-wise constant detrend. Fixed per continuity segment |
| Grid | 8,192 two-sided unshifted FFT bins at 610.3515625 Hz spacing, ADC V²/Hz |
| Training | First half of the segment's first digitizer event. Run 01429 used 524,288 samples (104.8576 ms) |
| PSD floor and kernel | Floor at 10⁻⁴ of median PSD. Inverse transform of H/S after flooring, retaining lags −80 to +80 |
| Amplitude normalization | Divide the correlation by the complex inner product of the retained weights and template. An aligned noiseless injected onset has unit gain |
| Detection statistic | Magnitude of estimated complex amplitude divided by complex RMS. RMS integrates the measured PSD against the actual finite kernel response |
| Trigger and peak search | Statistic ≥6, local maximum within 40 samples (8 µs). Consecutive exact ties keep the earliest sample |
| Edge guards | 121 samples of combined kernel, peak search and neighbor-residual guard. Training region is also excluded for the fixed current-run filter. No convolution or candidate continuity across digitizer gaps |
| Snippets | 80 samples (16 µs) pre-trigger and 120 (24 µs) post-trigger, including the trigger sample, with threshold-episode extension past the peak when needed |
| Coincidences | Default maximum full span 10 samples (2 µs), with 1 and 3 µs diagnostic windows. Threshold peaks and model arrival indices are separate observables |

## Recovered Run 00680 measurement

The original five-SPEC analysis was rerun from the mounted Run 00680
MIDAS prefix, with its output redirected to scratch. The 5,242,880
contiguous samples cover 1.048576 s at 5 MS/s. All three normalized
complex covariance arrays matched the frozen data exactly. A single
complex mean is removed before zero-padded linear covariance with
denominator `N−lag`. The separate Hann periodogram has 0.953674 Hz
native bins. The signed envelope fit uses *all* upper local maxima of
Re g1 in the 0.3–4 µs search window, including nonpositive maxima,
and fits `C + A exp(−t/tau)`. The old 10/65535 volts-per-count scale
differs from the later ±2 V scale of 4/65535. It cancels in normalized
covariance and requires a 0.16 multiplier for absolute periodogram
power. [Original covariance script](../tools/diagnostics/create_diagnostic_continuous.py) · [Fit implementation](../examples/fit_iq_correlation_decay.py) · [Frozen fixture and fit records](</home/mazzitel/HFGW/analysis-work/Run2/staging/legacy-repository/autoreco/noise_continuous/periodicity_run680>) · [RAW reproduction](/tmp/flash-v32-results/run680-coherence)

| Mode | Original signed-envelope τ (µs) | Selected peaks (µs) | R² on selected peaks | τ at upper limits 3 / 4 / 6 µs |
| --- | ---: | ---: | ---: | ---: |
| TM010 | 0.9260 | 0.4–4.0 | 0.992 | 1.011 / 0.926 / 0.799 |
| TM011 | 1.4185 | 0.4–4.0 | 0.936 | 2.925 / 1.419 / 1.156 |
| TM012 | 1.3852 | 0.4–3.8 | 0.913 | 1.983 / 1.385 / 1.106 |

These are descriptive time constants of a **signed field-covariance
envelope**, including a fitted offset. Lag samples are correlated.
The measured interval sensitivity is much larger than implied by a
single numerical fit precision. A separate sensitivity check inverted
the frozen Hann PSD with and without rectangular masks around +1.25 MHz.
The first modulus sample below 1/e moved from 0.2 µs unmasked to 0.8 µs
with ±500 kHz coverage and 1.8 µs with ±200 kHz coverage in all modes.
This mask diagnostic uses the circular inverse of the estimated
periodogram, separate from the original unwindowed linear covariance.
The largest single frozen PSD bins contain roughly 3 ppm of total
power, at −1.162, −2.292 and −1.797 MHz respectively. The earlier
positive-only three-peak record is archived separately. The values
here reproduce the signed-maxima version 2. Narrow lines may still dominate selected bands or long lags.
The receiver response, electronic-zero notch, sideband contributions,
mask shape and window each affect covariance. Run 00680 predates the
Run 01429 TWPA configuration and has different RF/LO settings.
[Run 00680 frequency audit](frequency_coordinates_run680_audit.md) · [Frozen notch diagnostic](../tools/diagnostics/check_TM010_notch_processing.py)

For a single causal pole driven by stationary white complex noise,
the signal covariance is proportional to the autocorrelation of its
impulse response. A pole `exp(−t/tau_A)` gives a normalized complex
field covariance `g1(lag) = exp(−|lag|/tau_A) exp(i 2π f lag)`.
For proper Gaussian fields the normalized intensity covariance
follows `|g1|²`, with decay time `tau_A/2`. Cavity energy also
decays with time constant `tau_A/2`, since energy is proportional to
squared field amplitude. Colored excitation and downstream receiver
noise break the single-pole inference. The signed-peak fits above
therefore supply hypotheses for class B and leave the physical
ringdown unmeasured.

## VNA evidence and class C

The Run 01429 archive includes S12, S21 and S22 files with separate
frequency, real and imaginary values, 2,001 points at 1 kHz spacing
over 2 MHz. TM012 has the exact selected trace triplet in the BOR/EOR
completion slot, with content and Rome-clock write times that place
the sweeps 1,653–1,700 s before BOR. TM010/TM011 trace candidates
have no mode-qualified selection in those snapshots. Their
pre-BOR timing depends on the Rome interpretation (1,878–2,657 s
before BOR across both triplets). The archived pump setting is on
at 7.891 GHz (setting −6.1), and the recorded switch state changes
during the science acquisition. Sweep-time routing and absolute
reference planes remain unresolved for every mode. [Run 01429 VNA archive audit](/home/mazzitel/HFGW/analysis-work/run1429-vna-pilot/REPORT.md) · [Fit and trace identity records](/home/mazzitel/HFGW/analysis-work/run1429-vna-pilot/evidence.json)

The archived loaded Q values come from magnitude fits to three
scattering parameters and flag inaccurate covariance. Since
`dU/dt = −omega0 U/Q_L`, the amplitude lifetime is
`tau_A = 2 Q_L/omega0 = Q_L/(π f0) = 1/(π linewidth)`.
Energy lifetime is half that value. The complex study separately
fits S21 using a shared nuisance delay multiplying an affine complex
feedthrough plus the pole `a/(1+2i(f−f0)/linewidth)`. It checks
three half-spans (0.45, 0.75 and 0.95 MHz). Class C uses the central
fit's causal pole after removing feedthrough and delay. The
constant phase is absorbed by the unknown complex amplitude.
Its frequency maps to the native digital IF using the corresponding
RF and LO references. The fit models a local VNA resonance. Its
sampled time response extrapolates that pole beyond the 2 MHz
measured range and carries no science-chain gain or phase calibration.
[Amplitude ringdown and loaded Q](https://doi.org/10.1063/5.0311286) · [Complex fit and study source](../examples/study_iq_templates.py)

| Mode | Archived fit ID | Archived f0 (GHz) | Q_L | Q-derived τ (µs) | Complex pole τ (µs) and span range | C center (MHz) | Relative complex residual |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| TM010 | 07888b00f6fb491a | 8.744932701 | 22,183 | 0.8074 | 0.7827 (0.7793–0.7858) | 1.271303 | 1.83% |
| TM011 | 9d28e0177654c2ae | 8.788242547 | 24,498 | 0.8873 | 0.8966 (0.8962–0.8997) | 1.257499 | 3.38% |
| TM012 | 19db7a371c6db01f | 8.847077580 | 12,412 | 0.4466 | 0.4411 (0.4411–0.4444) | 1.247110 | 1.82% |

The magnitude and complex-pole lifetimes agree to within roughly 3%
for these files. The historical signed-envelope times are longer,
particularly for TM012. They probe different runs, chains and
observables. The complex fit span ranges describe one sensitivity
check. They do not include calibration selection or routing uncertainty.
The sweep bandwidth constrains the fit comparison, and the unknown
science-chain transfer rules out a measured broadband class C template.
The study version is a conditional pole hypothesis for each mode.

## Paired held-out tests

The experimental variant identities are `provisional-ringdown-v1` (A),
`run680-signed-envelope-v1` (B) and
`run1429-s21-conditional-complex-pole-v1` (C). The study uses first-event
half-block training and separate raw event validation blocks. Each
injected shape and nominal complex SNR uses identical onset indices,
phases, amplitudes and original noise across all evaluated filters.
Nominal SNR sets amplitude using the injected shape's own modeled
noise RMS. A recovery is a selected peak within five samples of
injection. All templates use the same search guards, and the held-out
PSD is used for overlap sensitivity only. It never trains the filter
that evaluates the same block. Run 01431 provides an independent
receiver/noise check with the same nominal digital centers. The
Run 01429 switch history prevents assuming receiver equivalence.

The same-arrival weighted overlap is
`rho = |sum(A* B/S)| / sqrt(sum(|A|²/S) sum(|B|²/S))`, with the
reference floor. The ideal same-arrival amplitude SNR reduction
relative to the truth-matched template is `1 − rho`. The finite
implemented kernel and peak maximization can differ from this
frequency-domain diagnostic.


### Run 01429

11 held-out blocks. Total study wall time 172.5 s including RAW reading and all injection trials.

| Mode | A/B overlap | A/C overlap | B/C overlap | Upper bound on absolute held-out overlap change |
| --- | ---: | ---: | ---: | ---: |
| TM010 | 0.93071 | 0.89762 | 0.99497 | 4.5e-06 |
| TM011 | 0.98550 | 0.92479 | 0.97421 | 3.3e-06 |
| TM012 | 0.98345 | 0.77344 | 0.85934 | 1.3e-05 |

Recovered / injected at nominal SNR 6, summed across modes.

| Evaluated filter | True A | True B | True C |
| --- | ---: | ---: | ---: |
| A | 1,111/2,112 | 907/2,112 | 410/2,112 |
| B | 849/2,112 | 1,106/2,112 | 731/2,112 |
| C | 364/2,112 | 732/2,112 | 1,104/2,112 |

Recovered / injected at nominal SNR 8, summed across modes.

| Evaluated filter | True A | True B | True C |
| --- | ---: | ---: | ---: |
| A | 2,106/2,112 | 2,096/2,112 | 1,830/2,112 |
| B | 2,089/2,112 | 2,107/2,112 | 2,035/2,112 |
| C | 1,821/2,112 | 2,048/2,112 | 2,108/2,112 |

| Filter | Median normalized variance | Median 99.9% noise-score quantile | Noise triggers | Arm CPU |
| --- | ---: | ---: | ---: | ---: |
| A | 0.9834 | 2.6185 | 0 / 34,595,022 samples | 15.51 s |
| B | 0.9838 | 2.6251 | 0 / 34,595,022 samples | 15.81 s |
| C | 0.9845 | 2.6415 | 0 / 34,595,022 samples | 15.61 s |

- Filter A on A injections at nominal SNR 8. Median signed lag 0 samples, 95th-percentile absolute lag 0 samples, median amplitude ratio 1.004, median absolute lag-corrected phase error 0.060 rad.
- Filter B on B injections at nominal SNR 8. Median signed lag 0 samples, 95th-percentile absolute lag 0 samples, median amplitude ratio 1.004, median absolute lag-corrected phase error 0.061 rad.
- Filter C on C injections at nominal SNR 8. Median signed lag 0 samples, 95th-percentile absolute lag 0 samples, median amplitude ratio 1.003, median absolute lag-corrected phase error 0.062 rad.
- Filter A on C injections at nominal SNR 8. Median signed lag 0 samples, 95th-percentile absolute lag 0 samples, median amplitude ratio 0.609, median absolute lag-corrected phase error 0.071 rad.
- Filter C on A injections at nominal SNR 8. Median signed lag 0 samples, 95th-percentile absolute lag 1 samples, median amplitude ratio 1.382, median absolute lag-corrected phase error 0.077 rad.

### Run 01431

6 held-out blocks. Total study wall time 159.4 s including RAW reading and all injection trials.

| Mode | A/B overlap | A/C overlap | B/C overlap | Upper bound on absolute held-out overlap change |
| --- | ---: | ---: | ---: | ---: |
| TM010 | 0.93071 | 0.89762 | 0.99497 | 5.9e-06 |
| TM011 | 0.98550 | 0.92479 | 0.97421 | 5.1e-06 |
| TM012 | 0.98345 | 0.77344 | 0.85934 | 9.9e-06 |

Recovered / injected at nominal SNR 6, summed across modes.

| Evaluated filter | True A | True B | True C |
| --- | ---: | ---: | ---: |
| A | 602/1,152 | 488/1,152 | 226/1,152 |
| B | 467/1,152 | 607/1,152 | 410/1,152 |
| C | 210/1,152 | 401/1,152 | 597/1,152 |

Recovered / injected at nominal SNR 8, summed across modes.

| Evaluated filter | True A | True B | True C |
| --- | ---: | ---: | ---: |
| A | 1,151/1,152 | 1,145/1,152 | 1,001/1,152 |
| B | 1,136/1,152 | 1,152/1,152 | 1,117/1,152 |
| C | 1,006/1,152 | 1,114/1,152 | 1,152/1,152 |

| Filter | Median normalized variance | Median 99.9% noise-score quantile | Noise triggers | Arm CPU |
| --- | ---: | ---: | ---: | ---: |
| A | 0.9967 | 2.6297 | 0 / 18,870,012 samples | 8.45 s |
| B | 0.9961 | 2.6333 | 0 / 18,870,012 samples | 8.42 s |
| C | 0.9957 | 2.6515 | 0 / 18,870,012 samples | 8.50 s |

- Filter A on A injections at nominal SNR 8. Median signed lag 0 samples, 95th-percentile absolute lag 0 samples, median amplitude ratio 1.002, median absolute lag-corrected phase error 0.059 rad.
- Filter B on B injections at nominal SNR 8. Median signed lag 0 samples, 95th-percentile absolute lag 0 samples, median amplitude ratio 1.003, median absolute lag-corrected phase error 0.057 rad.
- Filter C on C injections at nominal SNR 8. Median signed lag 0 samples, 95th-percentile absolute lag 0 samples, median amplitude ratio 1.003, median absolute lag-corrected phase error 0.059 rad.
- Filter A on C injections at nominal SNR 8. Median signed lag 0 samples, 95th-percentile absolute lag 0 samples, median amplitude ratio 0.604, median absolute lag-corrected phase error 0.069 rad.
- Filter C on A injections at nominal SNR 8. Median signed lag 0 samples, 95th-percentile absolute lag 1 samples, median amplitude ratio 1.383, median absolute lag-corrected phase error 0.079 rad.

The arm CPU includes the noise transform, trigger search and all
injection transforms. It measures the comparison workload. FFT
processing dominates, and shortening the template had little impact
on this cost. The score counts are observed exploratory tail counts
from limited exposure. They carry no discovery significance.

The TM012 A/C overlap gives about 22.7% ideal same-arrival SNR loss.
On Run 01429 at nominal SNR 8, TM012 recovered 701 of 704 C injections
with C and 453 with A. On A injections it recovered 702 with A and
467 with C. Class B reduces the mismatch to the short VNA pole for
some modes, while losing recovery on some A-shaped signals. Noise
tail and timing summaries alone would miss the associated amplitude
bias. The measured sensitivity to the sampled PSD variation was small
compared with the loss from shape mismatch.

The evidence supports keeping the original reference in reconstruction.
The decisive next experiment is a calibrated complex RF-to-ADC sweep
or direct short injection with the science switch, LO, gain and pump
states recorded through the acquisition. This would test the input
plane, group delay, broadband response and whether the VNA pole is
visible with the same normalization in ADC data. The predecessor
policy remains tied to the reference template ID and compatibility
fingerprint. A future alternative requires its own versioned template
and normalization compatibility evidence.

[Run 01429 study JSON](/tmp/flash-v32-results/run01429-template-study.json) · [Run 01431 study JSON](/tmp/flash-v32-results/sequence/run01431-template-study.json)

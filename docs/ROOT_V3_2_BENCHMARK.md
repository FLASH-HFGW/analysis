# Run 01429 ROOT v3.2 benchmark

## Input and environment

Run 01429 was staged from the canonical MIDAS archive. The compressed byte count
was 9,310,514,217 and the local Adler-32 `e1fdf17f` matched GFAL. Staging took
21.077 s and the independent local checksum took 84.380 s. Archive publication
was outside the benchmark. The validated v3.1 receipt records 156,578,100 bytes
and Adler-32 `3fa4f62b`. The replay from staged RAW reproduced all 67 archived
logical datasets byte for byte.

BOR and the staged reference gave 5 MS/s, `I-iQhardware`, and zero-based IQ pairs
(0,1), (2,3), (4,5). There were 1,000 digitizer events in one serial continuity
segment, 1,048,576,000 valid received samples, 209 complete one-second windows
and 3,576,000 residual samples. Serial 452 had an invalid SPGP index/width
payload. Hardware continuity and precise PPS alignment remain unverified.
The BOR records the TWPA pump enabled at 7.891 GHz with setting −6.1. The nominal
digital mode centers are all +1.25 MHz.

Local worker `ui.cloudcnaf`, AMD EPYC 7413, Python 3.9.25, NumPy 2.0.2,
SciPy 1.13.1, h5py 3.14.0, HDF5 1.14.6, uproot 5.6.9. One configured FFT worker,
with OpenBLAS and OpenMP threads capped at one. Both ROOT writers used ZSTD
level 4. The Condor pool was reachable and advertised 88 slots. The benchmark
used the local worker and private scratch storage.

## Injection validation

The unit suite covers three colored noise spectra, deterministic complex
amplitude and phase recovery, injected arrivals one sample before, on and
after a processing boundary, threshold episode stitching across blocks and
separation across a discontinuity, coincidence spans and snippet merging.
Noise-only colored Gaussian simulations produced zero triggers at complex
RMS statistic 6. The measured-noise exercise trained on the first half of
Run 01429's first digitizer block, then injected 128 uniformly phased impulses
per nominal SNR and mode into the other half. Recovery required an arrival
within five samples of injection.

| Mode | Filtered variance / predicted | Noise-only triggers / searched samples | SNR 4 | SNR 6 | SNR 8 | SNR 12 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| TM010 | 0.9994 | 0 / 524,046 | 0/128 | 69/128 | 127/128 | 128/128 |
| TM011 | 0.9982 | 0 / 524,046 | 0/128 | 70/128 | 128/128 | 128/128 |
| TM012 | 0.9895 | 0 / 524,046 | 1/128 | 69/128 | 128/128 | 128/128 |

At SNR 8, mean timing bias was 0, −0.0078 and −0.0078 samples, respectively.
Median recovered-to-injected amplitude ratios were 1.016, 1.009 and 1.005.
Median absolute phase errors after correction for nominal carrier advance
at the recovered lag were 0.063, 0.055 and 0.057 rad. The normalized absolute
complementary covariance was 0.014, 0.011 and 0.006 in the held-out interval.
These results apply to the provisional injected model and the noise segment
tested. A physical response, inter-mode timing, run-wide background and
discovery significance require calibration.

## Reproduction

Run the v3.1 analyzer with its compact defaults, `--archive-midas-aux`,
and `--split-pairs '{"TM010":[0,1],"TM011":[2,3],"TM012":[4,5]}'`. Use
`examples/benchmark_iq_v32.py intermediate.h5 local31.root --canonical archived31.root`
to serialize and compare the local replay. For the initial retention and RAW
replay path, run:

```sh
python examples/reconstruct_iq_v32.py run01429.mid.gz local31.root test32.root \
  config/root_v32_run01429.json --raw-adler32 e1fdf17f \
  --retain matched all-threshold --replay-snippets
python examples/validate_iq_burst_v32.py run01429.mid.gz local31.root \
  config/root_v32_run01429.json
```

The initial pilot used `--max-events 6` with auxiliary archiving disabled
because a truncated scan lacks the end-of-run snapshot. It included
6,291,456 received samples, one valid spectral window, 4,957 threshold
episodes and 923,205 retained waveform samples.

BOR and EOR both record `With_TWPA=True` and pump enabled. The nominal IF
noise check integrated the archived one-second PSD within ±80 kHz of
the nominal digital center. The 5th–95th percentile ranges were
1.583–1.622 × 10⁻⁵ V² (TM010), 6.737–6.896 × 10⁻⁶ V² (TM011), and
2.547–2.608 × 10⁻⁶ V² (TM012). These are checks of band power stability
over the 209 windows. They do not measure transient correlations or validate
the full FFT-grid PSD model across the entire acquisition.

## Full-acquisition performance

The v3.2 path reuses the measured v3.1 reconstruction as its first stage.
The total adds the measured baseline and extension; there was one full
measurement per stage. A six-event pilot provided an initial readback and
a short repeat. The baseline replay started before the extension pilot
finished, and pilot development overlapped part of that replay on the
shared host. The full extension ran after baseline reconstruction and
comparison. No cache flush or machine-wide isolation was imposed.

Compute-only is the sum of instrumented ADC conversion, spectral,
statistical, detector, coincidence and snippet-planning phases. Staged
wall time also includes MIDAS reading, HDF5 writes, ROOT compression,
copying and validation. ROOT validation is timed separately. The baseline
analyzer includes its HDF5 checks in its enclosing wall time. Staging
and file checksum are shown only in the end-to-end row. There was no
archive publication. Peak RSS is the maximum of the sequential stages.

| Metric | v3.1 | v3.2 | Absolute difference | Relative difference |
| --- | ---: | ---: | ---: | ---: |
| RAW read/unpack (s) | 110.641 | 324.125 | +213.484 | +192.95% |
| ADC decode/conversion (s) | 5.740 | 7.453 | +1.713 | +29.84% |
| Existing spectral FFT/statistics (s) | 133.566 | 133.566 | +0.000 | +0.00% |
| Existing anomaly processing (s) | 13.057 | 13.057 | +0.000 | +0.00% |
| 3/5/7 threshold processing (s) | 0.000 | 33.486 | +33.486 | — |
| Matched filter including PSD fit and peak selection (s) | 0.000 | 155.236 | +155.236 | — |
| Coincidence catalogs and time slides (s) | 0.000 | 2.200 | +2.200 | — |
| Snippet interval planning (s) | 0.000 | 1.214 | +1.214 | — |
| ROOT serialization/compression incl. snippet selection (s) | 3.464 | 14.783 | +11.319 | +326.73% |
| Baseline copy (s) | 0.000 | 1.727 | +1.727 | — |
| ROOT validation (s) | 3.456 | 6.241 | +2.785 | +80.57% |
| Compute-only instrumented phases (s) | 152.364 | 346.213 | +193.848 | +127.23% |
| Total reconstruction from staged RAW (s) | 329.924 | 755.324 | +425.400 | +128.94% |
| End-to-end incl. staging and checksum (s) | 435.381 | 860.781 | +425.400 | +97.71% |
| CPU (s) | 292.704 | 657.993 | +365.289 | +124.80% |
| Peak RSS (MiB) | 722.324 | 928.973 | +206.648 | +28.61% |
| ROOT size (MB) | 156.578 | 1,549.891 | +1,393.313 | +889.85% |

## Storage and candidate counts

The local replay wrote 156,578,030 bytes. The v3.2 product wrote 1,549,891,423 bytes, an increase of 1,393,313,393 bytes. The isolated extension took 425.400 s wall time and 365.289 s CPU time.
At the observed rates and compression, 1,000 comparable runs would occupy 156.578 GB (v3.1) or 1549.891 GB (v3.2). This is conditional on comparable durations and candidate populations.
Incremental bytes per catalog candidate row were 1632.1 including shared waveforms, indexes and ROOT metadata. This denominator includes nested threshold rows. Compressed basket bytes were 1,372,317,006 for waveform data and its index, 0 for the matched candidate catalog alone, and 4,120,094 for coincidence records, tags and shifts.

| Mode | 3 RMS episodes | 5 RMS episodes | 7 RMS episodes | Filter candidates |
| --- | ---: | ---: | ---: | ---: |
| TM010 | 318,061 | 23 | 1 | 0 |
| TM011 | 221,401 | 0 | 0 | 0 |
| TM012 | 314,199 | 1 | 0 | 0 |

The snippet tree contains 721,884 merged intervals and 157,842,249 jointly stored samples.

The retained sample fraction was 15.05%. Waveform baskets and the
snippet index accounted for 98.5% of the file-size increase. Live
candidate records at the default trigger were all threshold episodes.
The matched-filter scan returned zero candidates at statistic 6.
At rerun, all 67 v3.1 datasets were compared byte for byte with
the v3.2 copy. Catalog references and interval ordering were verified.
For 25 distributed snippets in the first RAW block, the reader
reproduced the original ADC volts exactly in all three modes.

## Coincidence diagnostics

| Maximum full span | Two-mode threshold tuples | Three-mode threshold tuples |
| --- | ---: | ---: |
| 1 µs (5 samples) | 4,297 | 9 |
| 2 µs (10 samples, persisted) | 6,679 | 18 |
| 3 µs (15 samples) | 8,994 | 28 |

At 2 µs, the eight shifted controls ranged from 4,807 to 4,895
two-mode tuples and 3 to 11 three-mode tuples. The observed counts
exceed these controls. A joint digitizer index was verified across
the three modes. Cable and analog timing offsets remain uncalibrated,
and local circular shifts can remove fast shared noise or acquisition
artifacts. These counts alone do not characterize the cause of the
excess. Full-run cross-method and matched-only counts were zero.

## Storage stress and pilot repeatability

| Six-event scenario | Matched rows | Threshold rows | ADC samples | ROOT bytes | Increase over pilot v3.1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pilot v3.1 | — | — | — | 55,781,096 | — |
| Empty catalog fixture with noise diagnostics | 0 | 0 | 0 | 55,906,954 | 125,858 |
| Default filter trigger 6 | 0 | 4,957 | 923,205 | 64,038,692 | 8,257,596 |
| Elevated rate, filter trigger 2.8 | 4,035 | 4,957 | 1,550,779 | 69,611,888 | 13,830,792 |

The empty fixture tested the writer and schema overhead on a copy of
the pilot baseline using the same noise diagnostics. It took 0.223 s
including the copy and readback. The elevated-rate pilot took 3.229 s
for the extension. It contained 1,479, 1,299 and 1,257 matched rows by
mode, 107 two-mode tuples, two three-mode tuples, and 171 same-mode
cross-method associations. Matched baskets occupied 133,785 bytes
(33.2 compressed basket bytes per matched row). All 43 pilot datasets
matched the baseline in each reconstruction.

The v3.1 pilot analyzer plus ROOT conversion and validation took
approximately 4.200 and 3.244 s across two runs. The two equivalent
timed default extensions took 3.102 and 3.097 s, with 0.934 and 0.967 s
in the matched filter. Both v3.2 files were 64,038,692 bytes. These
short repeats reflect warm local execution. There is no full-run
variance estimate.

For follow-up, measure the impulse response and inter-mode group delays
with a shared calibrated injection, and then rerun the filter using
measured noise and lag-dependent backgrounds across several runs.
Benchmark waveform retention before scaling to production-sized batches.
Even with zero matched candidates, 3 RMS episodes drove the Run 01429
waveform cost. A follow-up should measure the effect of calibrated
snippet lengths and lossless ADC compression while retaining all
catalog rows. The three-pass RAW layout is the largest source of
additional read time and a separate target for optimization.

The validated scratch file on `ui.cloudcnaf` is
`/tmp/flash-v32-results/full32.root`. Its local replay baseline is
`/tmp/flash-v32-results/full31.root`. The test command
`python -m unittest discover -s examples -p 'test_iq*_v3*.py'`
passed 10 tests.

## Second iteration: selective retention and shared decoding

The optimized reconstruction starts from the same local v3.1 replay of
the verified 9,310,514,217-byte Run 01429 input, Adler-32 `e1fdf17f`.
It derives all threshold, matched and coincidence catalogs before
selecting waveforms. The default union consists of matched candidates,
5/7 RMS episodes and members of all-threshold two- or three-mode tuples.
A missing waveform reference is explicitly recorded as `-1`.

The baseline still requires one MIDAS pass. The initial extension used
two additional passes. The optimized extension uses one additional pass
and writes the decoded words needed for sparse waveform extraction to
temporary scratch, at a peak spool size of 12,582,912,000 bytes for
this run. Catalog semantics, ROOT ZSTD level 4 and the filter are
identical to the initial benchmark. The same local runtime and
single-thread limits were used. End-to-end totals use the same measured
baseline, staging and checksum times as the initial report. The
full-run measurements remain single observations on a shared host.

| Metric | v3.1 | Initial v3.2 | Optimized v3.2 |
| --- | ---: | ---: | ---: |
| MIDAS passes | 1 | 3 | 2 |
| RAW read and unpack (s) | 110.641 | 324.125 | 214.348 |
| ADC decode (s) | 5.740 | 7.453 | 6.573 |
| Matched-filter wall time (s) | — | 155.236 | 149.265 |
| Matched-filter CPU time (s) | — | — | 147.671 |
| 3/5/7 RMS catalog (s) | — | 33.486 | 30.957 |
| Coincidences and time shifts (s) | — | 2.200 | 2.237 |
| Decoded spool write and fetch (s) | — | — | 88.910 |
| ROOT serialization incl. snippet selection (s) | 3.464 | 14.783 | 4.075 |
| ROOT baseline and extension validation (s) | 3.456 | 6.241 | 4.909 |
| Extension from existing baseline (s) | — | 425.400 | 381.173 |
| Reconstruction from staged RAW (s) | 329.924 | 755.324 | 711.096 |
| End-to-end incl. staging and checksum (s) | 435.381 | 860.781 | 816.553 |
| Total CPU time (s) | 292.704 | 657.993 | 573.284 |
| Peak RSS (MiB) | 722.324 | 928.973 | 734.668 |
| ROOT file (bytes) | 156,578,030 | 1,549,891,423 | 186,661,414 |
| Retained snippets | 0 | 721,884 | 6,592 |
| Retained ADC time samples | 0 | 157,842,249 | 1,351,784 |
| Fraction of received ADC samples (%) | 0.000 | 15.053 | 0.129 |

The initial benchmark did not instrument matched-filter CPU separately.
The optimized extension saved 44.228 s of extension wall time and 109.776 s of RAW read/unpack time.
The complete v3.2 file shrank by 87.96% and is 19.21% larger than v3.1.

| Compressed basket bytes by extension object | Initial v3.2 | Optimized v3.2 |
| --- | ---: | ---: |
| `threshold` | 15,412,125 | 14,104,795 |
| `matched` | 0 | 0 |
| `tags` | 4,076,207 | 4,076,207 |
| `coincidences` | 43,195 | 43,195 |
| `cross_method` | 0 | 0 |
| `accidentals` | 692 | 692 |
| `snippets` | 7,999,387 | 75,774 |
| `adc` | 1,364,317,619 | 11,656,725 |
| Noise PSD and kernel trees | 87,374 | 87,374 |
| Extension overhead and metadata | 1,376,794 | 38,622 |
| Preserved v3.1 baseline file | 156,578,030 | 156,578,030 |

The optimized ROOT holds 1,351,784 received time indices across the six
original ADC channels. The 88.910 s spool overhead includes 14.332 s of
writes and 74.578 s of sparse reads. The reduced MIDAS processing and
waveform compression saved 44.228 s net from staged RAW. Faster scratch
or a bounded candidate-aware spool could reduce the remaining I/O. Any
bounded design must account for threshold episodes that extend across
events and waveform selections that depend on the finalized coincidence
catalog. ROOT validation timings above exclude the separate regression
audit against the initial prototype and original ADC banks.

| Mode | 3 RMS episodes | 5 RMS episodes | 7 RMS episodes | Matched candidates |
| --- | ---: | ---: | ---: | ---: |
| TM010 | 318,061 | 23 | 1 | 0 |
| TM011 | 221,401 | 0 | 0 | 0 |
| TM012 | 314,199 | 1 | 0 | 0 |

The default 2 µs coincidence window kept 6,679 two-mode and 18 three-mode
threshold tuples. Matched-only and mixed-method counts stayed at zero.
The eight exploratory shifts and their counts were preserved and do not
establish discovery significance.

The elevated-rate six-event pilot exercised all matched-candidate
parameters even though the default full-run filter produced no triggers.
Its 4,035 matched rows, 4,957 threshold rows, 109 coincidence tuples
and 171 cross-method associations matched the original pilot exactly.
The optimized pilot retained 3,575 intervals and 769,483 samples. It
wrote 62,840,910 bytes versus 69,611,888 bytes initially. The regression
check independently compared all retained pilot samples to MIDAS.

Run the optimized reconstruction and the independent audit in scratch:

```sh
python examples/reconstruct_iq_v32.py run01429.mid.gz local31.root optimized32.root \
  config/root_v32_run01429.json --raw-adler32 e1fdf17f
python examples/validate_iq_v32_retention.py initial32.root optimized32.root \
  --source run01429.mid.gz
```

The optimized output on `ui.cloudcnaf` is
`/tmp/flash-v32-results/full-optimized32.root`. The reference outputs
`full31.root` and `full32.root` are in the same scratch directory.

The independent full-run audit confirmed all 67 v3.1 datasets and every
scientific field of the threshold, matched, tag, coincidence, cross-method
and accidental catalogs byte for byte against the initial prototype.
The noise PSD, filter kernels and model provenance were also identical.
There were 840,421 threshold rows with the missing-snippet sentinel.
Every one of the 1,351,784 retained sample times matched all six original
MIDAS ADC words. All 12 targeted tests passed, including the existing
injection suite, retention cases and decoded-spool readback.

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

## Third iteration: threshold tiers and candidate-adjacent staging

The same staged Run 01429 MIDAS input and local v3.1 replay were used.
Totals add the historical measured baseline to each measured extension.
Compression remained ZSTD level 4, with one configured FFT worker and
the same local software environment. This is one full observation per
revision on a shared host. The separate regression audit and adaptive
study are outside the staged reconstruction wall time.

| Metric | v3.1 | Initial v3.2 | Optimized v3.2 | New v3.2 |
| --- | ---: | ---: | ---: | ---: |
| ROOT bytes | 156,578,030 | 1,549,891,423 | 186,661,414 | 187,469,564 |
| Staged reconstruction wall (s) | 329.924 | 755.324 | 711.096 | 703.979 |
| End-to-end incl. original staging and checksum (s) | 435.381 | 860.781 | 816.553 | 809.436 |
| Extension wall (s) | — | 425.400 | 381.173 | 374.055 |
| Total CPU (s) | 292.704 | 657.993 | 573.284 | 603.256 |
| Peak RSS (MiB) | 722.324 | 928.973 | 734.668 | 864.207 |
| MIDAS passes | 1 | 3 | 2 | 2 |
| Total RAW read/unpack (s) | 110.641 | 324.125 | 214.348 | 211.679 |
| Spool size (bytes) | 0 | 0 | 12,582,912,000 | 3,854,540,544 |
| Spool write + fetch (s) | — | — | 88.910 | 52.549 |
| Matched-filter wall (s) | — | 155.236 | 149.265 | 165.710 |
| Matched-filter CPU (s) | — | — | 147.671 | 164.177 |
| Coincidences and shifts (s) | — | 2.200 | 2.237 | 8.327 |
| Retained snippets | 0 | 721,884 | 6,592 | 6,592 |
| Retained ADC time samples | 0 | 157,842,249 | 1,351,784 | 1,351,784 |

New spool writes: 11.315 s. Sparse fetch: 41.233 s.
Extension wall change: -7.118 s. Spool reduction: 69.37%.

| Window (µs) | RMS | 010/011 | 010/012 | 011/012 | Triples | Pairs outside triples | Clusters |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 3 | 1,587 | 1,714 | 996 | 9 | 4,270 | 4,259 |
| 1 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| 1 | 7 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2 | 3 | 2,312 | 2,680 | 1,687 | 18 | 6,625 | 6,579 |
| 2 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2 | 7 | 0 | 0 | 0 | 0 | 0 | 0 |
| 3 | 3 | 2,963 | 3,689 | 2,342 | 28 | 8,910 | 8,820 |
| 3 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| 3 | 7 | 0 | 0 | 0 | 0 | 0 | 0 |

| Window (µs) | RMS | 010/011 | 010/012 | 011/012 | Triples |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 3 | 729–788 | 1,042–1,074 | 715–745 | 1–4 |
| 1 | 5 | 0–0 | 0–0 | 0–0 | 0–0 |
| 1 | 7 | 0–0 | 0–0 | 0–0 | 0–0 |
| 2 | 3 | 1,384–1,456 | 1,994–2,034 | 1,358–1,450 | 3–11 |
| 2 | 5 | 0–0 | 0–0 | 0–0 | 0–0 |
| 2 | 7 | 0–0 | 0–0 | 0–0 | 0–0 |
| 3 | 3 | 2,055–2,155 | 2,950–3,008 | 2,035–2,158 | 7–21 |
| 3 | 5 | 0–0 | 0–0 | 0–0 | 0–0 |
| 3 | 7 | 0–0 | 0–0 | 0–0 | 0–0 |

New-tree compressed basket bytes: {'threshold_parents': 555771, 'threshold_coincidences': 130808, 'threshold_clusters': 97027, 'threshold_background': 1626}

Observed pairs in the count table include pairs embedded in triples.
The outside-triples column excludes those pairs. The cluster column
counts distinct temporal components touching the specified cut.
The second table gives the ranges over eight shifted trials, all
computed within 50 ms strata in received coordinates. The 2 µs
3 RMS totals are 6,679 pairs and 18 triples, including 54 pair rows
inside triples. The 5 and 7 RMS coincidence counts are zero at all
windows. The sparse high-threshold counts and the limited shifted
controls support descriptive comparisons only. A read-only 5.5 RMS
peak recut returned three original 3 RMS rows, without recomputing
threshold intervals.

| Mode | 3 RMS episodes | 5 RMS episodes | 7 RMS episodes | Fixed-PSD matched candidates |
| --- | ---: | ---: | ---: | ---: |
| TM010 | 318,061 | 23 | 1 | 0 |
| TM011 | 221,401 | 0 | 0 | 0 |
| TM012 | 314,199 | 1 | 0 | 0 |

The candidate-adjacent decoded spool is 69.37% smaller and saves
36.361 s of scratch I/O. The staged reconstruction saved 7.118 s
in this observation. Extension CPU and peak RSS increased. The new
coincidence tables and sparse staging index account for additional
processing and memory. The filter model and operation order were
preserved. The filter timing difference alone does not estimate a
change in filtering complexity. No new snippets or sample times were
needed for the threshold tiers, since the 5/7 RMS episodes already
qualify for retention.

The independent full-run audit preserved all 67 baseline datasets, all
853,686 threshold episodes, the legacy coincidence, association and
shift tables, the exact primary 3 RMS tuple identities, and the fixed
PSD and filter diagnostics. Each of the 6,592 retained intervals and
all 1,351,784 sample times matched the previous coverage. All six
original int16 channels were checked directly against MIDAS at every
retained time. Every candidate snippet reference was unchanged. The
25 higher-threshold rows mapped to 24 distinct 3 RMS ancestors.
The 19 I/Q tests passed. Elevated-rate pilots again preserved all
4,035 matched rows and their parameter values. Two candidate-spool
pilot extensions took 3.343 and 3.390 s. A full-spool pilot with the
same new coincidence science took 3.411 s. The pilot spools used
35,160,576 and 75,497,472 bytes respectively.

### Paired adaptive-PSD study

The 11 held-out blocks span the start and 20 s steps through 200 s.
Each mode and arm searched 11,531,674 samples, or about 2.306 s of
evaluation time per mode. The study recorded zero noise-only
triggers at statistic 6 in either arm. All 33 adaptive training
regions passed the 7 RMS veto. The output NPZ contains two-sided
PSD arrays and the JSON identifies evaluation indices, preceding
training indices, normalization and injection outcomes.

| Mode | Adaptive/fixed local PSD band power range | Mean absolute variance error, fixed → adaptive | Median block 99.9% score quantile, fixed → adaptive | Recoveries at nominal SNR 6, fixed → adaptive |
| --- | ---: | ---: | ---: | ---: |
| TM010 | 0.965–0.996 | 1.75% → 0.66% | 2.619 → 2.641 | 754 → 799 |
| TM011 | 0.966–1.012 | 1.15% → 0.66% | 2.622 → 2.632 | 755 → 779 |
| TM012 | 0.958–1.013 | 1.74% → 0.66% | 2.618 → 2.638 | 713 → 749 |

Band power was integrated within ±80 kHz of the nominal IF. Variance
error measures absolute deviation of the complex normalized variance
from unity. There were 1,408 injections per mode and level in each
arm at a common amplitude scale set by the fixed model. At nominal
SNR 8 both arms recovered 1,406 per mode. At 12 both recovered all
1,408. At SNR 4 the fixed/adaptive totals across all modes were 8
and 11. At SNR 8 the absolute mean timing offset was under 0.005 samples,
the median amplitude ratios ranged from 1.000 to 1.006 and median
absolute phase errors ranged from 0.057 to 0.061 rad. The phase
summary removes nominal carrier rotation associated with sample
lag.

The fixed arm used 12.258 CPU seconds including initial training.
The adaptive evaluations used 12.235 CPU seconds plus 2.757 for
PSD updates. Each updated filter added 35,336 bytes of resident model
arrays while both filters were present. The combined study peaked
at 284.3 MiB RSS, including FFT and Welch workspaces and the stored
diagnostic PSDs. This RSS is a combined measurement. It does not
isolate peak allocator overhead per arm.

The adaptive arm improved variance normalization and near-trigger
recovery in these blocks. Its evaluation tail was also slightly
higher. The comparison combines a training cadence change with a
median rather than mean Welch estimator. The limited held-out
exposure and single-run comparison support keeping the fixed filter
as the reconstruction reference. A longer paired test with a
fixed-median control would help distinguish the effect of robust
estimation from cadence and compare recovery at matched false-trigger
rates.

The validated ROOT file is
`/tmp/flash-v32-results/full-multilevel32.root` on `ui.cloudcnaf`.
Adaptive diagnostics are in `full-adaptive.json` and `full-psds.npz`
in the same scratch directory.

## Fourth iteration: single MIDAS pass and predecessor PSD

Run 01429 was reconstructed from the same verified staged acquisition.
The certified mode consumed accepted blocks through a two-block queue,
with the baseline and burst analysis overlapping on the same host. The
final certificate was verified against the newly computed same-run values.
The prior two-pass path used sequential phases. These are shared-host
wall timings, with one configured FFT worker in each scientific consumer.
Other isolated benchmark jobs overlapped the new measurements.

| Metric | Previous two-pass v3.2 | Certified one-pass v3.2 |
| --- | ---: | ---: |
| Complete MIDAS decoding passes | 2 | 1 |
| RAW read/decompression | 211.679 s | 114.606 s |
| Baseline and concurrent burst phase | — | 428.526 s |
| Threshold processing | 39.807 s | 46.887 s |
| Filter wall / CPU | 165.710 / 164.177 s | 181.344 / 167.303 s |
| Coincidences and shifts | 8.327 s | 8.168 s |
| Post-catalog snippet planning | 0.145 s | 0.145 s |
| ADC scratch peak | 3,854,540,544 bytes | 3,854,540,544 bytes |
| ADC scratch write + fetch | 52.549 s | 53.613 s |
| ROOT write and waveform serialization | — | 7.036 s |
| Structural validation | — | 5.417 s |
| Total staged-RAW reconstruction | 703.979 s | 493.982 s |
| End-to-end with the original staging/checksum | 809.436 s | 599.439 s |
| Total CPU | 603.256 s | 606.030 s |
| Peak RSS | 864.207 MiB | 1,260.586 MiB |
| Final ROOT size | 187,469,564 bytes | 187,469,780 bytes |

The measured wall reduction was 209.997 s (29.8%). The certified run
had zero deferred ADC frames. Its ADC scratch, 190,793,449-byte HDF5
baseline and ROOT file coexisted during finalization, for approximately
4.233 GB of temporary products. Independent regression readback is a
separate audit and is excluded from all reconstruction timings.
Normalized thresholds and the fixed-PSD filter used the same arithmetic
as the two-pass reference.

Six pilot events required 75,497,472 bytes for native ADC words.
ZSTD-1 frame compression stored 54,513,146 bytes at 0.101 s of encoder
CPU. Byte-plane shuffling followed by the same codec stored 48,039,479
bytes at 0.192 s. The byte-plane pilot decoded exactly back to the
original words. It is a smaller candidate for the exact deferred
representation, with a CPU tradeoff. The full fallback benchmark uses
the original frame encoding. The six-lane cache is needed for samples
whose final classification depends on the global mean and RMS.

### Run sequence and warm-start compatibility

Run 01429 reproduced all 67 baseline datasets, all 853,686 threshold
rows, the legacy and 3/5/7 coincidence tuples and clusters, and every
fixed-PSD noise diagnostic. Its 2 µs 3 RMS catalog has 6,679 pairs and
18 triples. There are zero 5/7 RMS tuples and zero fixed-PSD candidates.
The independent audit verified all six original words at each of the
1,351,784 retained sample times and the 6,592 intervals. The elevated
six-event pilot matched all 4,035 matched candidates in both certified
and deferred one-pass paths. Certified pilot repeats took 4.885 and
7.281 s on the shared host. The 23 I/Q tests include early inherited
filter eligibility, discontinuity reset, checksum rejection, and
lossless frame limits.

The valid Run 01429 record was rejected for Run 01430 because
the Run 01429 CryoSwitch state changed between BOR and EOR.
The recorded receiver, ADC, LO and template fingerprints for
01430–01432 agree at both endpoints. Each run has 1,000 accepted
digitizer events in one segment and 209 complete one-second windows.
Their staged RAW files were verified byte for byte against the
read-only canonical mount and have Adler-32 values `4132e66e`,
`b6da8d79` and `73987a8b`. Direct GFAL checksum queries returned
HTTP 401. The mount comparison and complete reconstruction provided
the checks used here. The ODB supplied the switch, TWPA and pump
states. An independent FET readback was unavailable.

To keep the benchmark bounded in time, predecessor fits were prepared
from the verified RAW training blocks and archived v3.1 statistics.
The new one-pass reconstructions ran concurrently on the shared host
and validated all 67 v3.1 datasets independently for each acquisition.
Each post-validation export agreed with its prepared model body,
including every PSD bin, except for its UTC creation timestamp.
The exports always represent current-run measurements.
In particular, Run 01432 uses the fresh measurement from 01431,
rather than passing on the 01430 PSD. All runs used the certified
same-acquisition streaming path independently of PSD selection.

| Run | Applied PSD source | Staged wall | CPU | Peak RSS | ROOT bytes | Threshold rows | Matched rows | 3 RMS pairs / triples at 2 µs |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01430 | Current run | 499.750 s | 599.612 s | 1,252.6 MiB | 187,374,955 | 853,558 | 0 | 6,559 / 13 |
| 01431 | 01430 | 524.768 s | 640.984 s | 1,257.6 MiB | 187,704,446 | 856,630 | 0 | 6,758 / 21 |
| 01432 | 01431 | 514.835 s | 614.733 s | 1,248.4 MiB | 187,331,850 | 851,232 | 0 | 6,684 / 26 |

All three runs used exactly one MIDAS pass. The 5/7 RMS tuples were
zero at 2 µs in each. A complex matched-filter threshold of 6 produced
zero full-run candidates. With the inherited PSD, filtering entered
the first segment at the 121-sample boundary guard rather than
after the 524,288 training samples plus guard. Convolution support
and ADC timing stayed in the target acquisition.

| Run | Current noise RMS in mV (010 / 011 / 012) | Applied RMS in mV (010 / 011 / 012) | Local PSD band p95/p05 range |
| --- | --- | --- | --- |
| 01430 | 9.7001 / 6.1999 / 3.8225 | 9.7001 / 6.1999 / 3.8225 | 1.030–1.037 |
| 01431 | 9.7388 / 6.2099 / 3.8450 | 9.7001 / 6.1999 / 3.8225 | 1.043–1.048 |
| 01432 | 9.5778 / 6.1451 / 3.7853 | 9.7388 / 6.2099 / 3.8450 | 1.017–1.020 |

Across TM010/TM011/TM012, the current training-band powers for
01431 relative to 01430 were 1.0204 / 0.9957 / 1.0143. For 01432
relative to 01431 they were 0.9589 / 0.9888 / 0.9724. The corresponding
run-wide median band-power ratios were 1.0016 / 1.0038 / 1.0047 and
0.9863 / 0.9795 / 0.9803.

### Paired same-estimator noise comparison

Runs 01431 and 01432 compare A (current fixed), B (predecessor
fixed) and C (predecessor plus 20 s updates), all with mean Welch.
Each arm uses 11 held-out blocks and 34,595,022 evaluated sample
times summed across the three modes. Updates only train on a past
block, with the same 7 RMS peak veto. Each injection amplitude is
set by the same current-fixed model noise scale in all three arms.
All arms use the archived global centering convention. PSD training
uses only earlier ADC blocks for an evaluation interval.
All arms produced zero noise-only triggers in this limited exposure.

| Run | Arm | Mean absolute variance error | Recovery at nominal SNR 6 / 4,224 | Recovery at nominal SNR 8 / 4,224 | Arm CPU |
| --- | --- | ---: | ---: | ---: | ---: |
| 01431 | A | 1.590% | 2,218 | 4,213 | 11.072 s |
| 01431 | B | 1.648% | 2,277 | 4,214 | 11.105 s |
| 01431 | C | 0.549% | 2,259 | 4,215 | 11.199 + 0.282 s |
| 01432 | A | 1.060% | 2,246 | 4,220 | 10.769 s |
| 01432 | B | 2.045% | 2,039 | 4,215 | 10.365 s |
| 01432 | C | 0.618% | 2,155 | 4,217 | 10.527 + 0.280 s |

Arm C lists evaluation and PSD fit CPU separately. Combined study
peak RSS was 297.6 MiB for 01431 and 298.2 MiB for 01432, including
all arms, FFT workspaces and diagnostic spectra. A transient updated
model used 35,336 bytes of resident arrays. The median
99.9th-percentile score in 01431 was 2.632, 2.651 and 2.646 for A/B/C,
and 2.657, 2.615 and 2.640 in 01432. At nominal SNR 8, median absolute
timing error was zero samples in each arm. Median amplitude ratios
were 1.0036–1.0049 and lag-corrected absolute phase errors were
0.0577–0.0595 rad. All arms recovered all SNR 12 injections.
On the fresh-reference run 01430, fixed mean Welch recovered
2,288/4,224 at SNR 6 and 4,211/4,224 at SNR 8. Its separate
current-run adaptive median-Welch control recovered 2,234 and 4,209.

The matched hardware state was sufficient to reuse the PSD under
the documented policy. It did not prevent changes in normalization
and recovery from one run to the next. Mean-Welch updates reduced
variance error in both warm-start runs. At nominal SNR 6 their
recovery ranked between the two fixed arms in each run. These are
descriptive model-injection results, and adaptive operation remains
outside the producer. The 01429 output is `full-certified32.root`
under `/tmp/flash-v32-results` on `ui.cloudcnaf`. The sequence outputs,
exported records and sampled PSD studies are under its `sequence`
directory.


### Deferred one-pass fallback without a statistics certificate

The corrected full deferred run also passed the bitwise regression
against the two-pass reference, including its PSD and kernel trees,
threshold catalog, all coincidence tiers and clustered associations.
Its retained ADC words matched the independently verified certified
output. The first deferred attempt supplied the sampling rate as a JSON
scalar and changed float32 Welch rounding. It was excluded from the
validated benchmark. The corrected path uses the archived NumPy scalar,
and the same precision is used by the paired study described above.

| Metric | Deferred one-pass v3.2 |
| --- | ---: |
| Complete MIDAS decoding passes | 1 |
| RAW read/decompression | 113.491 s |
| Baseline and frame capture | 402.203 s |
| Deferred burst scan | 271.430 s |
| Threshold processing | 36.741 s |
| Filter wall / CPU | 141.027 / 139.722 s |
| Coincidences and shifts | 8.030 s |
| Post-catalog snippet planning | 0.137 s |
| Encoded ADC frames | 9,079,217,920 bytes |
| Peak ADC scratch | 9,137,047,072 bytes |
| Peak total temporary products | 9,327,840,521 bytes |
| Frame write / replay | 22.119 / 81.265 s |
| Candidate spool write / fetch | 10.270 / 9.396 s |
| ROOT write and waveform serialization | 4.686 s |
| Structural validation | 5.548 s |
| Total staged-RAW reconstruction | 703.245 s |
| End-to-end with the original staging/checksum | 808.702 s |
| CPU | 586.027 s |
| Peak RSS | 1,224.004 MiB |
| Output | 187,469,780 bytes |

The deferred path takes one bank-decoding pass even for unseen runs,
but stores all six accepted ADC lanes in compressed form. In this
measurement it was 0.734 s faster than the historical
two-pass run. Releasing consumed frame batches avoided holding the
entire candidate spool and the entire frame store simultaneously.
A compact, exact path for previously unseen acquisitions remains
open. The validated deferred output is `full-single-exact32.root`
in the Run 01429 scratch directory.

## Fifth iteration: cold operation, certificate accounting and template calibration

### Run 01429 certificate accounting

The staged RAW again matched authoritative Adler-32 `e1fdf17f`.
Registration used the validated local v3.1 baseline and took 83.564 s
wall and 13.545 CPU s. The compressed RAW hash read accounted for
78.574 s. Reference validation, hashing, library startup and writing
the manifest took the remaining 4.990 s together. Registration
performed zero MIDAS decodes.

The measured certified launch with that manifest took 579.979 s from
staged RAW. The preflight was 90.602 s wall and 14.431 CPU s, including
86.978 s for the compressed RAW checksums. The producer took 488.383 s
wall and 578.542 CPU s, including one complete MIDAS decode. It used
3,854,540,544 bytes of peak ADC scratch, 4,232,803,794 bytes of total
temporary products and 1,274.2 MiB peak producer RSS. The producer
recorded 132.963 s of RAW read/unpack, 161.265 s of filter wall time
(158.798 CPU s) and 4.109 s of structural validation. The separate
scientific audit passed against the validated v3.2 product. The output
was 187,469,801 bytes.

| Scope from staged RAW | Full MIDAS decodes | Additional compressed RAW checksum reads | Wall (s) | CPU (s) |
| --- | ---: | ---: | ---: | ---: |
| Replay with an existing registered certificate, measured | 1 | 1 | 579.979 | 592.972 |
| Register an available baseline and replay, sum of measured components | 1 | 2 | 663.543 | 606.517 |
| Build a v3.1 baseline, register and replay, sum of measured components | 2 | 2 | 993.467 | 899.221 |

The last row includes the historical 329.924 s staged v3.1 baseline
and its 292.704 CPU s, measured from the same Run 01429 input. Building
that native baseline used about 347 MB for HDF5 and ROOT together.
Sequential prerequisite and replay scratch are not added as if they
coexisted. The last two rows sum phases and were not monolithic timed
jobs. Add a single RAW staging transfer if starting from the archive.
The prior 21.077 s staging measurement is a separate observed component.
An already included checksum read must not be added again. The earlier
493.982 s certified figure is a producer-only observation with a
pre-existing validated baseline. It excludes creating that baseline,
registration and launch preflight.

Certificate absence or failed preflight selects cold processing. A
failure discovered during final certified validation exits without a
result. A retry is a new invocation and counts as another MIDAS pass.
The identity manifest remains usable across retries if both staged
RAW and native ROOT baseline still match. A previous run's PSD has
no role in certifying the current acquisition's statistics.

### Autonomous Run 01429 and scratch tradeoff

| Metric | Word cache, previous | Byte planes, current |
| --- | ---: | ---: |
| Complete MIDAS decoding passes | 1 | 1 |
| Staged producer wall (s) | 703.245 | 867.902 |
| Producer CPU (s) | 586.027 | 694.128 |
| Peak producer RSS (MiB) | 1,224.0 | 1,210.4 |
| RAW read and unpack (s) | 113.491 | 118.533 |
| Baseline and frame capture (s) | 402.203 | 477.979 |
| Deferred burst scan (s) | 271.430 | 307.729 |
| Threshold processing (s) | 36.741 | 39.127 |
| Filter wall / CPU (s) | 141.027 / 139.722 | 146.590 / 145.091 |
| Threshold/coincidence finalization and snippet planning (s) | 8.167 | 8.214 |
| Encoded ADC bytes | 9,079,217,920 | 8,001,553,369 |
| Peak ADC scratch (bytes) | 9,137,047,072 | 8,059,382,521 |
| Peak total temporary products (bytes) | 9,327,840,521 | 8,250,175,970 |
| Frame write / replay (s) | 22.119 / 81.265 | 37.738 / 109.175 |
| ROOT write and waveform serialization (s) | 4.686 | 6.314 |
| ROOT structural validation (s) | 5.548 | 7.514 |
| ROOT bytes | 187,469,780 | 187,469,802 |

Byte planes reduced peak ADC scratch by **1.078 GB (11.8%)**. They
increased measured wall time under shared-host conditions. The
word-cache alternative remains selectable. The first six events
gave the following lossless codec comparison, with all words checked
after decoding.

| Representation | Encoded bytes | Encoder CPU (s) |
| --- | ---: | ---: |
| Words, ZSTD-1 | 54,513,146 | 0.107 |
| Byte planes, ZSTD-1 | 48,039,479 | 0.191 |
| Byte planes, ZSTD-3 | 48,312,164 | 0.232 |
| Byte planes, ZSTD-6 | 47,717,763 | 0.745 |
| Byte planes, cramjam default LZ4 | 55,351,994 | 1.280 |

The lane-wise marginal ADC entropies were 8.75–10.13 bits per word.
These are descriptive sample statistics. Inter-sample dependence
can permit lower rates. ZSTD-6 saved only 0.32 MB beyond ZSTD-1 in
the pilot for nearly four times the encoding CPU. Byte-plane ZSTD-1
is the lowest scratch choice fully benchmarked on this acquisition.

The exact cold algorithm needs the final complex mean and AC RMS
for global thresholding and sample-wise centering before complex64
rounding in the filter. Replacing that centering with a late scalar
correction after convolution changes operation order. Without a
same-acquisition certificate or a proved exclusion bound, early
samples may still affect candidate ranking, threshold intervals
and coincidence-dependent waveform selection. The measured cold
path retains the six ADC lanes in lossless batches for that reason.
It discards completed batches during deferred evaluation. A more
compact general exact algorithm remains open.

The full byte-plane run preserved the 67 baseline datasets,
853,686 original threshold episodes, all 3/5/7 coincidence catalogs
and clusters and all reference-filter diagnostics exactly. The
independent audit compared each of the 1,351,784 retained sample
times across six ADC channels directly to the original MIDAS words.
The eligible legacy 2 µs 3 RMS pairs/triples remained 6,679/18.
The 5/7 counts, and default fixed matched-filter count, remained
zero. Both new 01429 ROOT products stay in private scratch.
[Cold ROOT](/tmp/flash-v32-results/full-plane32.root) · [Operational certified ROOT](/tmp/flash-v32-results/full-operational-certified32.root)

The retrieved Run 00680 covariance record, VNA calibration identities,
authoritative filter parameter table and paired Run 01429/01431
template study are in the dedicated calibration report.
[Matched-filter calibration and provenance](ROOT_V3_2_MATCHED_FILTER_CALIBRATION.md)

### Compatible sequence check

The verified 01430–01432 acquisitions retain their previously
benchmarked certified one-pass results (499.750, 524.768 and 514.835 s
producer wall time). New six-event codec pilots on all three runs
preserved every ADC word and showed similar scratch savings.

| Run | Word ZSTD-1 bytes | Byte-plane ZSTD-1 bytes | Byte-plane write / replay (s) |
| --- | ---: | ---: | ---: |
| 01430 | 54,470,763 | 48,006,438 | 0.236 / 0.271 |
| 01431 | 54,501,443 | 48,031,095 | 0.222 / 0.259 |
| 01432 | 54,417,662 | 47,961,343 | 0.240 / 0.257 |

The Run 01431 full cold run used the staged-input launcher without
a same-acquisition certificate. Its eligible PSD predecessor was the
post-validation current-run export from 01430. The fixed filter
remained the reference template and exported a fresh noise model
derived from Run 01431 for later runs. Run 01430 and Run 01432 were
not rerun in full with the byte-plane codec in this iteration.

Run 01431 launched cold in 898.731 s wall from staged RAW.
Preflight took 103.746 s wall and 14.120 CPU s.
It made one compressed checksum read and selected cold mode before
decoding. The producer took 792.879 s wall and 641.039
CPU s, used one complete MIDAS pass, and peaked at
931.6 MiB RSS, 8,059,220,350 bytes of ADC scratch
and 8,249,999,790 bytes of total temporary products.
It wrote 187,703,800 ROOT bytes. The scientific audit against
the earlier inherited certified product matched all 67 datasets,
856,630 threshold episodes, the threshold coincidence tiers and
clusters, fixed-PSD diagnostics and every retained ADC word. It
preserved 6,673 snippets with 1,368,711 ADC sample times. The default matched
candidate count remained zero. The 2 µs 3 RMS pairs/triples were
6,758/21 and the 5/7 counts were zero.

All 27 I/Q tests passed. The suite includes both lossless frame
layouts, certificate selection and identity checks, and synthetic
complex-pole recovery and overlap invariance. The held-out
template study also used verified Run 01431 ADC data with independent
noise training.
[Run 01431 cold ROOT](/tmp/flash-v32-results/sequence/run01431-plane32.root)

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
to serialize and compare the local replay, then run:

```sh
python examples/reconstruct_iq_v32.py run01429.mid.gz local31.root test32.root \
  config/root_v32_run01429.json --raw-adler32 e1fdf17f
python examples/validate_iq_burst_v32.py run01429.mid.gz local31.root \
  config/root_v32_run01429.json
```

The initial pilot used `--max-events 6` with auxiliary archiving disabled
because a truncated scan lacks the end-of-run snapshot. It included
6,291,456 received samples, one valid spectral window, 4,957 threshold
episodes and 923,205 retained waveform samples.

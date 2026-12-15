#!/usr/bin/env python3
import argparse, hashlib, json
from pathlib import Path
import numpy as np
import uproot
MODES=("TM010","TM011","TM012")
PAIRS=("TM010_TM011","TM010_TM012","TM011_TM012")

def _dataset_values(root, path):
    """Read an HDF5-native array converted to a ROOT TTree value branch."""
    tree = root[path]
    arrays = tree.arrays(library="np")
    if set(arrays) != {"value"}:
        raise ValueError(f"native array contract invalid: {path}")
    return arrays["value"]

def validate_psd(root, schema, resolved):
    contract = schema.get("spectral_psd")
    spectra = resolved.get("spectra", {})
    required = {"kind", "unit", "input_grid_hz", "bin_width_hz", "complete_windows",
                "samples_used", "samples_per_window", "frequency_first_hz",
                "frequency_last_hz", "bin_count", "normalization"}
    if not isinstance(contract, dict) or not required <= set(contract):
        raise ValueError("Revision 3 PSD schema contract missing")
    bin_hz = float(spectra["mean_bin_hz"])
    fs = float(resolved["derived"]["sample_rate_hz"])
    windows_s = float(spectra["mean_windows_seconds"])
    window_samples = int(contract["samples_per_window"])
    expected_count = int(round(fs / bin_hz))
    if (contract["kind"] != "mean_incoherent_bilateral_psd" or contract["unit"] != "V^2/Hz"
            or float(contract["bin_width_hz"]) != bin_hz
            or int(contract["bin_count"]) != expected_count
            or int(contract["complete_windows"]) <= 0
            or int(contract["samples_used"]) != int(contract["complete_windows"]) * window_samples
            or not np.isclose(float(contract["input_grid_hz"]), fs / window_samples)
            or not np.isclose(window_samples, fs * windows_s)
            or not np.isclose(float(contract["frequency_first_hz"]), -fs/2)
            or not np.isclose(float(contract["frequency_last_hz"]), fs/2-bin_hz)):
        raise ValueError("Revision 3 PSD frequency or temporal contract invalid")
    normalization = contract["normalization"]
    if normalization != {
        "fft": "complex FFT divided by input window sample count",
        "power": "absolute square before incoherent window mean",
        "rebin": "width-weighted mean of input PSD densities",
        "accumulation_dtype": "float64",
        "storage_dtype": spectra["storage_dtype"],
    }:
        raise ValueError("Revision 3 PSD normalization contract invalid")
    covariance = _dataset_values(root, "revision3/adc_covariance_v2")
    mean = _dataset_values(root, "revision3/adc_mean_v")
    pairs = schema["channel_pairs"]
    for mode in MODES:
        tree = root[f"{mode}/Spectra/mean_psd"]
        values = tree.arrays(library="np")["value"]
        if values.shape != (expected_count,) or values.dtype != np.dtype("<f4"):
            raise ValueError(f"Revision 3 mean PSD structure invalid for {mode}")
        if not np.all(np.isfinite(values)) or np.any(values < 0):
            raise ValueError(f"Revision 3 mean PSD values invalid for {mode}")
        ci, cq = map(int, pairs[mode])
        expected_power = covariance[ci, ci] + covariance[cq, cq] + mean[ci]**2 + mean[cq]**2
        actual_power = np.sum(values.astype(np.float64)) * bin_hz
        if not np.isclose(actual_power, expected_power, rtol=3e-4, atol=1e-18):
            raise ValueError(f"Revision 3 PSD normalization mismatch for {mode}")


def validate_filter_diagnostics(root, resolved):
    names = set(root.classnames(cycle=False))
    found = {mode: set() for mode in MODES}
    for name in names:
        parts = name.split("/")
        if len(parts) == 5 and parts[:2] == ["BurstV32", "noise"] and parts[3] in MODES:
            found[parts[3]].add(parts[2])
    if any(not segments for segments in found.values()):
        raise ValueError("matched-filter diagnostics missing for one or more modes")
    for mode, segments in found.items():
        for segment in segments:
            prefix = f"BurstV32/noise/{segment}/{mode}"
            for leaf in ("psd", "kernel", "model"):
                if f"{prefix}/{leaf}" not in names:
                    raise ValueError(f"matched-filter diagnostic missing: {prefix}/{leaf}")
            psd = root[f"{prefix}/psd"].arrays(library="np")["v2_per_hz"]
            kernel = root[f"{prefix}/kernel"].arrays(library="np")
            if psd.ndim != 1 or not len(psd) or psd.dtype != np.dtype("<f4"):
                raise ValueError(f"invalid training PSD diagnostic: {prefix}/psd")
            if set(kernel) != {"real", "imag"} or len(kernel["real"]) == 0 or kernel["real"].shape != kernel["imag"].shape:
                raise ValueError(f"invalid matched-filter kernel diagnostic: {prefix}/kernel")
            model = json.loads(str(root[f"{prefix}/model"]))
            required = {"center_hz", "decay_s", "training_start", "training_samples", "psd_floor", "sigma_v", "radius", "kind", "template_decay_multiples", "psd_floor_relative_to_median", "welch_nfft"}
            if not required <= set(model) or int(model["training_samples"]) <= 0:
                raise ValueError(f"matched-filter model provenance incomplete: {prefix}/model")
            configured = resolved["matched_filter"]
            if (float(model["template_decay_multiples"]) != float(configured["template_decay_multiples"])
                    or float(model["psd_floor_relative_to_median"]) != float(configured["psd_floor_relative_to_median"])
                    or int(model["welch_nfft"]) != int(configured["welch_nfft"])
                    or float(model["decay_s"]) != float(configured["decay_times_s"][mode])):
                raise ValueError(f"matched-filter applied parameters differ from configuration: {prefix}/model")
def canonical(v): return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=True)
def validate(path,config_path,run):
    with uproot.open(path) as root:
        schema=json.loads(str(root["BurstV32/schema"]))
        if schema.get("version")!="root-v32-production-3" or schema.get("policy")!="3.2-production-revision3": raise ValueError("Revision 3 schema marker missing")
        supplied=json.loads(Path(config_path).read_text()); digest=hashlib.sha256(canonical(supplied).encode()).hexdigest()
        if str(root["BurstV32/config_sha256"])!=digest: raise ValueError("configuration digest mismatch")
        if json.loads(str(root["BurstV32/config_input_json"]))!=supplied: raise ValueError("configuration snapshot mismatch")
        resolved=json.loads(str(root["BurstV32/config_resolved_json"]))
        if int(resolved["derived"]["run"])!=run: raise ValueError("resolved run mismatch")
        validate_psd(root, schema, resolved)
        validate_filter_diagnostics(root, resolved)
        r3_attrs=json.loads(str(root["revision3/Attributes"]))
        required_attrs={"policy", "population", "sample_count", "random_valid_intervals",
                        "random_interval_samples", "random_seed_policy", "axis_convention",
                        "phase_difference_pairs"}
        if not required_attrs <= set(r3_attrs) or r3_attrs["policy"] != "3.2-production-revision3":
            raise ValueError("Revision 3 attribute contract missing")
        count=int(r3_attrs["sample_count"])
        cov=_dataset_values(root, "revision3/adc_covariance_v2"); mean=_dataset_values(root, "revision3/adc_mean_v")
        if cov.shape!=(6,6) or mean.shape!=(6,) or not np.all(np.isfinite(cov)): raise ValueError("covariance/mean invalid")
        for mode in MODES:
            base="revision3/"+mode+"/"
            if _dataset_values(root, base+"iq_histogram").shape!=(2,1024): raise ValueError("I/Q histogram shape")
            for suffix,shape in (("ac_amplitude_histogram",(1024,)),("phase_histogram",(360,)),("iq_constellation",(256,256))):
                if _dataset_values(root, base+suffix).shape!=shape: raise ValueError("histogram shape")
        total=0
        for pair in PAIRS:
            values=_dataset_values(root, "revision3/phase_difference_"+pair)
            if values.shape!=(360,) or np.any(values<0): raise ValueError("phase histogram invalid")
            total+=int(values.sum())
        if total>3*count: raise ValueError("phase population exceeds samples")
        catalog=root["revision3/random_noise_catalog"].arrays(library="np"); adc=_dataset_values(root, "revision3/random_noise_adc"); n=len(catalog["start"])
        if adc.shape!=(n*5000,6) or adc.dtype!=np.dtype("int16") or np.any(catalog["stop"]-catalog["start"]!=5000): raise ValueError("random ADC contract invalid")
        if int(r3_attrs["random_valid_intervals"])!=n: raise ValueError("random count mismatch")
        return {"run":run,"sample_count":count,"random_intervals":n,"phase_difference_counts":total,"bytes":path.stat().st_size,"config_sha256":digest}
def main():
    p=argparse.ArgumentParser(); p.add_argument("root",type=Path); p.add_argument("config",type=Path); p.add_argument("--run",type=int,required=True); a=p.parse_args(); print(json.dumps(validate(a.root,a.config,a.run),indent=2))
if __name__=="__main__": main()

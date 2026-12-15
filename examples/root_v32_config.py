import hashlib,json,math
from pathlib import Path
MODES=("TM010","TM011","TM012")
POLICY="3.2-production-revision3"
SCHEMA="root-v32-production-3"
def canonical_json(value): return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True)
def digest(value): return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
def validate(c):
 r={"config_version","schema","spectra","threshold","matched_filter","coincidences","event_snippets","noise_snippets","histograms","vna_validation","output","processing"}
 m=r-set(c)
 if m: raise ValueError("configuration missing sections: "+", ".join(sorted(m)))
 if c["schema"]!=SCHEMA: raise ValueError("unsupported configuration schema")
 if (type(c["spectra"]["sample_rate_hz"]) not in (int, float)
     or not math.isfinite(float(c["spectra"]["sample_rate_hz"])) or float(c["spectra"]["sample_rate_hz"]) <= 0
     or type(c["spectra"]["mean_bin_hz"]) not in (int, float)
     or not math.isfinite(float(c["spectra"]["mean_bin_hz"])) or float(c["spectra"]["mean_bin_hz"]) <= 0
     or not math.isclose(float(c["spectra"]["sample_rate_hz"]) / float(c["spectra"]["mean_bin_hz"]),
                        round(float(c["spectra"]["sample_rate_hz"]) / float(c["spectra"]["mean_bin_hz"])))):
  raise ValueError("invalid Revision 3 spectral configuration")
 mf=c["matched_filter"]
 if set(mf["decay_times_s"])!=set(MODES) or any(float(mf["decay_times_s"][m])<=0 for m in MODES): raise ValueError("invalid matched-filter decay times")
 if (type(mf["template_decay_multiples"]) not in (int, float)
     or not math.isfinite(float(mf["template_decay_multiples"])) or float(mf["template_decay_multiples"]) <= 0
     or type(mf["psd_floor_relative_to_median"]) not in (int, float)
     or not math.isfinite(float(mf["psd_floor_relative_to_median"])) or float(mf["psd_floor_relative_to_median"]) <= 0
     or type(mf["welch_nfft"]) is not int or mf["welch_nfft"] <= 0
     or type(mf["snr_threshold"]) not in (int, float) or not math.isfinite(float(mf["snr_threshold"])) or float(mf["snr_threshold"]) <= 0
     or type(mf["welch_overlap_fraction"]) not in (int, float) or not math.isfinite(float(mf["welch_overlap_fraction"]))
     or not 0 <= float(mf["welch_overlap_fraction"]) < 1):
  raise ValueError("invalid matched-filter parameter type or range")
 if c["coincidences"]["primary_window_us"] not in c["coincidences"]["windows_us"]: raise ValueError("primary coincidence window is not configured")
 if c["event_snippets"]["channels"]!=6 or c["noise_snippets"]["samples"]<=0 or c["noise_snippets"]["seconds_per_interval"]!=1: raise ValueError("invalid ADC snippet configuration")
 if c["vna_validation"]["policy"]!="diagnostic_only" or not 0<=c["vna_validation"]["tau_relative_warning_fraction"]<1: raise ValueError("invalid VNA configuration")
 if not math.isfinite(float(c["processing"]["max_scratch_gib"])) or float(c["processing"]["max_scratch_gib"])<=0: raise ValueError("invalid processing.max_scratch_gib")
 if "native_anomalies" in c["processing"] and type(c["processing"]["native_anomalies"]) is not bool: raise ValueError("invalid processing.native_anomalies")
def load(path):
 c=json.loads(Path(path).read_text()); validate(c); return c,canonical_json(c),digest(c)
def resolved(c,run,fs_hz,lo,software_commit):
 r=json.loads(canonical_json(c)); mf=r["matched_filter"]; samples={m:int(math.ceil(mf["template_decay_multiples"]*mf["decay_times_s"][m]*fs_hz)) for m in MODES}; radius=int(round(mf["local_max_radius_s"]*fs_hz))
 r["derived"]={"run":int(run),"sample_rate_hz":float(fs_hz),"native_anomalies":bool(r["processing"].get("native_anomalies", True)),"lo":lo,"software_commit":software_commit,"policy":POLICY,"template_samples":samples,"kernel_coefficients":{m:2*samples[m]+1 for m in MODES},"local_max_radius_samples":radius,"guard_samples":max(samples.values())+radius+1,"config_sha256":digest(c)}
 return r

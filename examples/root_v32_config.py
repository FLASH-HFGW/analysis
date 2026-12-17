import hashlib,json,math
from pathlib import Path
MODES=("TM010","TM011","TM012")
POLICY_R4="3.2-production-revision4-adaptive-causal-v1"
POLICY="3.2-production-revision5-configurable"
SCHEMA_R4="root-v32-production-4"
SCHEMA="root-v32-production-5"
def canonical_json(value): return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True)
def digest(value): return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
def validate(c):
 r={"config_version","schema","spectra","threshold","matched_filter","event_snippets","noise_snippets","histograms","vna_validation","output","processing","resources","storage","environment","coincidences","offline_analysis"}
 m=r-set(c)
 if set(c)-r-{"run"}: raise ValueError("configuration has unknown sections: "+", ".join(sorted(set(c)-r)))
 if c["schema"] not in (SCHEMA_R4, SCHEMA): raise ValueError("unsupported configuration schema")
 r5 = c["schema"] == SCHEMA
 required = set(r) - {"coincidences", "offline_analysis"} | ({"offline_analysis"} if r5 else {"coincidences"})
 m=required-set(c)
 if m: raise ValueError("configuration missing sections: "+", ".join(sorted(m)))
 if not r5 and "offline_analysis" in c: raise ValueError("offline_analysis is Revision 5 only")
 if r5:
  allowed = {
   "spectra":{"accumulation_dtype","archive_bin_hz","bilateral","fft_window","mean_windows_seconds","remove_archived","sample_rate_hz","storage_dtype"},
   "threshold":{"rms_multiples","adaptive_noise_rejection_rms","global_centering","global_scalar_statistics","strict_exceedance","waveform_retention"},
   "matched_filter":{"decay_times_s","if_source","local_max_radius_s","psd_floor_relative_to_median","snr_threshold","template_decay_multiples","welch_detrending","welch_nfft","welch_overlap_fraction","welch_window"},
   "coincidences":{"background_epoch_s","background_shift_step_s","background_trials","primary_window_us","time_shift_stratum_s","time_shifts","windows_us"},
   "offline_analysis":{"background_epoch_s","background_shift_step_s","background_trials","primary_window_us","time_shift_stratum_s","time_shifts","windows_us"},
   "event_snippets":{"channels","clip_to_segments","dtype","merge","post_us","pre_us"},
   "noise_snippets":{"duration_s","seed_policy","samples","seconds_per_interval","uniform_valid_starts"},
   "histograms":{"amplitude_ac_bins","constellation_bins","iq_bins","overflow","phase_bins","phase_convention","phase_difference_bins"},
   "vna_validation":{"first_expected_run","fit_result_paths","policy","tau_relative_warning_fraction"},
   "output":{"atomic_promotion","canonical_name","collision_policy","compression","compression_level","policy","temporary_suffix_policy","transfer_checksum"},
   "processing":{"adaptive_selection_policy","adaptive_streaming","adaptive_update_policy","adc_chunk_samples","catalog_buffer_rows","centering_policy","derived_catalogs","deterministic","max_rss_gib","max_scratch_gib","native_anomalies","ring_limit_samples","single_raw_decode","threshold_waveform_requests","training_samples"},
   "resources":{"application_rss_limit_gib","diagnostic_retention","htcondor_cpu","htcondor_disk_gib","htcondor_memory_gib","output_transfer_policy","temporary_storage_limit_gib"},
   "storage":{"authentication","checksum","endpoint","production_directory","raw_directory","retry_count","timeout_s"},
   "environment":{"certificate_dir","cvmfs_python_path","flash_library_path","midas_path","module","python","python_no_user_site","required_modules","threads"}}
  for section, keys in allowed.items():
   if section not in c: continue
   if set(c[section]) != keys:
    raise ValueError(f"{section} has unknown or missing fields: {sorted(set(c[section]) ^ keys)}")
 if r5 and set(c["threshold"]) != {"rms_multiples","adaptive_noise_rejection_rms","global_centering","global_scalar_statistics","strict_exceedance","waveform_retention"}: raise ValueError("Revision 5 threshold schema mismatch")
 if (type(c["spectra"]["sample_rate_hz"]) not in (int, float)
     or not math.isfinite(float(c["spectra"]["sample_rate_hz"])) or float(c["spectra"]["sample_rate_hz"]) <= 0
     or c["spectra"].get("archive_bin_hz") != 1):
  raise ValueError("invalid Revision 4 spectral configuration")
 if c["processing"].get("threshold_waveform_requests") is not False or (r5 and c["processing"].get("derived_catalogs") is not False):
  raise ValueError("Revision 4 adaptive settings are not enabled")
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
 offline = c["offline_analysis"] if r5 else c["coincidences"]
 if offline["primary_window_us"] not in offline["windows_us"] or offline.get("background_trials", offline.get("time_shifts")) != offline.get("time_shifts"):
  raise ValueError("invalid offline-analysis configuration")
 if c["event_snippets"]["channels"]!=6 or c["noise_snippets"]["samples"]<=0 or c["noise_snippets"]["seconds_per_interval"]!=1: raise ValueError("invalid ADC snippet configuration")
 if c["vna_validation"]["policy"]!="diagnostic_only" or not 0<=c["vna_validation"]["tau_relative_warning_fraction"]<1: raise ValueError("invalid VNA configuration")
 if not math.isfinite(float(c["processing"]["max_scratch_gib"])) or float(c["processing"]["max_scratch_gib"])<=0: raise ValueError("invalid processing.max_scratch_gib")
 if "native_anomalies" in c["processing"] and type(c["processing"]["native_anomalies"]) is not bool: raise ValueError("invalid processing.native_anomalies")
 if r5:
  if c["storage"]["checksum"] != c["output"]["transfer_checksum"]: raise ValueError("storage and output checksum policies differ")
  thresholds=c["threshold"]["rms_multiples"]
  if thresholds != sorted(set(thresholds)) or any(type(x) is not int or x <= 0 for x in thresholds): raise ValueError("invalid threshold list")
  if type(c["threshold"]["adaptive_noise_rejection_rms"]) not in (int,float) or c["threshold"]["adaptive_noise_rejection_rms"] <= 0: raise ValueError("invalid adaptive noise rejection threshold")
  if c["output"].get("policy") != POLICY: raise ValueError("Revision 5 policy mismatch")
  for section in ("resources","storage","environment"):
   if not isinstance(c[section], dict) or not c[section]: raise ValueError("missing "+section+" configuration")
  env=c["environment"]
  if type(env["threads"]) is not int or env["threads"] < 1 or env["python_no_user_site"] is not True:
   raise ValueError("unsupported Python environment configuration")
  if not all(isinstance(x, str) and x for x in env["required_modules"]):
   raise ValueError("invalid required module list")
  storage=c["storage"]
  if storage["endpoint"] != "davs://xfer-archive.cr.cnaf.infn.it:8443" or storage["raw_directory"] != "flash/data/LNF" or storage["production_directory"] != "flash/analysis/autoreco/Run3/v3.2":
   raise ValueError("unsupported CNAF storage configuration")
  if type(storage["retry_count"]) is not int or storage["retry_count"] < 1 or float(storage["timeout_s"]) <= 0:
   raise ValueError("invalid storage retry/timeout configuration")
  out=c["output"]
  if out["compression"] not in ("zstd", "zlib", "lz4", "none") or type(out["compression_level"]) is not int or out["compression_level"] < 0:
   raise ValueError("unsupported ROOT compression configuration")
  res=c["resources"]
  for key in ("application_rss_limit_gib", "htcondor_memory_gib", "htcondor_disk_gib", "temporary_storage_limit_gib"):
   if float(res[key]) <= 0: raise ValueError("invalid resource limit: "+key)
  if float(res["application_rss_limit_gib"]) > float(c["processing"]["max_rss_gib"]):
   raise ValueError("resource RSS limit exceeds processing limit")
def load(path):
 c=json.loads(Path(path).read_text()); validate(c); return c,canonical_json(c),digest(c)
def resolved(c,run,fs_hz,lo,software_commit):
 r=json.loads(canonical_json(c)); mf=r["matched_filter"]; samples={m:int(math.ceil(mf["template_decay_multiples"]*mf["decay_times_s"][m]*fs_hz)) for m in MODES}; radius=int(round(mf["local_max_radius_s"]*fs_hz))
 r["derived"]={"run":int(run),"sample_rate_hz":float(fs_hz),"native_anomalies":bool(r["processing"].get("native_anomalies", True)),"lo":lo,"software_commit":software_commit,"policy":r["output"]["policy"],"schema":r["schema"],"template_samples":samples,"kernel_coefficients":{m:2*samples[m]+1 for m in MODES},"local_max_radius_samples":radius,"guard_samples":max(samples.values())+radius+1,"config_sha256":digest(c)}
 return r

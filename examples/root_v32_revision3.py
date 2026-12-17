import hashlib
import json
import numpy as np
MODES=("TM010","TM011","TM012")
class Revision3Accumulator:
    def __init__(self, meta, config, run):
        self.fs=int(round(float(meta["fs_hz"])))
        self.scale=np.asarray(json.loads(meta["bor_settings_json"])["Channel_range_mV"],float)[:6]*(0.002/65535)
        self.pairs=json.loads(meta["pairs_json"]); self.config=config; self.run=int(run)
        noise_cfg=config.get("noise_snippets", {})
        self.hist_cfg=config.get("histograms", {})
        self.seed_policy=str(noise_cfg.get("seed_policy", "sha256(run,policy)"))
        seed_policy=self.seed_policy
        seed=int.from_bytes(hashlib.sha256((str(run)+":"+seed_policy).encode()).digest()[:8],"little")
        self.rng=np.random.default_rng(seed); self.count=0
        self.sum6=np.zeros(6,np.float64); self.outer=np.zeros((6,6),np.float64)
        self.sumz={m:0j for m in MODES}; self.sumabs2={m:0.0 for m in MODES}
        self.random_samples=int(noise_cfg.get("samples", 5000))
        self.iq=[np.zeros((2,int(self.hist_cfg.get("iq_bins", 1024))),np.int64) for _ in MODES]
        self.ac=[np.zeros(int(self.hist_cfg.get("amplitude_ac_bins", 1024)),np.int64) for _ in MODES]; self.phase=[np.zeros(int(self.hist_cfg.get("phase_bins", 360)),np.int64) for _ in MODES]
        cb=int(self.hist_cfg.get("constellation_bins", 256)); self.const=[np.zeros((cb,cb),np.int64) for _ in MODES]; self.phase_diff=[np.zeros(int(self.hist_cfg.get("phase_difference_bins", 360)),np.int64) for _ in range(3)]
        self.random={}; self.random_starts={}; self.random_masks={}; self.seg_first={}; self.seg_max={}; self.means={}
    def _candidate(self, segment, sec):
        key=(int(segment),int(sec))
        if key not in self.random:
            start=int(self.rng.integers(0,max(1,self.fs-self.random_samples)))+sec*self.fs
            self.random[key]=np.zeros((6,self.random_samples),np.int16)
            self.random[key][...] = -32768
            self.random_starts[key]=start
            self.random_masks[key]=np.zeros(self.random_samples, dtype=bool)
            self.seg_max.setdefault(int(segment),0)
        return self.random[key], self.random_starts[key]
    def feed(self, segment, start, words):
        words=np.asarray(words,dtype=np.int16); n=words.shape[1]; stop=int(start+n); seg=int(segment)
        self.seg_first.setdefault(seg,int(start)); self.seg_max[seg]=max(self.seg_max.get(seg,0),stop)
        volts=words.astype(np.float64)*self.scale[:,None]; self.count+=n
        self.sum6+=volts.sum(axis=1); self.outer+=volts@volts.T
        centered = {}
        for mi,m in enumerate(MODES):
            ci,cq=self.pairs[m]; z=volts[ci]-1j*volts[cq]
            center=self.means.get(m,0j); ac=z-center
            centered[m] = ac
            self.sumz[m] += z.sum(); self.sumabs2[m] += float(np.sum(np.abs(ac)**2))
            self.iq[mi][0]+=np.histogram(volts[ci],np.linspace(-self.scale[ci]*32768,self.scale[ci]*32768,int(self.hist_cfg.get("iq_bins", 1024))+1))[0]
            self.iq[mi][1]+=np.histogram(volts[cq],np.linspace(-self.scale[cq]*32768,self.scale[cq]*32768,int(self.hist_cfg.get("iq_bins", 1024))+1))[0]
            self.ac[mi]+=np.histogram(np.abs(ac),np.linspace(0,max(self.scale[ci],self.scale[cq])*46341,int(self.hist_cfg.get("amplitude_ac_bins", 1024))+1))[0]
            self.phase[mi]+=np.histogram(np.angle(ac),np.linspace(-np.pi,np.pi,int(self.hist_cfg.get("phase_bins", 360))+1))[0]
            lim=max(self.scale[ci],self.scale[cq])*32768; self.const[mi]+=np.histogram2d(ac.real,ac.imag,bins=int(self.hist_cfg.get("constellation_bins", 256)),range=[[-lim,lim],[-lim,lim]])[0].astype(np.int64)
            self.means[m] = self.sumz[m] / self.count
        base=self.seg_first[seg]
        for sec in range(max(0,(start-base)//self.fs),(stop-base)//self.fs+1):
            key=(seg,sec); arr,random_start=self._candidate(seg,sec); lo=max(start,base+random_start); hi=min(stop,base+random_start+self.random_samples)
            if lo<hi:
                a,b=lo-(base+random_start),hi-(base+random_start)
                arr[:,a:b]=words[:,lo-start:hi-start]
                self.random_masks[key][a:b]=True
        for pi,(left,right) in enumerate((("TM010","TM011"),("TM010","TM012"),("TM011","TM012"))):
            valid=(np.abs(centered[left])>0)&(np.abs(centered[right])>0)
            self.phase_diff[pi]+=np.histogram(np.angle(centered[left][valid]*np.conj(centered[right][valid])),np.linspace(-np.pi,np.pi,int(self.hist_cfg.get("phase_difference_bins", 360))+1))[0]
    def finish(self,h5,thresholds=None,matched=None):
        g=h5.require_group("revision3"); g.attrs["policy"]=self.config.get("output", {}).get("policy", "3.2-production-revision4-adaptive-causal-v1"); g.attrs["population"]="all valid ADC samples"; g.attrs["sample_count"]=self.count
        g.attrs["axis_convention"]="I/Q original volts; AC amplitude and phase use the causal running complex mean; phase [-pi,pi)"
        g.attrs["centering_policy"]="causal block-updated running mean; exact global scalar means/covariance are stored separately"
        g.attrs["policy_version"]=self.config.get("output", {}).get("policy", "3.2-production-revision4-adaptive-causal-v1")
        if not self.count: raise ValueError("Revision 3 accumulator received no samples")
        mean=self.sum6/self.count; g.create_dataset("adc_covariance_v2",data=self.outer/self.count-mean[:,None]*mean[None,:]); g.create_dataset("adc_mean_v",data=mean)
        for mi,m in enumerate(MODES):
            mg=g.require_group(m); mg.create_dataset("iq_histogram",data=self.iq[mi]); mg.create_dataset("ac_amplitude_histogram",data=self.ac[mi]); mg.create_dataset("phase_histogram",data=self.phase[mi]); mg.create_dataset("iq_constellation",data=self.const[mi])
        for i,name in enumerate(("TM010_TM011","TM010_TM012","TM011_TM012")): g.create_dataset("phase_difference_"+name,data=self.phase_diff[i])
        rows=[]; samples=[]
        threshold_rows = list(thresholds) if thresholds is not None else []
        matched_rows = list(matched) if matched is not None else []
        def overlap_mask(start, stop):
            mask = 0
            for row in threshold_rows:
                if int(row[0]) != int(seg) or int(row[4]) <= start or int(row[3]) >= stop:
                    continue
                try: bit = list(self.config["threshold"]["rms_multiples"]).index(int(row[2]))
                except ValueError: continue
                mask |= 1 << bit
            matched_hit = any(int(row[0]) == int(seg) and int(row[2]) >= start and int(row[2]) < stop for row in matched_rows)
            return mask, int(matched_hit)
        # The policy is one interval per complete acquisition second.  A
        # candidate in a partial final second may be fully captured, but is
        # still ineligible and must not be serialized.
        for (seg,sec),arr in sorted(self.random.items()):
            base=self.seg_first[seg]
            complete_seconds=(self.seg_max[seg]-base)//self.fs
            if sec >= complete_seconds:
                continue
            base=self.seg_first[seg]; start=base+self.random_starts[(seg,sec)]
            volts=arr.astype(np.float64)*self.scale[:,None]
            rms=[]
            for m in MODES:
                i,q=self.pairs[m]; z=volts[i]-1j*volts[q]-self.means.get(m,0j)
                rms.append(float(np.sqrt(np.mean(np.abs(z)**2))))
            if self.config.get("schema") == "root-v32-production-5":
                mask, matched_hit = overlap_mask(start, start+self.random_samples)
                rows.append((seg,start,start+self.random_samples,0,*rms,mask,matched_hit));
            else:
                rows.append((seg,start,start+self.random_samples,0,*rms,0,0,0,0))
            samples.append(arr.T)
        dt=(([('segment','i8'),('start','i8'),('stop','i8'),('adc_offset','i8'),('rms_tm010','f8'),('rms_tm011','f8'),('rms_tm012','f8'),('overlap_threshold_mask','i8'),('matched_overlap','i1')] if self.config.get("schema") == "root-v32-production-5" else [('segment','i8'),('start','i8'),('stop','i8'),('adc_offset','i8'),('rms_tm010','f8'),('rms_tm011','f8'),('rms_tm012','f8'),('overlap_3rms','i1'),('overlap_5rms','i1'),('overlap_7rms','i1'),('matched_overlap','i1')]))
        g.create_dataset("random_noise_catalog",data=np.asarray(rows,dtype=dt))
        g.create_dataset("random_noise_adc",data=np.concatenate(samples) if samples else np.empty((0,6),np.int16))
        g.attrs["random_seed_policy"]=self.seed_policy; g.attrs["random_interval_samples"]=self.random_samples
        g.attrs["random_valid_intervals"]=len(rows)
        g.attrs["phase_difference_pairs"]="TM010_TM011,TM010_TM012,TM011_TM012"

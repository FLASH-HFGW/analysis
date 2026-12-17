"""Deterministic producer -> projector -> validator Revision 5 integration test."""
import json, tempfile, unittest
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
import uproot

from examples import reconstruct_iq_v32_single as producer
from campaign.root_v32.project_production_compact import project
from campaign.root_v32.validate_production_compact import validate

MODES=("TM010","TM011","TM012")

class Bank:
    def __init__(self, data, kind=5): self.data, self.type = data, kind
class Header:
    def __init__(self, serial, internal=False): self.serial_number=serial; self.timestamp=1700000000+serial; self.event_id=1; self._internal=internal
    def is_midas_internal_event(self): return self._internal
    def is_eor_event(self): return self._internal
class Event:
    def __init__(self, serial, words=None, internal=False):
        self.header=Header(serial, internal)
        self.banks={} if internal else {f"SPE{i}":Bank(words[i]) for i in range(6)} | {"SPGP":Bank(np.empty(0,np.uint32),6)}
class Reader:
    def __init__(self, events, odb): self.events=events; self.odb=odb
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def __iter__(self): return iter(self.events)
    def get_bor_odb_dump(self): return SimpleNamespace(data=self.odb)

def odb():
    return {"Equipment":{"NetBox":{"Settings":{"Sampling_rate_MS":5.0,"Channel_range_mV":[2000]*6,"IQ_channel_pairs":{"TM010":[0,1],"TM011":[2,3],"TM012":[4,5]}}},"LocalOscill":{"Variables":{"freq RS":8735869000.,"freq Teled Ch1":43723000.,"freq Teled Ch2":104057000.}},"VNA":{"vnaCalib":{"freq_mode1":8737119000.,"freq_mode2":8780842000.,"freq_mode3":8841176000.}}},"Runinfo":{"Run number":56753}}

def events():
    block=1_000_000; rng=np.random.default_rng(20251216); positions={1_000_120,1_999_980,4_000_140,7_000_200}
    for serial in range(10):
        words=rng.normal(0,180,(6,block)).round().astype(np.int16)
        base=serial*block
        for peak in positions:
            if base <= peak < base+block:
                for k in range(600):
                    j=peak-base+k; amp=15000*np.exp(-k/80)
                    ph=2*np.pi*1_250_000*k/5_000_000
                    for ci,cq in ((0,1),(2,3),(4,5)):
                        if j < block:
                            words[ci,j]=np.clip(words[ci,j]+amp*np.cos(ph),-32768,32767)
                            words[cq,j]=np.clip(words[cq,j]+amp*np.sin(ph),-32768,32767)
        yield Event(serial+1, words)
    yield Event(11, internal=True)

class Revision5SyntheticE2ETest(unittest.TestCase):
    def run_case(self, thresholds):
        with tempfile.TemporaryDirectory(prefix="r5-e2e-") as d:
            root=Path(d); raw=root/"synthetic.mid"; raw.write_bytes(b"deterministic synthetic MIDAS placeholder")
            cfg=json.loads(Path(__file__).parents[2].joinpath("config/root_v32_production.json").read_text())
            cfg["run"]=56753; cfg["threshold"]["rms_multiples"]=thresholds
            config=root/"config.json"; config.write_text(json.dumps(cfg,sort_keys=True))
            native=root/"native.root"
            args=[str(raw),str(native),str(config),"--raw-adler32","00000001","--software-commit","synthetic-test"]
            fake=lambda *unused, **kwargs: Reader(list(events()), odb())
            class DummyArchive:
                def __init__(self, out):
                    cal=out.create_group("calibration")
                    from examples.iq_acquisition_metadata import extract_coordinates
                    cal.attrs["nominal_coordinates_json"] = json.dumps(extract_coordinates(odb()))
                def finish(self, meta, eor): pass
            with patch.object(producer, "CapturingReader", fake), patch.object(producer, "Archive", DummyArchive), patch("iq_root_worker.group_complete", lambda out: {}), patch("sys.argv", ["reconstruct_iq_v32_single.py",*args]):
                producer.main()
            compact=root/"compact.root"; project(native,compact,56753)
            result=validate(native,compact,None,56753)
            with uproot.open(native) as f:
                self.assertGreater(f["BurstV32/threshold"].num_entries,0)
                self.assertGreater(f["BurstV32/matched"].num_entries,0)
                self.assertEqual(f["revision3/random_noise_adc"]["value"].interpretation.numpy_dtype, np.dtype((np.int16,(6,))))
                self.assertEqual(json.loads(str(f["BurstV32/schema"]))["threshold_rms_multiples"], thresholds)
                names=set(f.classnames(cycle=False)); self.assertFalse(any(any(x in n for x in ("threshold_parents", "/tags", "cross_method", "coincidence_aggregate", "threshold_background")) for n in names))
            self.assertGreater(result["matched"],0)
            self.assertGreater(result["threshold"],0)
            return result
    def test_default_and_alternative_threshold_lists(self):
        self.run_case([5,7,9])
        self.run_case([4,6,8,10])

if __name__ == "__main__": unittest.main()

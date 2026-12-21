import json
import tempfile
import unittest
import numpy as np
from pathlib import Path
from unittest import mock

from examples import root_v32_config
from examples.iq_v32_catalog import Rows, EPISODE, MATCHED, primary_coincidence_aggregate
from campaign.root_v32 import generate_submission, stage2_worker
from campaign.root_v32.validate_production_compact import complete_random_mask


class Revision5OperationalTest(unittest.TestCase):
    def test_configured_cnaf_destination(self):
        config, _, _ = root_v32_config.load(Path("config/root_v32_production.json"))
        destination = config["storage"]["endpoint"].rstrip("/") + "/" + config["storage"]["production_directory"].strip("/") + "/" + config["output"]["canonical_name"].replace("NNNNN", "06753")
        self.assertEqual(destination, "davs://xfer-archive.cr.cnaf.infn.it:8443/flash/analysis/autoreco/Run3/v3.2/run06753_iq_v3.2.root")

    def test_generator_records_resolved_config_and_validation_only(self):
        with tempfile.TemporaryDirectory() as d:
            repo=Path(d)/"repo"; repo.mkdir(); (repo/"campaign/root_v32").mkdir(parents=True)
            (repo/"campaign/root_v32/stage2_worker.sh").write_text("#!/bin/sh\n")
            bundle=Path(d)/"bundle"; bundle.mkdir()
            (bundle/"source.tar.gz").write_bytes(b"bundle")
            with mock.patch.object(generate_submission, "build", return_value=("a"*40, "b"*64)):
                out=Path(d)/"job"
                generate_submission.write_job(repo, 6753, {"url":"u","bytes":1,"sha256":"c"*64,"adler32":"d"*8}, out, Path("config/root_v32_production.json"), "validation_only", "attempt-unique")
            job=json.loads((out/"job.json").read_text())
            config=json.loads((out/"run-config.json").read_text())
            self.assertEqual(config["run"], 6753)
            self.assertEqual(job["publication_mode"], "validation_only")
            self.assertEqual(job["run_config_sha256"], root_v32_config.digest(config))
            self.assertEqual(config["storage"]["production_directory"], "flash/analysis/autoreco/Run3/v3.2")
            self.assertIn('+FlashV32Attempt = "attempt-unique"', (out / "run06753.sub").read_text())
            self.assertIn('+FlashV32Workflow = "autoreco-v32"', (out / "run06753.sub").read_text())

    def test_worker_rejects_resource_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/"source/examples").mkdir(parents=True)
            (root/"source/examples/root_v32_config.py").write_text(Path("examples/root_v32_config.py").read_text())
            config=json.loads(Path("config/root_v32_production.json").read_text()); config["run"]=6753
            (root/"run-config.json").write_text(json.dumps(config))
            import os
            old=os.getcwd(); os.chdir(root)
            try:
                with self.assertRaises(ValueError):
                    stage2_worker.load_authoritative_config({"config_file":"run-config.json","config_sha256":root_v32_config.digest({k:v for k,v in config.items() if k != "run"}),"run_config_sha256":root_v32_config.digest(config)}, 6753, {"scratch_limit_gib":1,"disk_reserve_gib":80})
            finally: os.chdir(old)


    def test_random_interval_may_span_contiguous_callbacks(self):
        timing = {"segment": np.array([4,4,4]), "received_index": np.array([985000000,987758592,988758592]), "samples": np.array([2758592,1000000,1500000])}
        catalog = {"segment": np.array([4]), "start": np.array([987755475]), "stop": np.array([987760475])}
        self.assertTrue(bool(complete_random_mask(timing, catalog, 5_000_000, 5000)[0]))
        timing["received_index"][1] += 1
        with self.assertRaises(ValueError): complete_random_mask(timing, catalog, 5_000_000, 5000)

    def test_threshold_coincidences_keep_tiers_separate(self):
        with tempfile.TemporaryDirectory() as d:
            e=Rows(d, EPISODE); m=Rows(d, MATCHED)
            e.append((0,0,5,100,110,105,10.)); e.append((0,1,7,100,110,105,14.))
            e.flush(); m.flush()
            rows=primary_coincidence_aggregate(e,m,5_000_000,(2,))
            tiers={row[2] for row in rows if row[4]==0 and row[5]==0}
            self.assertEqual(tiers,{5,7})
            e.close(); m.close()

if __name__ == "__main__": unittest.main()

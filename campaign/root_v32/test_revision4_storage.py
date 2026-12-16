import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run3_storage


class Revision4StorageTest(unittest.TestCase):
    def test_strict_existing_root_requires_exact_size_and_adler32(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "compact.root"
            path.write_bytes(b"validated compact fixture")
            identity = run3_storage.local_identity(path)
            calls = []
            def fake_gfal(tool, *args, **kwargs):
                calls.append((tool, args))
                if tool == "sum":
                    return "ADLER32: " + identity["local_adler32"]
                return ""
            with patch.object(run3_storage, "gfal", side_effect=fake_gfal), \
                 patch.object(run3_storage, "size", side_effect=[identity["size"], identity["size"]]):
                result = run3_storage.publish(path, "gfal://existing/compact.root",
                                               run=90001, strict_identity=True)
            self.assertEqual(result["remote_size"], identity["size"])
            self.assertEqual(result["remote_adler32"], identity["local_adler32"])
            self.assertFalse(any(tool == "copy" for tool, _ in calls))

    def test_strict_existing_root_rejects_size_mismatch_without_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "compact.root"
            path.write_bytes(b"validated compact fixture")
            with patch.object(run3_storage, "gfal"), patch.object(run3_storage, "size", return_value=999):
                with self.assertRaises(ValueError):
                    run3_storage.publish(path, "gfal://existing/incompatible.root",
                                          run=90001, strict_identity=True)


    def test_strict_new_root_returns_exact_remote_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "compact.root"
            path.write_bytes(b"validated compact fixture")
            identity = run3_storage.local_identity(path)
            with patch.object(run3_storage, "gfal"), \
                 patch.object(run3_storage, "size", side_effect=[None, identity["size"], identity["size"]]), \
                 patch.object(run3_storage, "verify", return_value={"remote_size": identity["size"], "remote_adler32": identity["local_adler32"]}) as verify:
                result = run3_storage.publish(path, "gfal://new/compact.root", run=90001, strict_identity=True)
            self.assertEqual(verify.call_args_list[-1].args, ("gfal://new/compact.root", identity))
            self.assertEqual(len(verify.call_args_list), 2)
            self.assertEqual(result["remote_adler32"], identity["local_adler32"])

if __name__ == "__main__":
    unittest.main()

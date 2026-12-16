import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

from build_source_bundle import build
from verify_source_bundle import verify_archive, verify_extracted, REQUIRED_ENTRIES


class SourceBundleIntegrationTest(unittest.TestCase):
    def make_repo(self, root):
        source_root = Path(__file__).resolve().parents[2]
        for relative in REQUIRED_ENTRIES:
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_root / relative, target)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Source Bundle Test"], cwd=root, check=True)
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "fixture"], cwd=root, check=True)
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()

    def test_clean_build_extraction_metadata_and_determinism(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            commit = self.make_repo(repo)
            first = Path(directory) / "first"
            second = Path(directory) / "second"
            first_commit, first_digest = build(repo, first)
            second_commit, second_digest = build(repo, second)
            self.assertEqual((first_commit, second_commit), (commit, commit))
            self.assertEqual(first_digest, second_digest)
            self.assertEqual(
                hashlib.sha256((first / "source.tar.gz").read_bytes()).hexdigest(),
                (first / "source.sha256").read_text().split()[0])
            self.assertEqual((first / "commit").read_text().strip(), commit)
            extract = Path(directory) / "worker" / "source"
            extract.mkdir(parents=True)
            with tarfile.open(first / "source.tar.gz", "r:gz") as archive:
                archive.extractall(extract)
            verify_extracted(extract)
            self.assertFalse((extract / "source").exists())
            self.assertTrue(verify_archive(first / "source.tar.gz", first_digest, commit))

    def test_modified_tracked_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            self.make_repo(repo)
            target = repo / REQUIRED_ENTRIES[0]
            target.write_text(target.read_text() + "\nchanged\n")
            with self.assertRaisesRegex(RuntimeError, "dirty worktree"):
                build(repo, Path(directory) / "bundle")

    def test_untracked_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            self.make_repo(repo)
            (repo / "untracked.txt").write_text("untracked\n")
            with self.assertRaisesRegex(RuntimeError, "dirty worktree"):
                build(repo, Path(directory) / "bundle")

    def test_corrupted_archive_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            commit = self.make_repo(repo)
            bundle = Path(directory) / "bundle"
            _, digest = build(repo, bundle)
            corrupted = Path(directory) / "corrupted.tar.gz"
            data = bytearray((bundle / "source.tar.gz").read_bytes())
            data[len(data) // 2] ^= 1
            corrupted.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                verify_archive(corrupted, digest, commit)

    def test_worker_paths_are_explicit_and_modules_are_available(self):
        launcher = (Path(__file__).resolve().parent / "stage2_worker.sh").read_text()
        self.assertIn('tar -xzf source.tar.gz -C source', launcher)
        self.assertIn('source/examples/reconstruct_iq_v32_single.py', launcher)
        self.assertIn('source/campaign/root_v32/stage2_worker.py', launcher)
        self.assertNotIn('--prefix=source/', (Path(__file__).resolve().parent / "build_source_bundle.py").read_text())
        result = subprocess.run(
            ["/usr/bin/python3.9", "-c",
             "import numpy, scipy, uproot, h5py, cramjam, midas"],
            env=os.environ.copy(), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()

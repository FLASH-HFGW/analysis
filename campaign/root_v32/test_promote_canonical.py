"""Filesystem publication tests, optionally run on an approved GPFS scratch directory."""
import multiprocessing
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import promote_canonical as canonical


def writer(directory, source, evidence, start, outcomes):
    start.wait()
    try:
        canonical.promote(directory, source, evidence)
        outcomes.put("committed")
    except ValueError:
        outcomes.put("conflict")


class PromotionTest(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory(dir=os.environ.get("FLASH_V32_PROMOTION_TEST_DIR"))
        self.addCleanup(area.cleanup)
        self.directory = Path(area.name)
        self.product = self.directory / "fixture.root"
        self.product.write_bytes(b"validated ROOT fixture")
        self.root = self.directory / "run05001_iq_v3.2.root"
        self.marker = self.directory / "run05001_iq_v3.2.publication.json"
        self.evidence = dict(run=5001, attempt="first", output=canonical.identity(self.product))

    def test_equal_retry_and_conflicting_policy(self):
        self.assertEqual(canonical.promote(self.directory, self.product, self.evidence), self.marker)
        before = self.marker.read_bytes()
        canonical.promote(self.directory, self.product, self.evidence)
        with self.assertRaises(ValueError):
            canonical.promote(self.directory, self.product, dict(self.evidence, policy="COMPACT"))
        self.assertEqual(self.marker.read_bytes(), before)

    def test_unjournaled_root_is_never_adopted(self):
        self.root.write_bytes(self.product.read_bytes())
        with self.assertRaisesRegex(ValueError, "no matching promotion journal"):
            canonical.promote(self.directory, self.product, self.evidence)
        self.assertFalse(self.marker.exists())

    def test_staged_digest_mismatch_cannot_publish(self):
        self.product.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Staged ROOT differs"):
            canonical.promote(self.directory, self.product, self.evidence)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.marker.exists())

    def test_atomic_install_cannot_overwrite(self):
        self.root.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            canonical.install(self.product, self.root)
        self.assertEqual(self.root.read_bytes(), b"original")

    def test_interruption_after_root_link_resumes_only_matching_attempt(self):
        real_install = canonical.install

        def interrupted(staged, destination):
            real_install(staged, destination)
            if destination == self.root:
                os._exit(78)

        pid = os.fork()
        if pid == 0:
            try:
                with patch.object(canonical, "install", interrupted):
                    canonical.promote(self.directory, self.product, self.evidence)
            finally:
                os._exit(79)
        _, code = os.waitpid(pid, 0)
        self.assertEqual(os.WEXITSTATUS(code), 78)
        self.assertEqual(self.root.read_bytes(), self.product.read_bytes())
        self.assertFalse(self.marker.exists())
        with self.assertRaises(ValueError):
            canonical.promote(self.directory, self.product, dict(self.evidence, attempt="other"))
        canonical.promote(self.directory, self.product, self.evidence)
        self.assertEqual(canonical.read(self.marker)["attempt"], "first")

    def test_concurrent_conflicting_writers_commit_only_one(self):
        second = self.directory / "second.root"
        second.write_bytes(b"other validated ROOT fixture")
        alternate = dict(self.evidence, attempt="second", output=canonical.identity(second))
        context = multiprocessing.get_context("fork")
        start, outcomes = context.Event(), context.Queue()
        children = [context.Process(target=writer, args=(self.directory, path, evidence, start, outcomes))
                    for path, evidence in ((self.product, self.evidence), (second, alternate))]
        try:
            for child in children:
                child.start()
            start.set()
            self.assertCountEqual([outcomes.get(timeout=15), outcomes.get(timeout=15)],
                                  ["committed", "conflict"])
            self.assertEqual(canonical.read(self.marker)["output"], canonical.identity(self.root))
        finally:
            for child in children:
                child.join(3)
                if child.is_alive():
                    child.terminate()
                    child.join()
            outcomes.close()

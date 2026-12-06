"""Exercise the GFAL publication protocol using a local endpoint model."""
import multiprocessing
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import promote_canonical as canonical


class ArchiveFixture:
    def exists(self, url):
        return Path(url).exists()

    def upload(self, path, url, expected):
        shutil.copyfile(path, url)
        if self.identity(url) != expected:
            raise ValueError("GFAL staged readback differs")

    def identity(self, url):
        return canonical.identity(Path(url))

    def json(self, url):
        return canonical.read(Path(url))

    def rename(self, source, target):
        # Model a permissive endpoint. The publisher must prevent overwrites.
        os.replace(source, target)


def writer(directory, state, source, evidence, start, outcomes):
    start.wait()
    try:
        canonical.promote(ArchiveFixture(), directory, state, source, evidence)
        outcomes.put("committed")
    except ValueError:
        outcomes.put("conflict")


class PromotionTest(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.directory = Path(area.name)
        self.state = self.directory / "state"
        self.state.mkdir()
        self.product = self.directory / "fixture.root"
        self.product.write_bytes(b"validated ROOT fixture")
        self.root = self.directory / "run05001_iq_v3.2.root"
        self.marker = self.directory / "run05001_iq_v3.2.publication.json"
        self.evidence = dict(run=5001, attempt="first", output=canonical.identity(self.product))
        self.archive = ArchiveFixture()

    def promote(self, evidence=None):
        return canonical.promote(self.archive, self.directory, self.state, self.product,
                                 evidence or self.evidence)

    def test_equal_retry_and_conflicting_policy(self):
        self.assertEqual(self.promote(), str(self.marker))
        before = self.marker.read_bytes()
        self.promote()
        with self.assertRaises(ValueError):
            self.promote(dict(self.evidence, policy="COMPACT"))
        self.assertEqual(self.marker.read_bytes(), before)

    def test_unjournaled_root_is_never_adopted(self):
        self.root.write_bytes(self.product.read_bytes())
        with self.assertRaisesRegex(ValueError, "no matching promotion journal"):
            self.promote()
        self.assertFalse(self.marker.exists())

    def test_staged_digest_mismatch_cannot_publish(self):
        self.product.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "staged readback differs"):
            self.promote()
        self.assertFalse(self.root.exists())
        self.assertFalse(self.marker.exists())

    def test_install_checks_destination_even_on_overwriting_endpoint(self):
        self.root.write_bytes(b"original")
        with self.assertRaisesRegex(ValueError, "Destination already exists"):
            canonical.install(self.archive, self.directory, self.product, self.root,
                              self.evidence["output"])
        self.assertEqual(self.root.read_bytes(), b"original")

    def test_interruption_after_root_rename_resumes_only_matching_attempt(self):
        original = self.archive.rename

        def interrupted(source, target):
            original(source, target)
            if Path(target) == self.root:
                os._exit(78)

        pid = os.fork()
        if pid == 0:
            try:
                with patch.object(self.archive, "rename", interrupted):
                    self.promote()
            finally:
                os._exit(79)
        _, code = os.waitpid(pid, 0)
        self.assertEqual(os.WEXITSTATUS(code), 78)
        self.assertEqual(self.root.read_bytes(), self.product.read_bytes())
        self.assertFalse(self.marker.exists())
        with self.assertRaises(ValueError):
            self.promote(dict(self.evidence, attempt="other"))
        self.promote()
        self.assertEqual(canonical.read(self.marker)["attempt"], "first")

    def test_concurrent_conflicting_writers_commit_only_one(self):
        second = self.directory / "second.root"
        second.write_bytes(b"other validated ROOT fixture")
        alternate = dict(self.evidence, attempt="second", output=canonical.identity(second))
        context = multiprocessing.get_context("fork")
        start, outcomes = context.Event(), context.Queue()
        children = [context.Process(target=writer, args=(self.directory, self.state, path, evidence, start, outcomes))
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

    def test_probe_classifies_occupied_rename(self):
        original = self.archive.rename

        def reject_occupied(source, target):
            if self.archive.exists(target):
                raise RuntimeError("destination occupied")
            original(source, target)

        for result, rename in (("overwritten", original), ("rejected", reject_occupied)):
            with self.subTest(result=result), patch.object(canonical, "PROBE_ROOT", str(self.directory)), \
                    patch.object(canonical, "gfal", side_effect=lambda *args: Path(args[-1]).mkdir()), \
                    patch.object(self.archive, "rename", rename):
                report = canonical.probe_endpoint(self.archive)
                self.assertTrue(report["vacant_rename_verified"])
                self.assertEqual(report["occupied_rename"], result)

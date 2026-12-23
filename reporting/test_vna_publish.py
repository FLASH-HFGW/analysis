"""Regression tests for the VNA SQLite-to-MariaDB publication contract."""

import configparser
from datetime import datetime
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import vna_publish as publisher

REPORTING = Path(__file__).resolve().parent


def schema_columns():
    ddl = (REPORTING / "mariadb/schema.sql").read_text()
    return {
        name: tuple(line.strip().split()[0] for line in body.splitlines()
                    if line.strip() and line.strip().split()[0] not in ("PRIMARY", "KEY"))
        for name, body in re.findall(
            r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\) ENGINE=InnoDB;",
            ddl, re.S)
    }


class Destination:
    """SQLite model of the destination column contract and transaction."""

    def __init__(self, fail_on=None):
        self.db = sqlite3.connect(":memory:")
        self.fail_on = fail_on
        self.committed = False
        self.rolled_back = False
        for table, columns in schema_columns().items():
            self.db.execute(f"CREATE TABLE {table} ({','.join(columns)})")
            self.db.execute(f"INSERT INTO {table} ({columns[0]}) VALUES ('sentinel')")
        self.db.commit()

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, args=()):
        if sql.startswith("SET SESSION "):
            return
        if sql == "START TRANSACTION":
            sql = "BEGIN"
        return self.db.execute(sql, args)

    def executemany(self, sql, rows):
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("injected insert failure")
        return self.db.executemany(sql.replace("%s", "?"), rows)

    def commit(self):
        self.committed = True
        self.db.commit()

    def rollback(self):
        self.rolled_back = True
        self.db.rollback()

    def close(self):
        # Keep the mock database open for assertions.
        pass


class PublicationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "source.sqlite"
        with sqlite3.connect(self.path) as db:
            db.executescript("""
                CREATE TABLE sessions (
                    session_key, identifier, mode, kind, start_unzoned, end_unzoned,
                    completion_utc, state, error, measurement_time_status,
                    measurement_time_source, quality_flags, fit_status
                );
                CREATE TABLE fits (
                    session_key, completed_utc, f0_hz, loaded_q, q0, beta1, beta2,
                    q22, chi2_ndof, fit_status, quality_flags, result_json
                );
                CREATE TABLE associations (
                    run, mode, session_key, calibration_completion_utc,
                    next_completion_utc, status, evidence_json, updated_utc
                );
                CREATE TABLE pending_measurements (
                    filename, path, mode, port, reason, details_json, first_seen, last_seen
                );
                INSERT INTO sessions VALUES (
                    'key', 'calibration', 'TM010', 'twpa', NULL, NULL,
                    '2026-12-17T10:00:00+01:00', 'completed', NULL, 'inferred',
                    '{}', '[]', 'questionable'
                );
                INSERT INTO fits VALUES (
                    'key', '2026-12-17T09:00:01Z', 8e9, 20000, NULL,
                    1, NULL, 0, 1, 'questionable', '["flag"]',
                    '{\"fit\":{\"selected\":{\"values\":{\"Abs12\":0.125,\"Abs21\":2.5,\"Abs22\":3.75}}}}'
                );
                INSERT INTO associations VALUES (
                    680, 'TM010', 'key', '2026-12-17T09:00:00Z',
                    NULL, 'conditional', '{}', '2026-12-17T10:00:00Z'
                );
                INSERT INTO pending_measurements VALUES (
                    'pending', '/data/pending', 'TM011', 'S21', 'incomplete', '{}',
                    '2026-12-17T10:00:00.123456+01:00', '2026-12-17T09:01:00Z'
                );
            """)
        self.config = configparser.ConfigParser()
        self.config.read_dict({
            "sqlite": {"database": str(self.path)},
            "mariadb": {"host": "127.0.0.1", "port": "13306",
                        "database": "flash_vna", "user": "test"},
        })

    def publish_to(self, destination, products):
        with patch.dict(sys.modules, {"pymysql": types.SimpleNamespace(
                connect=lambda **kwargs: destination)}):
            publisher.publish(self.config, products)

    def test_schema_column_contract_all_tables(self):
        self.assertEqual(publisher.TABLE_COLUMNS, schema_columns())

    def test_pending_timestamps_map_to_destination_in_utc(self):
        products = publisher.snapshot_sqlite(self.path)
        publisher.validate_products(products)
        row = products["pending_measurements"][0]
        self.assertNotIn("first_seen", row)
        self.assertNotIn("last_seen", row)
        self.assertEqual(row["first_seen_utc"], datetime(2026, 12, 17, 9, 0, 0, 123456))
        self.assertEqual(row["last_seen_utc"], datetime(2026, 12, 17, 9, 1))
        self.assertEqual(products["chronological_calibrations"][0]["q0"], None)
        self.assertEqual(products["chronological_calibrations"][0]["abs12"], 0.125)
        self.assertEqual(products["run_calibrations"][0]["abs21"], 2.5)

    def test_full_reload_all_tables_and_preserve_null(self):
        dest = Destination()
        self.addCleanup(dest.db.close)
        self.publish_to(dest, publisher.snapshot_sqlite(self.path))
        self.assertTrue(dest.committed)
        for table, columns in schema_columns().items():
            self.assertEqual(dest.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 1)
            self.assertNotEqual(dest.db.execute(
                f"SELECT {columns[0]} FROM {table}").fetchone()[0], "sentinel")
        self.assertEqual(dest.db.execute(
            "SELECT first_seen_utc, last_seen_utc FROM pending_measurements").fetchone(),
            ("2026-12-17 09:00:00.123456", "2026-12-17 09:01:00"))
        self.assertIsNone(dest.db.execute(
            "SELECT q0 FROM chronological_calibrations").fetchone()[0])

    def test_last_table_failure_rolls_back_all_tables(self):
        dest = Destination(fail_on="pending_measurements")
        self.addCleanup(dest.db.close)
        with self.assertRaisesRegex(RuntimeError, "injected"):
            self.publish_to(dest, publisher.snapshot_sqlite(self.path))
        self.assertTrue(dest.rolled_back)
        self.assertFalse(dest.committed)
        for table, columns in schema_columns().items():
            self.assertEqual(dest.db.execute(
                f"SELECT {columns[0]} FROM {table}").fetchall(), [("sentinel",)])

    def test_missing_column_fails_before_connect(self):
        products = publisher.snapshot_sqlite(self.path)
        del products["pending_measurements"][0]["first_seen_utc"]
        with patch.dict(sys.modules, {"pymysql": types.SimpleNamespace(
                connect=lambda **kwargs: self.fail("unexpected database connection"))}):
            with self.assertRaisesRegex(ValueError, "first_seen_utc"):
                publisher.publish(self.config, products)

    def test_extracts_all_historical_json_envelopes(self):
        self.assertEqual(publisher.extract_amplitudes({
            "parameters": {"Abs12": 1, "Abs21": 2, "Abs22": 3}}),
            {"abs12": 1, "abs21": 2, "abs22": 3})
        self.assertEqual(publisher.extract_amplitudes({
            "selected": {"values": {"Abs12": 4, "Abs21": 5, "Abs22": 6}}}),
            {"abs12": 4, "abs21": 5, "abs22": 6})
        self.assertEqual(publisher.extract_amplitudes({
            "fit": {"selected": {"values": {"Abs12": 7, "Abs21": 8, "Abs22": 9}}}}),
            {"abs12": 7, "abs21": 8, "abs22": 9})

    def test_archived_fit_results_have_amplitudes(self):
        records = __import__("json").loads(
            (REPORTING / "vna_calibration_20261125/source_snapshot.json").read_text())
        def with_parameters(value):
            if isinstance(value, dict):
                if "parameters" in value and isinstance(value["parameters"], dict):
                    yield value["parameters"]
                for child in value.values():
                    yield from with_parameters(child)
            elif isinstance(value, list):
                for child in value:
                    yield from with_parameters(child)
        records = list(with_parameters(records))
        self.assertGreater(len(records), 0)
        extracted = [publisher.extract_amplitudes(record) for record in records]
        self.assertTrue(all(all(value is not None for value in row.values()) for row in extracted))

    def test_dry_run_does_not_connect(self):
        config_path = Path(self.temp.name) / "publisher.ini"
        with config_path.open("w") as stream:
            self.config.write(stream)
        with patch.dict(sys.modules, {"pymysql": types.SimpleNamespace(
                connect=lambda **kwargs: self.fail("unexpected database connection"))}):
            self.assertEqual(publisher.main(["--config", str(config_path), "--dry-run"]), 0)

    def test_sourcing_environment_preserves_shell_options(self):
        cvmfs = Path(self.temp.name) / "cvmfs"
        (cvmfs / "package/python3.9/site-packages").mkdir(parents=True)
        (cvmfs / "package/midas/python").mkdir(parents=True)
        env = dict(os.environ, VNA_PYTHON="/bin/true")
        check = """
            set +e
            set +u
            set +o pipefail
            before=$(set -o)
            source "$1" "$2" || exit 3
            after=$(set -o)
            [[ "$before" == "$after" ]] || exit 4
            false
            echo still-running
        """
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-c", check, "bash",
             str(REPORTING / "vna_environment.sh"), str(cvmfs)],
            env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("still-running", result.stdout)


if __name__ == "__main__":
    unittest.main()

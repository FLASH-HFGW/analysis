#!/usr/bin/env python3
"""Publish a read-only SQLite snapshot of VNA products to MariaDB."""

import argparse
import configparser
from contextlib import closing
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sqlite3
import sys

UTC = timezone.utc
MODES = ("TM010", "TM011", "TM012")
LOG = logging.getLogger("vna_publish")


def extract_amplitudes(result_json):
    """Return fitted amplitude coefficients from known result envelopes."""
    empty = {"abs12": None, "abs21": None, "abs22": None}
    if not result_json:
        return empty
    if isinstance(result_json, str):
        try:
            result_json = json.loads(result_json)
        except json.JSONDecodeError:
            return empty
    if not isinstance(result_json, dict):
        return empty
    envelopes = [
        result_json,
        result_json.get("parameters"),
        result_json.get("selected", {}).get("values"),
        result_json.get("fit", {}).get("selected", {}).get("values"),
        result_json.get("fit", {}).get("parameters"),
    ]
    values = {}
    for name in empty:
        for envelope in envelopes:
            if not isinstance(envelope, dict):
                continue
            for key in (name, name.capitalize(), name.upper()):
                if key in envelope:
                    values[name] = envelope[key]
                    break
            if name in values:
                break
        values.setdefault(name, None)
    return values


def utc_datetime(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).replace(tzinfo=None)


def load_config(path):
    parser = configparser.ConfigParser()
    if not parser.read(path):
        raise ValueError(f"configuration file not found: {path}")
    required = {
        "sqlite": ("database",),
        "mariadb": ("host", "port", "user", "database"),
    }
    for section, keys in required.items():
        if not parser.has_section(section):
            raise ValueError(f"missing [{section}] in {path}")
        for key in keys:
            if not parser.get(section, key, fallback=""):
                raise ValueError(f"missing [{section}] {key} in {path}")
    return parser


def snapshot_sqlite(path):
    """Read all four products under one SQLite read transaction."""
    uri = f"file:{Path(path).expanduser()}?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.execute("BEGIN")
        sessions = {
            row["session_key"]: dict(row)
            for row in con.execute("SELECT * FROM sessions WHERE kind='twpa'")
        }
        fits = {
            row["session_key"]: dict(row)
            for row in con.execute("SELECT * FROM fits")
        }
        chronological = []
        for key, session in sessions.items():
            fit = fits.get(key, {})
            amplitudes = extract_amplitudes(fit.get("result_json"))
            quality = fit.get("quality_flags") or session.get("quality_flags") or "[]"
            chronological.append({
                "session_key": key, "identifier": session["identifier"],
                "mode": session["mode"], "kind": session["kind"],
                "start_unzoned": session["start_unzoned"],
                "end_unzoned": session["end_unzoned"],
                "completion_utc": utc_datetime(session["completion_utc"]),
                "state": session["state"], "error": session["error"],
                "measurement_time_status": session["measurement_time_status"],
                "measurement_time_source": session["measurement_time_source"],
                "fit_execution_utc": utc_datetime(fit.get("completed_utc")),
                "f0_hz": fit.get("f0_hz"), "loaded_q": fit.get("loaded_q"),
                "q0": fit.get("q0"), "beta1": fit.get("beta1"),
                "beta2": fit.get("beta2"), "q22": fit.get("q22"),
                **amplitudes,
                "chi2_ndof": fit.get("chi2_ndof"),
                "fit_status": fit.get("fit_status") or session.get("fit_status"),
                "quality_flags": quality,
            })
        chronological.sort(key=lambda row: (row["completion_utc"] is None,
                                             row["completion_utc"] or datetime.min))
        by_key = {row["session_key"]: row for row in chronological}
        run_calibrations = []
        for row in con.execute("""
            SELECT a.*, s.identifier, s.mode,
                   f.f0_hz, f.loaded_q, f.q0, f.beta1, f.beta2, f.q22,
                   f.chi2_ndof, f.fit_status, f.quality_flags, f.result_json
              FROM associations a
              LEFT JOIN sessions s USING(session_key)
              LEFT JOIN fits f USING(session_key)
             ORDER BY a.run, a.mode
        """):
            item = dict(row)
            item["calibration_completion_utc"] = utc_datetime(
                item["calibration_completion_utc"])
            item["next_completion_utc"] = utc_datetime(item["next_completion_utc"])
            item.update(extract_amplitudes(item.get("result_json")))
            run_calibrations.append(item)
        anomalies = [row for row in chronological if (
            row["state"] == "failed" or row["fit_status"] in ("questionable", "failed")
            or json.loads(row["quality_flags"] or "[]"))]
        pending = [dict(row) for row in con.execute(
            "SELECT filename,path,mode,port,reason,details_json,"
            "first_seen AS first_seen_utc,last_seen AS last_seen_utc "
            "FROM pending_measurements ORDER BY filename")]
        for row in pending:
            for column in ("first_seen_utc", "last_seen_utc"):
                row[column] = utc_datetime(row[column])
                if row[column] is None:
                    raise ValueError(f"missing {column} for {row['filename']}")
        con.commit()
        return {
            "chronological_calibrations": chronological,
            "run_calibrations": run_calibrations,
            "fit_anomalies": anomalies,
            "pending_measurements": pending,
        }
    finally:
        con.close()


TABLE_COLUMNS = {
    "chronological_calibrations": (
        "session_key", "identifier", "mode", "kind", "start_unzoned", "end_unzoned",
        "completion_utc", "state", "error", "measurement_time_status",
        "measurement_time_source", "fit_execution_utc", "f0_hz", "loaded_q", "q0",
        "beta1", "beta2", "q22", "abs12", "abs21", "abs22", "chi2_ndof",
        "fit_status", "quality_flags"),
    "fit_anomalies": (
        "session_key", "identifier", "mode", "kind", "start_unzoned", "end_unzoned",
        "completion_utc", "state", "error", "measurement_time_status",
        "measurement_time_source", "fit_execution_utc", "f0_hz", "loaded_q", "q0",
        "beta1", "beta2", "q22", "abs12", "abs21", "abs22", "chi2_ndof",
        "fit_status", "quality_flags"),
    "run_calibrations": (
        "run", "mode", "session_key", "identifier", "calibration_completion_utc",
        "next_completion_utc", "status", "evidence_json", "f0_hz", "loaded_q", "q0",
        "beta1", "beta2", "q22", "abs12", "abs21", "abs22", "chi2_ndof",
        "fit_status", "quality_flags"),
    "pending_measurements": (
        "filename", "path", "mode", "port", "reason", "details_json",
        "first_seen_utc", "last_seen_utc"),
}


def row_values(table, row):
    return tuple(row[column] for column in TABLE_COLUMNS[table])


def validate_products(products):
    """Validate the destination column contract before any database writes."""
    if set(products) != set(TABLE_COLUMNS):
        raise ValueError("publication products do not match the expected tables")
    for table, rows in products.items():
        for row in rows:
            missing = set(TABLE_COLUMNS[table]) - row.keys()
            if missing:
                raise ValueError(f"{table}: missing columns {sorted(missing)}")


def publish(config, products):
    validate_products(products)
    try:
        import pymysql
    except ImportError as exc:
        raise RuntimeError("PyMySQL is required for publication") from exc
    section = config["mariadb"]
    password = section.get("password", "")
    password_file = section.get("password_file", "")
    if password_file:
        password = Path(password_file).expanduser().read_text().rstrip("\r\n")
    connection = pymysql.connect(
        host=section.get("host"), port=section.getint("port"),
        user=section.get("user"), password=password,
        database=section.get("database"), charset="utf8mb4", autocommit=False,
        connect_timeout=section.getint("connect_timeout", fallback=10),
        read_timeout=section.getint("read_timeout", fallback=30),
        write_timeout=section.getint("write_timeout", fallback=30),
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            cursor.execute("SET SESSION innodb_lock_wait_timeout=%s",
                           (section.getint("lock_wait_timeout", fallback=30),))
            cursor.execute("START TRANSACTION")
            for table, rows in products.items():
                cursor.execute(f"DELETE FROM `{table}`")
                columns = TABLE_COLUMNS[table]
                marks = ",".join(["%s"] * len(columns))
                sql = f"INSERT INTO `{table}` ({','.join('`'+c+'`' for c in columns)}) VALUES ({marks})"
                cursor.executemany(sql, [row_values(table, row) for row in rows])
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path,
                        default=Path("~/.config/flash-vna/publisher.ini").expanduser())
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        config = load_config(args.config.expanduser())
        products = snapshot_sqlite(config["sqlite"].get("database"))
        validate_products(products)
        for table, rows in products.items():
            LOG.info("snapshot %s: %d records", table, len(rows))
        fit_rows = products["chronological_calibrations"]
        complete_rows = [row for row in fit_rows if row["state"] == "completed"]
        with_coefficients = sum(all(row[name] is not None
                                    for name in ("abs12", "abs21", "abs22"))
                                for row in complete_rows)
        LOG.info("amplitude coefficients: %d/%d completed sessions have abs12/abs21/abs22",
                 with_coefficients, len(complete_rows))
        if args.dry_run:
            LOG.info("dry run: MariaDB was not contacted and SQLite was not modified")
            return 0
        publish(config, products)
        LOG.info("published all products in one transaction to %s", config["mariadb"].get("database"))
        return 0
    except Exception as exc:
        LOG.error("publication failed: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())

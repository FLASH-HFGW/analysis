"""Incremental VNA calibration database coordinator."""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
PHASE_C = ROOT / "reporting" / "vna_phase_c"
if str(PHASE_C) not in sys.path:
    sys.path.insert(0, str(PHASE_C))

from fitting import MODES, PORTS, digest
from sessions import NAME, identify
from vna_fit import DEFAULT_REFERENCE, fit_paths

DEFAULT_RAW = Path("/home/mazzitel/flash-data/data/LNF/calib")
DEFAULT_ARCHIVE = Path("/home/mazzitel/HFGW/analysis-work/vna-phase-c-refresh-20261204")
DEFAULT_PHASE_C = Path("/home/mazzitel/HFGW/analysis-work/vna-phase-c-20261202")
DEFAULT_ROOT = Path("/home/mazzitel/HFGW/analysis-work/vna-operational")
ROME = ZoneInfo("Europe/Rome")
UTC = timezone.utc
SCIENTIFIC = ("f0_hz", "loaded_q", "q0", "beta1", "beta2", "q22",
              "chi2_ndof", "fit_status", "quality_flags")


def utc_now():
    return datetime.now(UTC).isoformat()


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def open_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA journal_mode=WAL")
    return con


def create_schema(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS files (
        filename TEXT PRIMARY KEY, path TEXT NOT NULL, port TEXT, mode TEXT,
        filename_time TEXT, mtime_ns INTEGER, size INTEGER, sha256 TEXT NOT NULL,
        grid_sha256 TEXT, state TEXT NOT NULL, first_seen TEXT NOT NULL,
        last_seen TEXT NOT NULL, conflict TEXT
    );
    CREATE TABLE IF NOT EXISTS sessions (
        session_key TEXT PRIMARY KEY, identifier TEXT NOT NULL, mode TEXT NOT NULL,
        kind TEXT NOT NULL, start_unzoned TEXT, end_unzoned TEXT,
        completion_utc TEXT, grouping TEXT, state TEXT NOT NULL,
        files_json TEXT NOT NULL, result_json TEXT, fit_status TEXT,
        quality_flags TEXT NOT NULL, error TEXT, imported INTEGER NOT NULL DEFAULT 0,
        created_utc TEXT NOT NULL, updated_utc TEXT NOT NULL, measurement_time_status TEXT, measurement_time_source TEXT
    );
    CREATE TABLE IF NOT EXISTS fits (
        session_key TEXT PRIMARY KEY REFERENCES sessions(session_key),
        result_json TEXT NOT NULL, f0_hz REAL, loaded_q REAL, q0 REAL,
        beta1 REAL, beta2 REAL, q22 REAL, chi2_ndof REAL,
        fit_status TEXT, quality_flags TEXT NOT NULL,
        formal_errors_json TEXT, provenance_json TEXT NOT NULL,
        completed_utc TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS historical_references (
        identifier TEXT PRIMARY KEY, mode TEXT NOT NULL, source_json TEXT NOT NULL,
        imported_utc TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS historical_associations (
        row_id INTEGER PRIMARY KEY AUTOINCREMENT, identifier TEXT,
        source_json TEXT NOT NULL, imported_utc TEXT NOT NULL,
        UNIQUE(identifier, source_json)
    );
    CREATE TABLE IF NOT EXISTS runs (
        run INTEGER PRIMARY KEY, start_utc TEXT, end_utc TEXT,
        source_json TEXT NOT NULL, updated_utc TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS associations (
        run INTEGER NOT NULL, mode TEXT NOT NULL, session_key TEXT,
        calibration_completion_utc TEXT, next_completion_utc TEXT,
        status TEXT NOT NULL, evidence_json TEXT NOT NULL,
        updated_utc TEXT NOT NULL, PRIMARY KEY (run, mode)
    );
    CREATE TABLE IF NOT EXISTS pending_measurements (
        filename TEXT PRIMARY KEY, path TEXT NOT NULL, mode TEXT, port TEXT,
        reason TEXT NOT NULL, details_json TEXT NOT NULL,
        first_seen TEXT NOT NULL, last_seen TEXT NOT NULL
    );
    """)
    cols={r[1] for r in con.execute('PRAGMA table_info(sessions)')}
    for n in ('measurement_time_status','measurement_time_source'):
        if n not in cols: con.execute(f'ALTER TABLE sessions ADD COLUMN {n} TEXT')
    con.commit()


def set_metadata(con, key, value):
    con.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES (?,?)",
                (key, str(value)))


def parse_filename_time(filename):
    match = NAME.fullmatch(filename)
    if not match:
        return None
    return f"{match[3]}T{match[4].replace('-', ':')}"


def parse_port_mode(filename):
    match = NAME.fullmatch(filename)
    if not match:
        return None, None
    return match[1].upper(), MODES[int(match[2]) - 1]


def recover_measurement_completion(session):
    files=session.get("files",{}); times=[]
    for item in files.values():
        value=item.get("filename_time") or parse_filename_time(item.get("filename",""))
        if value: times.append(datetime.fromisoformat(value))
    meta=datetime.fromisoformat(session["end_unzoned"]) if session.get("end_unzoned") else None
    trace=max(times) if times else None; value=trace or meta
    if value is None: return None,"missing_measurement_timestamp",json_text({"source":"none"})
    status="ambiguous_timezone_inferred_rome" if not (meta and trace and meta != trace) else "ambiguous_metadata_trace_mismatch"
    source={"trace_end_unzoned":trace.isoformat() if trace else None,"metadata_end_unzoned":meta.isoformat() if meta else None,"rome_candidate_utc":value.replace(tzinfo=ROME).astimezone(UTC).isoformat(),"utc_candidate":value.replace(tzinfo=UTC).isoformat()}
    return source["rome_candidate_utc"],status,json_text(source)


def file_record(path, stable_seconds):
    stat = path.stat()
    port, mode = parse_port_mode(path.name)
    if port is None:
        return None
    stable = time.time() - stat.st_mtime >= stable_seconds
    raw = path.read_bytes()
    return dict(filename=path.name, path=str(path), filename_time=parse_filename_time(path.name),
                port=port, mode=mode, mtime_ns=stat.st_mtime_ns, size=stat.st_size,
                sha256=digest(raw), stable=stable)


def result_fields(result):
    reported = result.get("reported", {})
    if reported:
        return {key: reported.get(key) for key in SCIENTIFIC} | {
            "formal_errors": reported.get("formal_parameter_uncertainties", {}),
            "provenance": result.get("provenance", {}),
        }
    parameters = result.get("parameters", {})
    selected = result.get("selected", {})
    if not parameters:
        parameters = selected.get("values", {})
    flags = list(result.get("quality_flags", result.get("fit_quality_flags", [])) or [])
    status = result.get("status") or result.get("fit_status")
    if status is None:
        status = "validated" if result.get("valid") and not flags else (
            "questionable" if result.get("valid") else "failed")
    return {
        "f0_hz": parameters.get("f0_hz", parameters.get("f0")),
        "loaded_q": parameters.get("loaded_q", parameters.get("Q_loaded")),
        "q0": parameters.get("q0", parameters.get("Q0")),
        "beta1": parameters.get("beta1"),
        "beta2": parameters.get("beta2"),
        "q22": parameters.get("q22"),
        "chi2_ndof": parameters.get("chi2_ndof", selected.get("chi2_ndof",
                                                               result.get("chi2_ndof"))),
        "fit_status": status, "quality_flags": flags,
        "formal_errors": result.get("formal_errors", result.get("formal_errors_json", {})),
        "provenance": result.get("provenance", {}),
    }


def session_key(session):
    if session.get("input_key"):
        return session["input_key"]
    files = session["files"]
    hashes = []
    for port in PORTS:
        item = files[port]
        hashes.append(item.get("sha256") or "")
    return digest("".join(hashes).encode())


def insert_file(con, item, state="known", conflict=None):
    now = utc_now()
    con.execute("""
        INSERT INTO files(filename,path,port,mode,filename_time,mtime_ns,size,sha256,
                          grid_sha256,state,first_seen,last_seen,conflict)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(filename) DO UPDATE SET
          path=excluded.path, mtime_ns=excluded.mtime_ns, size=excluded.size,
          last_seen=excluded.last_seen, conflict=excluded.conflict
    """, (item["filename"], str(item["path"]), item.get("port"), item.get("mode"),
          item.get("filename_time"), item.get("mtime_ns"), item.get("bytes", item.get("size")),
          item["sha256"], item.get("grid_sha256"), state, now, now, conflict))


def insert_session(con, session, result=None, kind="twpa", state="completed",
                   imported=False, error=None):
    key = session_key(session)
    files = session["files"]
    for port in PORTS:
        item = dict(files[port])
        if "path" not in item:
            item["path"] = str(DEFAULT_RAW / item["filename"])
        if "filename_time" not in item:
            item["filename_time"] = parse_filename_time(item["filename"])
        item.setdefault("port", port)
        item.setdefault("mode", session["mode"])
        insert_file(con, item, "known")
    fields = result_fields(result) if result else {key: None for key in SCIENTIFIC}
    flags = fields.get("quality_flags") or []
    now = utc_now()
    start = session.get("start_unzoned")
    end = session.get("end_unzoned")
    completion, timestamp_status, timestamp_source = recover_measurement_completion(session)
    con.execute("""
      INSERT OR IGNORE INTO sessions(session_key,identifier,mode,kind,start_unzoned,
        end_unzoned,completion_utc,grouping,state,files_json,result_json,fit_status,
        quality_flags,error,imported,created_utc,updated_utc,measurement_time_status,measurement_time_source)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (key, session.get("id", key[:16]), session["mode"], kind, start, end,
          completion, session.get("grouping"), state, json_text(files),
          json_text(result) if result is not None else None, fields.get("fit_status"),
          json_text(flags), error, int(imported), now, now, timestamp_status, timestamp_source))
    return key


def archive_session(record, archive_sessions):
    session = archive_sessions.get(record["id"])
    if session:
        return session
    files = {}
    for port, filename in record["files"].items():
        filename = filename
        files[port.upper()] = {
            "filename": filename, "path": str(DEFAULT_RAW / filename),
            "sha256": record["sha256"][filename],
            "filename_time": parse_filename_time(filename),
            "port": port.upper(), "mode": record["mode"],
        }
    windows = record.get("sweep_windows_utc", {})
    end = max((value[-1] for value in windows.values()), default=None)
    return dict(id=record["id"], input_key=session_key({"files": files}),
                mode=record["mode"], files=files,
                start_unzoned=record.get("display_time_utc"),
                end_unzoned=record.get("display_time_utc"),
                completion_utc=end, grouping="historical archived session")


def bootstrap(con, cfg):
    archive = cfg.archive
    old_db = cfg.phase_c
    archive_records = json.loads((archive / "archived_twpa_fit_records.json").read_text())
    adaptive_records = json.loads((archive / "adaptive_results.json").read_text())
    sessions_records = json.loads((archive / "measurement_sessions.json").read_text())
    sessions_by_id = {row["id"]: row for row in sessions_records}
    for record in archive_records:
        session = archive_session(record, sessions_by_id)
        insert_session(con, session, record, imported=True)
        con.execute("""
          INSERT OR IGNORE INTO fits(session_key,result_json,f0_hz,loaded_q,q0,beta1,beta2,q22,
            chi2_ndof,fit_status,quality_flags,formal_errors_json,provenance_json,completed_utc)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (session_key(session), json_text(record), result_fields(record)["f0_hz"],
              result_fields(record)["loaded_q"], result_fields(record)["q0"],
              result_fields(record)["beta1"], result_fields(record)["beta2"],
              result_fields(record)["q22"], result_fields(record)["chi2_ndof"],
              result_fields(record)["fit_status"], json_text(result_fields(record)["quality_flags"]),
              json_text(result_fields(record)["formal_errors"]),
              json_text(result_fields(record)["provenance"]),
              record.get("display_time_utc") or utc_now()))
    for result in adaptive_records:
        session = sessions_by_id.get(result["id"])
        if not session:
            continue
        insert_session(con, session, result, imported=True)
        fields = result_fields(result)
        con.execute("""
          INSERT OR IGNORE INTO fits(session_key,result_json,f0_hz,loaded_q,q0,beta1,beta2,q22,
            chi2_ndof,fit_status,quality_flags,formal_errors_json,provenance_json,completed_utc)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (session_key(session), json_text(result), fields["f0_hz"], fields["loaded_q"],
              fields["q0"], fields["beta1"], fields["beta2"], fields["q22"],
              fields["chi2_ndof"], fields["fit_status"], json_text(fields["quality_flags"]),
              json_text(fields["formal_errors"]), json_text(fields["provenance"]),
              session.get("end_unzoned") or utc_now()))
    historical = json.loads(
        (ROOT / "reporting/vna_calibration_20261125/chronological_calibrations.json").read_text())
    for row in historical:
        if row.get("scope", "").lower() == "historical reference":
            con.execute("""INSERT OR IGNORE INTO historical_references
                (identifier,mode,source_json,imported_utc) VALUES(?,?,?,?)""",
                        (row["fit_id"], row["mode"], json_text(row), utc_now()))
    for source_name in ("association_decisions.json",):
        path = archive / source_name
        if path.exists():
            for row in json.loads(path.read_text()):
                con.execute("""INSERT OR IGNORE INTO historical_associations
                    (identifier,source_json,imported_utc) VALUES(?,?,?)""",
                            (row.get("id"), json_text(row), utc_now()))
    set_metadata(con, "schema", "vna-operational-1")
    set_metadata(con, "initialized_from", str(archive))
    set_metadata(con, "phase_c_database", str(old_db))
    set_metadata(con, "last_init_utc", utc_now())
    con.commit()


def existing_hashes(con):
    return {row["sha256"] for row in con.execute("SELECT sha256 FROM files")}


def scan_raw(cfg, con, persist=True):
    now = utc_now()
    records = []
    pending = []
    conflicts = []
    known_by_name = {r["filename"]: r for r in con.execute("SELECT * FROM files")}
    for path in sorted(cfg.raw.glob("*.txt")):
        try:
            item = file_record(path, cfg.stable_seconds)
        except OSError as exc:
            pending.append((path, "unreadable", {"error": str(exc)}))
            continue
        if item is None:
            continue
        old = known_by_name.get(item["filename"])
        if old and old["sha256"] != item["sha256"]:
            conflicts.append(item)
            pending.append((path, "modified-known-input", {"old_sha256": old["sha256"],
                                                           "new_sha256": item["sha256"]}))
            continue
        if not item["stable"]:
            pending.append((path, "file-not-stable", {"mtime_ns": item["mtime_ns"]}))
            continue
        records.append(item)
    archived = existing_hashes(con)
    candidates = [row for row in records if row["sha256"] not in archived]
    sessions, arrays, rejected = identify(candidates, set(), set())
    for row in rejected:
        pending.append((Path(row["files"][0]["path"]), row["reason"], row))
    if persist:
        for path, reason, details in pending:
            item = dict(filename=path.name, path=str(path))
            port, mode = parse_port_mode(path.name)
            item.update(port=port, mode=mode)
            con.execute("""
              INSERT INTO pending_measurements(filename,path,mode,port,reason,details_json,
                                               first_seen,last_seen)
              VALUES(?,?,?,?,?,?,?,?)
              ON CONFLICT(filename) DO UPDATE SET
                path=excluded.path,reason=excluded.reason,details_json=excluded.details_json,
                last_seen=excluded.last_seen
            """, (path.name, str(path), mode, port, reason, json_text(details), now, now))
    return sessions, arrays, pending, conflicts


def process_sessions(cfg, con, sessions, dry_run):
    completed = failed = 0
    for session in sessions:
        if dry_run:
            continue
        key = insert_session(con, session, kind="twpa", state="fitting")
        con.commit()
        paths = {port: Path(session["files"][port]["path"]) for port in PORTS}
        try:
            result, _, _ = fit_paths(session["mode"], paths, cfg.reference)
            fields = result_fields(result)
            now = utc_now()
            con.execute("""
              INSERT INTO fits(session_key,result_json,f0_hz,loaded_q,q0,beta1,beta2,q22,
                chi2_ndof,fit_status,quality_flags,formal_errors_json,provenance_json,completed_utc)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (key, json_text(result), fields["f0_hz"], fields["loaded_q"], fields["q0"],
                  fields["beta1"], fields["beta2"], fields["q22"], fields["chi2_ndof"],
                  fields["fit_status"], json_text(fields["quality_flags"]),
                  json_text(fields["formal_errors"]), json_text(fields["provenance"]), now))
            con.execute("""UPDATE sessions SET state='completed',result_json=?,fit_status=?,
                         quality_flags=?,updated_utc=? WHERE session_key=?""",
                        (json_text(result), fields["fit_status"], json_text(fields["quality_flags"]),
                         now, key))
            con.commit()
            completed += 1
        except Exception as exc:
            con.execute("""UPDATE sessions SET state='failed',fit_status='failed',error=?,
                         updated_utc=? WHERE session_key=?""", (str(exc), utc_now(), key))
            con.commit()
            failed += 1
    return completed, failed


def fetch_logbook_runs():
    sys.path.insert(0, str(ROOT / "autoreco"))
    from googletool import open_google_sheet
    sheet = open_google_sheet()
    headers, *values = sheet.get_all_values()
    rows = []
    for row in values:
        record = dict(zip(headers, row))
        try:
            run = int(str(record.get("run", "")).strip() or
                      Path(str(record.get("filename", ""))).stem.lstrip("run"))
            start = float(record.get("start_epoch", ""))
            end = float(record.get("end_epoch", ""))
        except (ValueError, TypeError):
            continue
        rows.append((run, start, end, record))
    return rows


def update_associations(con, rows):
    now = utc_now()
    con.execute("DELETE FROM runs")
    for run, start, end, source in rows:
        con.execute("INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?)",
                    (run, datetime.fromtimestamp(start, UTC).isoformat(),
                     datetime.fromtimestamp(end, UTC).isoformat(), json_text(source), now))
    calibrations = []
    for row in con.execute("""SELECT s.*, f.f0_hz,f.loaded_q,f.q0,f.beta1,f.beta2,f.q22,
                                    f.chi2_ndof,f.fit_status,f.quality_flags
                               FROM sessions s LEFT JOIN fits f USING(session_key)
                              WHERE s.kind='twpa' AND s.state IN ('completed','failed')"""):
        if row["completion_utc"]:
            calibrations.append(row)
    measurements=calibrations; calibrations=[r for r in measurements if r["state"]=="completed" and r["fit_status"]]; status_counts={}
    for run in con.execute("SELECT * FROM runs"):
        start = datetime.fromisoformat(run["start_utc"])
        end = datetime.fromisoformat(run["end_utc"])
        for mode in MODES:
            prior=[c for c in measurements if c["mode"]==mode and datetime.fromisoformat(c["completion_utc"])<=start]
            latest=prior[-1] if prior else None
            choices = [c for c in calibrations if c["mode"] == mode
                       and datetime.fromisoformat(c["completion_utc"]) <= start]
            chosen = choices[-1] if choices else None
            later = [c for c in calibrations if c["mode"] == mode
                     and datetime.fromisoformat(c["completion_utc"]) > start]
            nxt = later[0] if later else None
            if latest and latest["state"]=="failed":
                status="recent_measurement_failed"; key=chosen["session_key"] if chosen else None
                evidence={"temporal_candidate":chosen is not None,"operational_applicability":"blocked_by_recent_failed_measurement","latest_measurement_session_key":latest["session_key"],"latest_measurement_completion_utc":latest["completion_utc"],"latest_measurement_error":latest["error"]}
            elif chosen is None:
                status, key = "no_prior_calibration", None
                evidence = {"temporal_candidate": False}
            else:
                status = "spanning_calibration_transition" if (
                    nxt and end >= datetime.fromisoformat(nxt["completion_utc"])
                ) else "temporal_candidate"
                key = chosen["session_key"]
                evidence = {
                    "temporal_candidate": True,
                    "operational_applicability": "unverified",
                    "selection_rule": "latest completed calibration before run start",
                    "run_started_utc": run["start_utc"], "run_ended_utc": run["end_utc"],
                    "calibration_completion_utc": chosen["completion_utc"],
                    "next_calibration_completion_utc": nxt["completion_utc"] if nxt else None,
                    "fit_status": chosen["fit_status"],
                    "quality_flags": json.loads(chosen["quality_flags"]),
                    "spans_transition": status == "spanning_calibration_transition",
                }
            status_counts[status]=status_counts.get(status,0)+1
            con.execute("""INSERT OR REPLACE INTO associations
                (run,mode,session_key,calibration_completion_utc,next_completion_utc,
                 status,evidence_json,updated_utc) VALUES(?,?,?,?,?,?,?,?)""",
                        (run["run"], mode, key, chosen["completion_utc"] if chosen else None,
                         nxt["completion_utc"] if nxt else None, status, json_text(evidence), now))
    con.commit()
    return {"distinct_runs":len(rows),"association_rows":len(rows)*len(MODES),"status_counts":status_counts}


def repair_measurement_timestamps(con):
    counts={}
    for row in con.execute("SELECT * FROM sessions"):
        x=dict(row); x["files"]=json.loads(row["files_json"]); c,st,src=recover_measurement_completion(x)
        con.execute("UPDATE sessions SET completion_utc=?,measurement_time_status=?,measurement_time_source=? WHERE session_key=?",(c,st,src,row["session_key"])); counts[st]=counts.get(st,0)+1
    con.commit(); return counts


def backup_database(source_path,backup_path):
    source=sqlite3.connect(source_path); dest=sqlite3.connect(backup_path)
    try: source.backup(dest); dest.commit()
    finally: dest.close(); source.close()


def atomic_csv(path, fieldnames, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False,
                                     newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        temp_name = stream.name
    os.replace(temp_name, path)


def export_tables(con, output):
    output.mkdir(parents=True, exist_ok=True)
    fits = list(con.execute("""SELECT s.identifier,s.mode,s.kind,s.start_unzoned,
          s.end_unzoned,s.completion_utc,s.state,s.error,s.measurement_time_status,s.measurement_time_source,f.* FROM sessions s LEFT JOIN fits f USING(session_key)
          WHERE s.kind='twpa' ORDER BY s.completion_utc"""))
    fields = ["identifier","mode","kind","start_unzoned","end_unzoned","completion_utc","state","error","measurement_time_status","measurement_time_source","fit_execution_utc"] + list(SCIENTIFIC)
    atomic_csv(output/"chronological_calibrations.csv", fields,
               [dict(row, fit_execution_utc=row["completed_utc"]) for row in fits])
    runs = []
    for row in con.execute("""SELECT a.*,s.identifier,s.mode,f.f0_hz,f.loaded_q,f.q0,
          f.beta1,f.beta2,f.q22,f.chi2_ndof,f.fit_status,f.quality_flags
          FROM associations a LEFT JOIN sessions s USING(session_key)
          LEFT JOIN fits f USING(session_key) ORDER BY a.run,a.mode"""):
        item = dict(row)
        item["quality_flags"] = json.loads(item["quality_flags"]) if item.get("quality_flags") else []
        runs.append(item)
    atomic_csv(output/"run_calibrations.csv",
               ["run","mode","session_key","identifier","calibration_completion_utc",
                "next_completion_utc","status"] + list(SCIENTIFIC), runs)
    anomalies = [dict(row) for row in fits
                 if row["state"] == "failed" or row["fit_status"] in ("questionable", "failed")
                 or json.loads(row["quality_flags"] or "[]")]
    atomic_csv(output/"fit_anomalies.csv", fields, [dict(row, fit_execution_utc=row["completed_utc"], fit_status=row["fit_status"] or "failed") for row in anomalies])
    pending = [dict(row) for row in con.execute(
        "SELECT filename,path,mode,port,reason,details_json,first_seen,last_seen "
        "FROM pending_measurements ORDER BY filename")]
    atomic_csv(output/"pending_measurements.csv",
               ["filename","path","mode","port","reason","details_json","first_seen","last_seen"],
               pending)


def configuration(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--phase-c", type=Path, default=DEFAULT_PHASE_C)
    parser.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE)
    parser.add_argument("--stable-seconds", type=float, default=60)
    parser.add_argument("--output", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    update = sub.add_parser("update")
    update.add_argument("--dry-run", action="store_true")
    sub.add_parser("status")
    sub.add_parser("export")
    repair=sub.add_parser("repair"); repair.add_argument("--backup",type=Path,required=True)
    return parser.parse_args(argv)


def main(argv=None):
    cfg = configuration(argv)
    cfg.database = cfg.root / "vna.sqlite3"
    cfg.output = cfg.output or (cfg.root / "exports")
    if cfg.command == "init":
        with open_db(cfg.database) as con:
            create_schema(con)
            bootstrap(con, cfg)
            print("Initialized", cfg.database)
            print("TWPA fits", con.execute("SELECT COUNT(*) FROM fits").fetchone()[0])
            print("Historical FET references",
                  con.execute("SELECT COUNT(*) FROM historical_references").fetchone()[0])
        return 0
    if not cfg.database.exists():
        raise SystemExit(f"Database not initialized: {cfg.database}; run init first")
    with open_db(cfg.database) as con:
        create_schema(con)
        if cfg.command == "status":
            for table in ("sessions", "fits", "historical_references",
                          "historical_associations", "pending_measurements", "associations"):
                print(f"{table}: {con.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]}")
            return 0
        if cfg.command == "export":
            export_tables(con, cfg.output)
            print("Exported", cfg.output)
            return 0
        if cfg.command == "repair":
            backup_database(cfg.database, cfg.backup)
            counts=repair_measurement_timestamps(con)
            rows=[(int(r["run"]),datetime.fromisoformat(r["start_utc"]).timestamp(),datetime.fromisoformat(r["end_utc"]).timestamp(),json.loads(r["source_json"])) for r in con.execute("SELECT * FROM runs ORDER BY run")]
            summary=update_associations(con,rows); export_tables(con,cfg.output)
            print("Database backup:",cfg.backup); print("Measurement timestamp statuses:",counts)
            print("Distinct runs:",summary["distinct_runs"]); print("Association rows:",summary["association_rows"]); print("Association status counts:",summary["status_counts"])
            return 0
        sessions, arrays, pending, conflicts = scan_raw(cfg, con, persist=not cfg.dry_run)
        print("Already processed calibrations:",
              con.execute("SELECT COUNT(*) FROM fits").fetchone()[0])
        print("Already processed files:", len(existing_hashes(con)))
        print("New complete sessions:", len(sessions))
        print("Pending measurements:", len(pending))
        print("Conflicting modified inputs:", len(conflicts))
        if cfg.dry_run:
            return 0
        completed, failed = process_sessions(cfg, con, sessions, False)
        print("New fits completed:", completed, "failed:", failed)
        try:
            rows = fetch_logbook_runs()
        except Exception as exc:
            print("Logbook unavailable; fits preserved:", exc, file=sys.stderr)
        else:
            summary=update_associations(con, rows)
            print("Distinct runs:",summary["distinct_runs"])
            print("Association rows:",summary["association_rows"])
            print("Association status counts:",summary["status_counts"])
        export_tables(con, cfg.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

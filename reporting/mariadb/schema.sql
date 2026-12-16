CREATE DATABASE IF NOT EXISTS flash_vna
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE flash_vna;

CREATE TABLE IF NOT EXISTS chronological_calibrations (
    session_key CHAR(64) NOT NULL,
    identifier VARCHAR(64) NOT NULL,
    mode VARCHAR(16) NOT NULL,
    kind VARCHAR(32) NOT NULL,
    start_unzoned VARCHAR(32) NULL,
    end_unzoned VARCHAR(32) NULL,
    completion_utc DATETIME(6) NULL,
    state VARCHAR(16) NOT NULL,
    error TEXT NULL,
    measurement_time_status VARCHAR(64) NULL,
    measurement_time_source LONGTEXT NULL,
    fit_execution_utc DATETIME(6) NULL,
    f0_hz DOUBLE NULL,
    loaded_q DOUBLE NULL,
    q0 DOUBLE NULL,
    beta1 DOUBLE NULL,
    beta2 DOUBLE NULL,
    q22 DOUBLE NULL,
    chi2_ndof DOUBLE NULL,
    fit_status VARCHAR(16) NULL,
    quality_flags LONGTEXT NULL,
    PRIMARY KEY (session_key),
    KEY idx_cal_completion (completion_utc),
    KEY idx_cal_mode_completion (mode, completion_utc),
    KEY idx_cal_fit_status (fit_status)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS run_calibrations (
    run BIGINT NOT NULL,
    mode VARCHAR(16) NOT NULL,
    session_key CHAR(64) NULL,
    identifier VARCHAR(64) NULL,
    calibration_completion_utc DATETIME(6) NULL,
    next_completion_utc DATETIME(6) NULL,
    status VARCHAR(64) NOT NULL,
    evidence_json LONGTEXT NOT NULL,
    f0_hz DOUBLE NULL,
    loaded_q DOUBLE NULL,
    q0 DOUBLE NULL,
    beta1 DOUBLE NULL,
    beta2 DOUBLE NULL,
    q22 DOUBLE NULL,
    chi2_ndof DOUBLE NULL,
    fit_status VARCHAR(16) NULL,
    quality_flags LONGTEXT NULL,
    PRIMARY KEY (run, mode),
    KEY idx_run_status (status),
    KEY idx_run_calibration_time (calibration_completion_utc),
    KEY idx_run_session (session_key)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS fit_anomalies (
    session_key CHAR(64) NOT NULL,
    identifier VARCHAR(64) NOT NULL,
    mode VARCHAR(16) NOT NULL,
    kind VARCHAR(32) NOT NULL,
    start_unzoned VARCHAR(32) NULL,
    end_unzoned VARCHAR(32) NULL,
    completion_utc DATETIME(6) NULL,
    state VARCHAR(16) NOT NULL,
    error TEXT NULL,
    measurement_time_status VARCHAR(64) NULL,
    measurement_time_source LONGTEXT NULL,
    fit_execution_utc DATETIME(6) NULL,
    f0_hz DOUBLE NULL,
    loaded_q DOUBLE NULL,
    q0 DOUBLE NULL,
    beta1 DOUBLE NULL,
    beta2 DOUBLE NULL,
    q22 DOUBLE NULL,
    chi2_ndof DOUBLE NULL,
    fit_status VARCHAR(16) NULL,
    quality_flags LONGTEXT NULL,
    PRIMARY KEY (session_key),
    KEY idx_anomaly_completion (completion_utc),
    KEY idx_anomaly_status (fit_status)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS pending_measurements (
    filename VARCHAR(255) NOT NULL,
    path TEXT NOT NULL,
    mode VARCHAR(16) NULL,
    port VARCHAR(8) NULL,
    reason VARCHAR(128) NOT NULL,
    details_json LONGTEXT NOT NULL,
    first_seen_utc DATETIME(6) NOT NULL,
    last_seen_utc DATETIME(6) NOT NULL,
    PRIMARY KEY (filename),
    KEY idx_pending_mode_reason (mode, reason),
    KEY idx_pending_last_seen (last_seen_utc)
) ENGINE=InnoDB;

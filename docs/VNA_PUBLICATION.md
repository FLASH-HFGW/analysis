# FLASH VNA publication layer

This separate layer publishes one read-only snapshot of the operational SQLite database to the dedicated MariaDB database flash_vna. It never runs fits, changes SQLite, or changes raw archives.

## Configuration and operation

Copy reporting/vna_publish.ini.example to ~/.config/flash-vna/publisher.ini; keep the password in the referenced file:

    mkdir -p ~/.config/flash-vna
    chmod 700 ~/.config/flash-vna
    chmod 600 ~/.config/flash-vna/publisher.ini ~/.config/flash-vna/mariadb-password

The dedicated key is ~/.ssh/flash_psge. This workflow does not modify keys,
authorized_keys, remote services, or crontab. The local MariaDB host/port must
equal the local SSH forwarding endpoint, default 127.0.0.1:13306.

Apply reporting/mariadb/schema.sql as a database owner. The four InnoDB tables
are chronological_calibrations, run_calibrations, fit_anomalies, and
pending_measurements. Scientific values use DOUBLE, UTC timestamps use
DATETIME(6), unzoned display fields remain strings, and evidence/provenance JSON
remains LONGTEXT.

The publisher reads one repeatable-read SQLite snapshot and deletes/reloads all
four MariaDB tables inside one transaction, handling inserts, updates, removals,
and processed pending files. Failures roll back:

    python3 reporting/vna_publish.py --config ~/.config/flash-vna/publisher.ini --dry-run
    reporting/vna_publish.sh ~/.config/flash-vna/publisher.ini

The launcher sources development CVMFS, writes daily UTC logs and an exclusive
lock below the operational directory, starts an on-demand strict OpenSSH
control-master tunnel, verifies SSH control status and the local endpoint, and
cleans up on exit/signals. It uses no root, Docker, system service, or cron.
The flash01 bastion must be configured separately; this checkpoint makes no SSH
connection.

## Database privileges

Use separate accounts and do not expose MariaDB publicly:

    CREATE USER 'vna_publisher'@'localhost' IDENTIFIED BY 'REDACTED';
    GRANT SELECT, INSERT, UPDATE, DELETE ON flash_vna.* TO 'vna_publisher'@'localhost';
    CREATE USER 'vna_grafana'@'localhost' IDENTIFIED BY 'REDACTED';
    GRANT SELECT ON flash_vna.* TO 'vna_grafana'@'localhost';

## Grafana

Import reporting/grafana/vna_dashboard.json and substitute the configured
MySQL datasource UID variable MYSQL_DATASOURCE_UID. The dashboard uses UTC and
defaults to 30 days. Time series show completed individual measurements with
visible points and fixed colors: TM010 blue, TM011 orange, TM012 green.
Counters and anomaly/pending tables are database-wide; scientific time series
follow the selected time range, mode, and fit classification. Run associations
are temporal evidence, not verified operational applicability. No dashboard or
publication cron has been deployed or activated.

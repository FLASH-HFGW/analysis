# FLASH VNA publication layer

This separate layer publishes one read-only snapshot of the operational SQLite database to the dedicated MariaDB database flash_vna. It never runs fits, changes SQLite, or changes raw archives.

## Configuration and operation

Copy reporting/vna_publish.ini.example to ~/.config/flash-vna/publisher.ini; keep the password in the referenced file:

    mkdir -p ~/.config/flash-vna
    chmod 700 ~/.config/flash-vna
    chmod 600 ~/.config/flash-vna/publisher.ini ~/.config/flash-vna/mariadb-password

The dedicated key is ~/.ssh/flash_psge. Configure the `flash01-vna` SSH alias
for the flash01 forwarding-only account `flash_psge` on port 9022, using the
independently verified bastion host key and strict host-key checking. The
remote forwarding target is `mariadb:3306` on the bastion's Docker network,
not its loopback address. The local MariaDB host/port must equal the local SSH
forwarding endpoint, default 127.0.0.1:13306. The launcher owns the tunnel;
close any manual test tunnel occupying that port before running it.

Apply reporting/mariadb/schema.sql as a database owner. The four InnoDB tables
are chronological_calibrations, run_calibrations, fit_anomalies, and
pending_measurements. Scientific values use DOUBLE, UTC timestamps use
DATETIME(6), unzoned display fields remain strings, and evidence/provenance JSON
remains LONGTEXT. The fit-bearing products also expose the fitted amplitude
coefficients `abs12`, `abs21`, and `abs22`; these are copied directly from the
stored fit JSON and are NULL when a fit did not provide them. No gain quantity is
derived or stored.

For an existing `flash_vna` database, apply the idempotent migration before
publication (using the `vna_publisher` account or a database administrator):

    mariadb --defaults-extra-file=~/.config/flash-vna/mariadb.cnf flash_vna < reporting/mariadb/migrate_abs_coefficients.sql

The schema file includes the same columns for new installations.

The publisher reads one repeatable-read SQLite snapshot and deletes/reloads all
four MariaDB tables inside one transaction, handling inserts, updates, removals,
and processed pending files. Failures roll back:

    (
        source reporting/vna_environment.sh development
        "$VNA_PYTHON" reporting/vna_publish.py --config ~/.config/flash-vna/publisher.ini --dry-run
    )
    reporting/vna_publish.sh ~/.config/flash-vna/publisher.ini

The launcher sources development CVMFS, writes daily UTC logs and an exclusive
lock below the operational directory, starts an on-demand strict OpenSSH
control-master tunnel, verifies SSH control status and the local endpoint, and
cleans up on exit/signals. It uses no root, Docker, system service, or cron.
The flash01 bastion and database accounts are managed separately in
FLASH-HFGW/services. The environment script does not change the invoking
shell's strict-mode options, so a failed interactive publication need not close
the login shell. Pending SQLite timestamps `first_seen` and `last_seen` are
mapped to the MariaDB columns `first_seen_utc` and `last_seen_utc`.

## Database privileges

Use separate accounts and do not expose MariaDB publicly. The following
examples assume the verified flash01 `flash_sql` subnet (172.19.0.0/16); adjust
for other deployments. Run account creation locally as database administrator
with session binary logging disabled, to avoid replicating these accounts.
Never store actual passwords in Git:

    CREATE USER 'vna_publisher'@'172.19.0.0/255.255.0.0' IDENTIFIED BY 'REDACTED';
    GRANT SELECT, INSERT, UPDATE, DELETE ON flash_vna.* TO 'vna_publisher'@'localhost';
    CREATE USER 'vna_grafana'@'172.19.0.0/255.255.0.0' IDENTIFIED BY 'REDACTED';
    GRANT SELECT ON flash_vna.* TO 'vna_grafana'@'localhost';

## Grafana

Import reporting/grafana/vna_dashboard.json and substitute the configured
MySQL datasource UID variable MYSQL_DATASOURCE_UID. The dashboard uses UTC and
defaults to 30 days. Time series show completed individual measurements with
visible points and fixed colors: TM010 blue, TM011 orange, TM012 green.
Counters and anomaly/pending tables are database-wide; scientific time series
follow the selected time range, mode, and fit classification. Run associations
are temporal evidence, not verified operational applicability. The operator confirmed the dashboard was imported and working on 17 December
2026; the deployment-specific import JSON and datasource UID are documented
in FLASH-HFGW/services, docs/PSGE.md. No new publication cron has been activated.

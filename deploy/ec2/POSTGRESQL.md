# PostgreSQL audit database on EC2

The demo uses Ubuntu PostgreSQL 16 on the same EC2 instance. The database is
`gateway_audit`; records are in `gateway_audit.events`. PostgreSQL accepts Unix
socket connections at `/var/run/postgresql` and TCP only on `127.0.0.1`. Do not open port
5432 in the security group. The cluster configuration is
`/etc/postgresql/16/main/conf.d/gateway.conf`.

The Linux service account `healthcare-gateway` authenticates as the identically
named database role using local peer authentication. It has CONNECT, schema USAGE,
table INSERT and identity-sequence USAGE only. It is not the table/database owner
and has no SELECT, UPDATE, DELETE or TRUNCATE privilege. Administration uses
`sudo -u postgres psql`; the application does not use a database password.

## pgAdmin from your computer

A separate `gateway_reader` login has SELECT access only to the audit events table.
Its password is stored locally in Git-ignored `.secrets/pgadmin/credentials.json`.
The role has a three-connection limit and 30-second statement timeout. Read-only
transaction defaults provide an additional guard; table privileges enforce the
write restriction even if the client changes that default. Access to other databases
over TCP is rejected for this role. Existing and future schema/table grants must
be reviewed separately; this role has no automatic grant to future tables.

In desktop pgAdmin, Register Server with:

| Tab | Field | Value |
| --- | --- | --- |
| General | Name | Healthcare Gateway |
| Connection | Host | 127.0.0.1 |
| Connection | Port | 5432 |
| Connection | Maintenance database | gateway_audit |
| Connection | Username | gateway_reader |
| Connection | Password | Value in the private local credentials file |
| SSH Tunnel | Use SSH tunneling | Yes |
| SSH Tunnel | Tunnel host | 34.212.28.90 |
| SSH Tunnel | Tunnel port | 22 |
| SSH Tunnel | Username | ubuntu |
| SSH Tunnel | Authentication | Identity file |
| SSH Tunnel | Identity file | Your healthcare-gateway-oregon.pem file |

The tunnel provides encryption from your PC to EC2. Keep AWS port 5432 closed;
allow SSH only from your administrator IP. No persistent test tunnel was left open.
The EC2 IP can change on stop/start; update the tunnel host when that happens.
Recreate this reader role/password separately when restoring on another server;
database dumps do not include cluster roles.

The root-only service environment contains:

```text
AUDIT_LOGGING_ENABLED=true
DATABASE_URL="dbname=gateway_audit user=healthcare-gateway host=/var/run/postgresql"
```

Both numbered SQL migrations must run with an owner/admin connection before the
updated application writes audits. `python -m app.audit --init-schema` applies
them in order using `DATABASE_URL`; do not run migrations as the restricted app
role. Migration 002 adds nullable `tester_id` for compatibility with older rows.

## Inspect tester activity

After SSH to EC2:

```bash
sudo -u postgres psql -d gateway_audit
```

Inside psql:

```sql
SELECT occurred_at, tester_id, endpoint, event_type, status_code,
       policy_action, duration_ms, request_id
FROM gateway_audit.events
ORDER BY occurred_at DESC
LIMIT 30;

SELECT tester_id, count(*) AS finished_requests,
       round(avg(duration_ms), 1) AS avg_duration_ms
FROM gateway_audit.events
WHERE event_type IN ('completed', 'failed')
GROUP BY tester_id;
```

Use `\q` to exit. Count terminal events rather than all rows: each admitted request
normally writes `started` and then `completed` or `failed`. Tester labels identify
keys, not authenticated human accounts. Policy BLOCK is a completed policy decision.
There is no historical backfill for requests made while auditing was disabled.

No clinical text, prompts, responses, key values, token mappings, or project values
are stored. Entity-type counts and policy decisions are metadata. Requests rejected
by Nginx, authentication, request-size or quota middleware stay in security logs;
they do not create database audit rows. A database write failure returns 503. The
`/health` endpoint reports application liveness and is not a database-readiness check.

## Backups and restoration

`postgres-backup.timer` runs a daily local custom-format dump with up to 15 minutes
of scheduling jitter. It catches up after downtime. Backups are root-only under
`/var/backups/healthcare-gateway-postgres`, with completed dumps older than seven
days removed by the job. Existing audit rows are not automatically deleted.
Check disk space as audit history grows.

```bash
sudo systemctl start postgres-backup.service
sudo systemctl list-timers postgres-backup.timer
sudo ls -lh /var/backups/healthcare-gateway-postgres
```

To test a backup, create a fresh disposable database as postgres and restore the
dump into it with `pg_restore --exit-on-error`; compare records before dropping
only that disposable database. A restore into a separate database was verified
during setup. Dumps do not include cluster roles or PostgreSQL configuration;
recreate the service role and permissions on a replacement server. Existing SQL
migrations plus this connection/privilege description document that setup.

Local backups share the instance's failure domain. Off-instance backups and alerting
are not configured. Choose a private backup destination and test recovery before
relying on the system for anything beyond synthetic demo data.

## Tests and maintenance

The dedicated `gateway_audit_test` database exists for integration tests. Never
point `AUDIT_TEST_DATABASE_URL` at the operational database. From the app directory:

```bash
sudo -u postgres env AUDIT_TEST_DATABASE_URL='dbname=gateway_audit_test user=postgres host=/var/run/postgresql' .venv/bin/python -B -m unittest discover -s tests -q
```

All 76 tests passed against PostgreSQL during setup. Live checks covered each
tester's records, denied runtime reads/edits/deletes, database-outage handling,
recovery, and backup restore. Monitor `postgresql@16-main`, backup timer failures,
free disk space, and PostgreSQL security updates. Future migration to RDS requires
private connectivity, TLS, credential configuration, and explicit data migration;
the local peer connection does not apply to a remote database.

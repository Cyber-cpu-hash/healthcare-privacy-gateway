# EC2 prototype deployment (Ubuntu 24.04 LTS, x86_64)

This setup runs one Uvicorn worker under systemd and accesses it through an SSH
tunnel. It requires no Docker. No AWS resources are created by these files.
Use synthetic or already de-identified notes. A gateway hosted in AWS receives
the original input in AWS before masking; this is different from the original
hospital-local privacy boundary.

For public access with Nginx and a trusted certificate, see [HTTPS setup](HTTPS.md).
For repeatable protection tests and upkeep, see [server maintenance](MAINTENANCE.md).
The current EC2 deployment has local PostgreSQL auditing enabled; follow
[PostgreSQL operations](POSTGRESQL.md) for its configuration and queries. The
optional database-free instructions below remain useful for a fresh prototype.

## 1. Create the instance

In the AWS EC2 console, choose a region, then Launch instance:

- Name: `healthcare-privacy-gateway`.
- AMI: Canonical Ubuntu Server 24.04 LTS, 64-bit x86.
- Instance: start with `t3.medium` (2 vCPU, 4 GiB RAM) for a small demo; measure
  model memory and latency before changing size. This is not a load-tested sizing guarantee.
- Storage: 20 GiB encrypted gp3 as a starting point.
- Key pair: create/download a `.pem` key and keep it on your computer.
- For this SSH-based demo, use a public subnet with an internet gateway route
  and assign a public IPv4 address.
- Security group inbound: TCP 22 from **your current public IP /32 only**.
  Keep 8000, 5432, 80, and 443 closed inbound for this tunnel-only setup.
- Require IMDSv2 in advanced metadata settings.

Review region-specific compute, storage, and public IPv4 charges before launch.
Stopped instances can still incur storage charges. For a shared API later,
configure HTTPS before changing network exposure; clients also need the API key.

Reference: [AWS launch parameters](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-launch-parameters.html).

## 2. Upload this working copy

From PowerShell in the project directory, build an archive with only application
and deployment files (no `.env`, `.git`, local virtual environment, or SSH keys):

```powershell
New-Item -ItemType Directory -Force build | Out-Null
tar --exclude=__pycache__ -czf build/ec2-app.tar.gz app sql deploy requirements.txt
scp -i 'C:/path/to/key.pem' build/ec2-app.tar.gz ubuntu@EC2_PUBLIC_IP:~/ec2-app.tar.gz
ssh -i 'C:/path/to/key.pem' ubuntu@EC2_PUBLIC_IP
```

Replace the key path and host. Restrict the private key's file permissions if your
SSH client requests it. Do not upload the private key to the server.

## 3. Install on the EC2 instance

The remaining shell commands in this section run on Ubuntu, not Windows:

```bash
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip
sudo useradd --system --user-group --home-dir /var/lib/healthcare-gateway --shell /usr/sbin/nologin healthcare-gateway
sudo install -d -m 755 /opt/healthcare-privacy-gateway
sudo tar --no-same-owner -xzf ~/ec2-app.tar.gz -C /opt/healthcare-privacy-gateway
cd /opt/healthcare-privacy-gateway
sudo python3 -m venv .venv
sudo .venv/bin/python -m pip install -r requirements-tools.txt
sudo .venv/bin/python -m pip install -c constraints-ec2.txt -r requirements.txt
sudo .venv/bin/python -m pip install -c constraints-ec2.txt https://github.com/explosion/spacy-models/releases/download/en_core_web_lg-3.8.0/en_core_web_lg-3.8.0-py3-none-any.whl
sudo .venv/bin/python -m pip check
sudo .venv/bin/python -c 'import en_core_web_lg; en_core_web_lg.load(); print("NLP model ready")'
```

The user-creation command is a one-time operation. The language model is installed
before starting the service so startup does not need to install it. Dependencies
are pinned by the tested EC2 constraints. These target Ubuntu/Python 3.12; do not
apply them blindly to a different platform. Scan and retest before refreshing pins.

## 4. Configure the required API key

Create the service environment file without overwriting existing settings:

```bash
sudo touch /etc/healthcare-gateway.env
sudo chmod 600 /etc/healthcare-gateway.env
sudoedit /etc/healthcare-gateway.env
```

Add `GATEWAY_API_KEY=` followed by the key value from your local
`.secrets/gateway-api.env` file. Transfer the value privately, not in chat or a
committed source file. The key must be at least 32 characters. Keep
`AUDIT_LOGGING_ENABLED=false` while PostgreSQL is disabled. The application does
not automatically read `.env` files; systemd reads the file configured above.
Restart the service after changing it.

For separate tester keys, replace the `GATEWAY_API_KEY` line with
`GATEWAY_API_KEYS='{"tester-1":"SECRET_1","tester-2":"SECRET_2","tester-3":"SECRET_3"}'`.
Replace each placeholder with a different random secret of at least 32 characters.
The outer single quotes preserve JSON double quotes in systemd's environment file.
Keep this file root-owned with mode 600. Each tester sends only their own secret
in `X-API-Key`; each gets an independent rate quota. Remove or replace one entry
and restart to revoke that tester's key. The old shared key is no longer accepted.

Default processing limits are 100 KiB per JSON body, 10 requests per minute per
API key, and 2 concurrent requests, shared across both processing endpoints.
Uploads must finish within 15 seconds. Set `MAX_REQUEST_BODY_BYTES`,
`API_RATE_LIMIT_PER_MINUTE`, `MAX_CONCURRENT_REQUESTS`, and
`REQUEST_BODY_TIMEOUT_SECONDS` in the same environment file to override them.
Keep the service at **one worker**: these limits use process-local counters.

## 4a. Optional: enable PostgreSQL audit logging later

PostgreSQL is disabled by default for now. **Skip this section** to deploy without
a database; retain the API-key environment file from step 4. No audit logs are saved.
If an environment file already enables auditing, change
`AUDIT_LOGGING_ENABLED=false` in it and restart the service.

The EC2 host must have a network route to the PostgreSQL host. `localhost` in the
EC2 configuration means EC2 itself, not your PC. If PostgreSQL is on your private
network, arrange private connectivity (for example, a VPN) or later migrate the
audit database to RDS. Do not open PostgreSQL to the entire internet.

On the existing database, initialize `sql/001_audit.sql` with the schema owner
if not already done, and grant the runtime role the permissions in the project's
main README. You can initialize from your existing administration computer;
the server does not need the schema-owner credentials.

Edit the environment file from step 4, preserving the API-key configuration:

```bash
sudoedit /etc/healthcare-gateway.env
```

Add the connection configuration there, replacing all placeholders locally:

```text
AUDIT_LOGGING_ENABLED=true
DATABASE_URL="postgresql://gateway_app:URL_ENCODED_PASSWORD@DB_HOST:5432/DB_NAME?sslmode=verify-full"
PGSSLROOTCERT=/etc/healthcare-gateway/db-ca.pem
```

Install your database server's trusted CA certificate at the specified path and
make the public certificate readable by the service user. The hostname must
match the certificate. For future RDS, use its endpoint and current AWS CA bundle.
Use your database administrator's TLS configuration. Do not disable verification
to work around a hostname or certificate error.

The environment file uses systemd syntax: no `export` or PowerShell `$env:`.
Keep it out of the source archive. On subsequent deployments, edit the existing
file instead of recreating it. Do not print it into terminal logs.

## 5. Start the service

```bash
sudo install -m 644 deploy/ec2/healthcare-gateway.service /etc/systemd/system/healthcare-gateway.service
sudo systemctl daemon-reload
sudo systemctl enable --now healthcare-gateway
sudo systemctl status healthcare-gateway --no-pager
curl --fail http://127.0.0.1:8000/health
```

If startup fails, inspect `sudo journalctl -u healthcare-gateway -n 50 --no-pager`.
The service runs as a dedicated unprivileged user, restarts on failure, and starts
on reboot. Runtime caches have dedicated writable directories. App files are
read-only to the service. The `/` response is liveness only; it does not prove
database access works.

## 6. Test from your PC

Open a separate PowerShell terminal and leave this tunnel running:

```powershell
ssh -i 'C:/path/to/key.pem' -N -L 8000:127.0.0.1:8000 ubuntu@EC2_PUBLIC_IP
```

Open http://127.0.0.1:8000/docs on your PC, click **Authorize**, paste the API-key
value, and submit a synthetic `/simulate`
request. Expect a restored result. With audit logging enabled, also expect two
rows in `gateway_audit.events` with the response's `X-Request-ID`; with it disabled,
no rows are saved. `GET /health` reports application liveness without exposing audit configuration.
Missing or invalid client keys return 401. An unconfigured server key returns
503 with an authentication-configuration message. When audit logging is enabled,
a 503 audit-database message means the audit database connection, driver,
schema, or permissions need attention. The tunnel makes the remote API available
only through your local forwarded port; no public API listener is configured.

## Updates and rollback

Keep the prior source archive before deploying another version. Stop the service,
upload/extract the new archive, reinstall changed dependencies, and start the
service. To roll back, restore the prior source and dependency versions. Review
database migrations separately; do not drop audit tables as part of a rollback.

For production, add a repeatable dependency lock, per-client key management, HTTPS
ingress, readiness checks, monitoring, and a tested database backup/restore plan.

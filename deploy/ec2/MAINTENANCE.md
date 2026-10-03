# Demo protection checks and server maintenance

Use only synthetic data. Run live checks during a quiet maintenance window: they
consume tester quotas, briefly fill both processing slots, and produce expected
security events. This is a bounded functional check, not a penetration test or
load/capacity assessment. Use a trusted server URL because the script sends keys.

## Repeatable protection test

Allow at least 60 seconds without requests from the three tester keys first.
From the project directory on your PC:

```powershell
.venv/Scripts/python.exe deploy/ec2/test_protections.py --base-url https://YOUR_PUBLIC_IP --keys-file .secrets/tester-keys/keys.json
```

The script verifies trusted TLS, health/docs, missing/wrong keys, size limits,
unsupported compression, validation, 10/minute per-key quotas, independent tester
quotas, the two-request capacity limit, upload timeout, recovery, and unreachable
internal ports. It never prints keys or response bodies. Run the local unit suite
after code changes too: `python -m unittest discover -s tests -q`.

## Before public testing and after updates

On EC2:

```bash
sudo nginx -t
sudo systemctl is-active nginx healthcare-gateway security-logrotate.timer snap.certbot.renew.timer
sudo systemctl --failed
df -h /
free -h
sudo ss -ltnp
/opt/healthcare-privacy-gateway/.venv/bin/python -m pip check
sudo /snap/bin/certbot renew --dry-run --run-deploy-hooks --no-random-sleep-on-renew
```

Check `/health` over HTTPS after startup; systemd's `active` alone does not mean the
application has finished starting. Review [security logs](SECURITY-LOGGING.md),
especially repeated auth failures, 429/503 responses, and processing failures.
Keep ports 8000, 8080 and 5432 closed in every attached EC2 security group; limit
SSH to your administrator IP. A connection test from one PC does not audit every
AWS security-group rule or network path.

## Updates and reboots

Ubuntu's daily unattended security updates are already enabled. Verify with:

```bash
sudo apt-get update
sudo unattended-upgrade --dry-run --verbose
test ! -f /var/run/reboot-required || cat /var/run/reboot-required
```

Review pending changes before applying updates. If a reboot is required, schedule
a quiet window, run `sudo systemctl reboot`, reconnect, then check health and the
protections. A reboot differs from EC2 stop/start; stop/start may change the public
IP and require reissuing the IP certificate. Automatic reboots are not enabled by
this project. Python virtualenv packages are not updated by Ubuntu unattended
upgrades: review their security advisories and test dependency updates separately.

## Ongoing checks

- Before each demo: HTTPS health, valid certificate, tester access, disk space.
- Weekly while in use: security logs, failed services, pending updates/reboot,
  renewal and rotation timer status, AWS security-group rules, unused tester keys.
- After deployment: run tests and retain a recoverable previous release.
- Back up configuration, keys, and the audit database to an access-controlled
  location separate from this instance. Existing local rollback archives do not
  protect against instance or disk loss; test restoration before relying on backups.

IP certificates last six days. Keep EC2 reachable on port 80 for automatic renewal.
After a long shutdown, check expiry and renew before testing. Consider a stable
address to avoid repeating the IP certificate migration. No external uptime,
disk-space alerts, off-instance backup, or managed dependency scanner is configured
by these checks; timers now cover updates, certificates, log rotation, and daily
local PostgreSQL backups. See [database operations](POSTGRESQL.md) for restore details.

Reference: [Ubuntu automatic security updates](https://ubuntu.com/server/docs/how-to/software/automatic-updates/).

## Dependency and HSTS baseline

The application uses its own masking/restoration code; `presidio-anonymizer` and
its unused `cryptography` dependency were removed. Existing environments must
uninstall those two packages explicitly; installing requirements alone does not
remove packages. Keep `presidio-analyzer`, which performs PHI detection.

Use `requirements-tools.txt` for the tested pip installer and
`constraints-ec2.txt` with `requirements.txt` for Ubuntu 24.04/Python 3.12
deployments. The constraints capture all installed versions, including test and
model packages, but do not install them unless requested. They are version pins,
not artifact hashes. Recheck the resolved environment with `pip check`, a
vulnerability scan, and the application tests whenever updating them.

Domain HTTPS sends `Strict-Transport-Security: max-age=86400` on success and
error responses. This initial one-day policy excludes subdomains and preload.
Keep certificate renewal working; browsers that have learned HSTS refuse plain
HTTP and invalid certificates during that period. Consider a longer lifetime
after the domain and certificate renewal have operated reliably.

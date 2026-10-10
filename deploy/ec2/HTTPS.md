# Nginx HTTPS deployment

FastAPI stays on `127.0.0.1:8000`. Nginx terminates TLS and forwards requests,
including `X-API-Key`, to FastAPI. Each tester still uses their own key.

## Current demo deployment

- Landing page: https://clinical-privacy-gateway.com/
- Workspace: https://clinical-privacy-gateway.com/app/
- Public Swagger UI: https://clinical-privacy-gateway.com/docs
- API base URL: https://clinical-privacy-gateway.com
- Health: https://clinical-privacy-gateway.com/health
- Domain HTTPS sends HSTS `max-age=86400` (one day), including error responses.
  No `includeSubDomains` or preload directive; the IP fallback does not send HSTS.
- Current EC2 public IP: `32.189.183.129` (verified October 7, 2026).
- The legacy IP certificate was issued for `34.212.28.90`; use the domain for HTTPS.
- HTTP redirects to HTTPS except for the certificate validation path.
- Nginx listens on 80/443; FastAPI remains on loopback port 8000.
- Certbot snap manages the six-day IP certificate. The deployment hook reloads
  Nginx after renewal. Keep port 80 reachable for certificate validation.
- All three existing tester keys work with `X-API-Key`; PostgreSQL auditing is enabled.

As checked October 7, 2026, public DNS still returns `34.212.28.90` (TTL 300).
Update the Route 53 apex A record to `32.189.183.129`. Domain HTTPS and the app
were verified directly against the new IP. Consider an Elastic IP for a stable target.
The domain certificate is managed by the existing Certbot snap renewal timer.
`nginx-gateway-domain.conf` is installed as `sites-available/healthcare-gateway-domain`
and enabled alongside the IP fallback site. The `www` hostname is not configured.
Always send API keys directly
to the HTTPS URL, not the HTTP redirect URL.

## Without a domain: public IP certificates

Let's Encrypt supports IP certificates using Certbot 5.4+ in webroot mode.
Ubuntu 24.04's older Certbot package does not support this flow; install the current
Certbot snap and invoke `/snap/bin/certbot` explicitly. Disable the old package's
`certbot.timer` so that only the snap renewal scheduler manages these certificates.

Use `nginx-gateway-ip-bootstrap.conf` for the initial port-80 challenge server.
After validating external access to its challenge directory, obtain a certificate:

```bash
sudo /snap/bin/certbot certonly --webroot --webroot-path /var/www/letsencrypt \
  --preferred-profile shortlived --ip-address YOUR_PUBLIC_IP
```

Replace `PUBLIC_IP` in `nginx-gateway-ip-https.conf.template` and enable that site
after issuance, replacing the bootstrap site. Install `renew-nginx.sh` as a
root-owned executable under `/etc/letsencrypt/renewal-hooks/deploy/`. Verify the
snap renewal timer is enabled, run `/snap/bin/certbot renew --dry-run`, and test
the deployment hook. IP certificates last only six days: the server must be
running and reachable for renewal. After an extended shutdown, renew before
resuming use. If the public IP changes, obtain a certificate for the new IP and
update Nginx; an Elastic IP avoids that address change.

Reference: [Let's Encrypt IP certificates in Certbot](https://letsencrypt.org/2026/03/11/shorter-certs-certbot).

## Prerequisites

- For domain certificates, a DNS hostname with an A record pointing at the instance's public IPv4 address.
  Keep that address stable (for example, with an Elastic IP) or update DNS after
  the instance's public IP changes. Only add AAAA if IPv6 is configured end to end.
- EC2 security group inbound TCP 80 and 443 for internet clients; SSH remains
  restricted to your IP. Keep ports 8000, 8080, and 5432 closed publicly.
- Nginx and Certbot installed, with the proxy snippet placed in
  `/etc/nginx/snippets/healthcare-gateway-proxy.conf`.

## Certificate and activation

1. Back up `/etc/nginx` before replacing existing configuration.
2. Until DNS is ready, enable only `nginx-gateway-local.conf`. This listens on
   loopback port 8080 for proxy verification; it does not provide public HTTPS.
3. Once DNS points to the instance, create a port-80 bootstrap server for that
   exact hostname. Serve only `/.well-known/acme-challenge/` from
   `/var/www/letsencrypt`; return 404 for all other paths. Do not proxy API calls
   over public HTTP during certificate setup.
4. Run `sudo nginx -t` before starting/reloading. Check the challenge path from
   outside EC2. Request the certificate using Certbot's webroot mode:

   ```bash
   sudo certbot certonly --webroot -w /var/www/letsencrypt -d YOUR_DOMAIN
   ```

   Supply certificate contact details and review the CA terms when prompted.
5. Replace `DOMAIN` in `nginx-gateway-https.conf.template` with the actual hostname
   and install it as the enabled site. Remove the bootstrap and loopback site
   symlinks; retain copies outside `sites-enabled`. Run `sudo nginx -t`, then
   reload Nginx. Do not enable this template before the certificate files exist.
6. Ensure `certbot.timer` is enabled. Install a root-owned executable deployment
   hook in `/etc/letsencrypt/renewal-hooks/deploy/` that runs
   `/usr/sbin/nginx -t && /usr/bin/systemctl reload nginx`. Run
   `sudo certbot renew --dry-run` to check renewal.

## Verification

- Check `https://YOUR_DOMAIN/` and `/docs` with normal certificate verification.
- Confirm HTTP redirects to HTTPS; clients must send keys and clinical requests
  directly to HTTPS because a redirect cannot protect data already sent over HTTP.
- Verify each key can process synthetic input, missing keys return 401,
  oversized bodies return 413, and per-key rate limits return 429.
- Confirm FastAPI still listens only on loopback; verify auto-start and renewal.

The proxy streams request bodies to preserve FastAPI's total upload deadline and
disables response buffering/cache. Nginx's timeouts do not cancel Python analysis
already in progress. General access logs are disabled; sanitized 4xx/5xx events
use `nginx-security-events.conf` (install in `/etc/nginx/conf.d/` before the proxy
snippet). See [security logging](SECURITY-LOGGING.md) for log directory setup and
rotation. Error logs are restricted to critical
events to reduce sensitive request metadata in logs. This is not application audit
logging; PostgreSQL auditing remains controlled by its existing setting.

References: [Ubuntu TLS setup](https://ubuntu.com/server/docs/how-to/security/obtain-tls-certificates/),
[Nginx proxy directives](https://nginx.org/en/docs/http/ngx_http_proxy_module.html).

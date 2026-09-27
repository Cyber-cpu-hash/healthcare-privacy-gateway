#!/bin/bash
set -euo pipefail
umask 077
directory=/var/backups/healthcare-gateway-postgres
install -d -m 700 "$directory"
backup="$directory/audit-$(date -u +%Y%m%dT%H%M%SZ).dump"
runuser -u postgres -- pg_dump -Fc gateway_audit > "$backup.partial"
pg_restore --list "$backup.partial" >/dev/null
mv "$backup.partial" "$backup"
# Remove only this job's completed dumps older than seven days.
find "$directory" -maxdepth 1 -type f -name 'audit-*.dump' -mtime +7 -delete

"""Rolling contact quotas shared across gateway processes and restarts."""
from contextlib import closing
import hmac
from ipaddress import ip_address, ip_network
import os
import sqlite3
import time

from fastapi import HTTPException


PER_EMAIL_DAY = 10
PER_SOURCE_HOUR = 10
SITE_DAY = 100


def quota_db():
    return os.getenv("CONTACT_QUOTA_DB", "/var/lib/healthcare-gateway/contact-limits.sqlite3")


def reserve(email, peer):
    try:
        address = ip_address(peer)
        source = str(ip_network((address, 64), strict=False)) if address.version == 6 else str(address)
    except ValueError:
        source = "unknown"
    try:
        with closing(sqlite3.connect(quota_db(), timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS secret (id INTEGER PRIMARY KEY, value BLOB NOT NULL)")
            db.execute("INSERT OR IGNORE INTO secret VALUES (1, randomblob(32))")
            key = db.execute("SELECT value FROM secret WHERE id = 1").fetchone()[0]
            source_id = hmac.digest(key, ("source:" + source).encode(), "sha256")
            email_id = hmac.digest(key, ("email:" + email.lower()).encode(), "sha256")
            db.execute("CREATE TABLE IF NOT EXISTS attempts (created INTEGER, source BLOB, email BLOB)")
            now = int(time.time())
            db.execute("DELETE FROM attempts WHERE created <= ?", (now - 86400,))
            total, by_source, by_email = db.execute(
                "SELECT count(*), count(CASE WHEN source=? AND created>? THEN 1 END), "
                "count(CASE WHEN email=? THEN 1 END) FROM attempts", (source_id, now - 3600, email_id)
            ).fetchone()
            if total >= SITE_DAY or by_source >= PER_SOURCE_HOUR or by_email >= PER_EMAIL_DAY:
                raise HTTPException(429, "Contact limit reached. Please try again later.")
            db.execute("INSERT INTO attempts VALUES (?, ?, ?)", (now, source_id, email_id))
        return email_id, source_id
    except sqlite3.Error:
        raise HTTPException(503, "The contact form is temporarily unavailable.") from None


def reserve_receipt(email_id, source_id):
    with closing(sqlite3.connect(quota_db(), timeout=2)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS receipts (email BLOB PRIMARY KEY, created INTEGER)")
        db.execute("CREATE TABLE IF NOT EXISTS receipt_sources (source BLOB PRIMARY KEY, created INTEGER)")
        now = int(time.time())
        db.execute("DELETE FROM receipts WHERE created <= ?", (now - 86400,))
        db.execute("DELETE FROM receipt_sources WHERE created <= ?", (now - 3600,))
        # Legacy tables have unique keys. Count unexpired reservations there
        # until they age out; new reservations can repeat an email or source.
        db.execute("CREATE TABLE IF NOT EXISTS receipt_events (email BLOB, source BLOB, created INTEGER)")
        db.execute("DELETE FROM receipt_events WHERE created <= ?", (now - 86400,))
        total, by_email, by_source = db.execute(
            "SELECT count(*), count(CASE WHEN email=? THEN 1 END), "
            "count(CASE WHEN source=? AND created>? THEN 1 END) FROM receipt_events",
            (email_id, source_id, now - 3600)
        ).fetchone()
        old_total, old_email = db.execute(
            "SELECT count(*), count(CASE WHEN email=? THEN 1 END) FROM receipts", (email_id,)
        ).fetchone()
        old_source = db.execute("SELECT count(*) FROM receipt_sources WHERE source=?", (source_id,)).fetchone()[0]
        if total + old_total >= SITE_DAY or by_email + old_email >= PER_EMAIL_DAY or by_source + old_source >= PER_SOURCE_HOUR:
            return False
        db.execute("INSERT INTO receipt_events VALUES (?, ?, ?)", (email_id, source_id, now))
        return True

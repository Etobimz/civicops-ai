"""Operator-run HTTP checks for a trusted CivicOps origin; no visitor-supplied URLs."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import time
from urllib.parse import urlsplit

import httpx

# Fixed public entry points and assets only. Never fetch request tracking paths.
TARGETS = {
    "/": "text/html",
    "/static/style.css": "text/css",
    "/static/app.js": "javascript",
    "/api/health": "application/json",
    "/api/services": "application/json",
    "/api/notice": "application/json",
}
MAX_BODY = 512 * 1024


def validate_origin(value):
    parts = urlsplit(value)
    if (parts.scheme not in ("http", "https") or not parts.hostname
            or parts.username or parts.password or parts.path not in ("", "/")
            or parts.query or parts.fragment):
        raise ValueError("Use a trusted HTTP(S) origin without a path, query or credentials.")
    return value.rstrip("/")


def ensure_schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS site_probe_runs (
        id INTEGER PRIMARY KEY, origin TEXT NOT NULL, checked_at TEXT NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS site_probe_results (
        run_id INTEGER NOT NULL REFERENCES site_probe_runs(id) ON DELETE CASCADE,
        path TEXT NOT NULL, status INTEGER, elapsed_ms REAL NOT NULL,
        outcome TEXT NOT NULL, PRIMARY KEY(run_id, path))""")


def check(client, origin, path, media):
    started = time.monotonic()
    status = None
    outcome = "unreachable"
    try:
        with client.stream("GET", origin + path) as response:
            status = response.status_code
            if status != 200:
                outcome = "http_error"
            elif media not in response.headers.get("content-type", "").lower():
                outcome = "unexpected_content"
            else:
                chunks = bytearray()
                for chunk in response.iter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > MAX_BODY:
                        break
                if len(chunks) > MAX_BODY:
                    outcome = "oversized"
                elif not chunks:
                    outcome = "unexpected_content"
                elif path == "/api/health":
                    import json
                    try:
                        data = json.loads(chunks)
                        outcome = ("ok" if isinstance(data, dict) and
                                   data.get("status") == "ok" and data.get("database") == "ok"
                                   else "unexpected_content")
                    except (ValueError, UnicodeError):
                        outcome = "unexpected_content"
                elif path == "/" and b"CivicOps AI" not in chunks:
                    outcome = "unexpected_content"
                else:
                    outcome = "ok"
    except httpx.HTTPError:
        outcome = "unreachable"
    return (path, status, round((time.monotonic() - started)*1000, 1), outcome)


def scan(origin, database):
    origin = validate_origin(origin)
    # Operator chooses the destination; fail if the existing database is absent.
    uri = Path(database).resolve().as_uri() + "?mode=rw"
    with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
        results = [check(client, origin, path, media) for path, media in TARGETS.items()]
    con = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        with con:
            ensure_schema(con)
            run = con.execute("INSERT INTO site_probe_runs(origin,checked_at) VALUES (?,?)",
                (origin, datetime.now(timezone.utc).isoformat())).lastrowid
            con.executemany("INSERT INTO site_probe_results VALUES (?,?,?,?,?)",
                [(run, *row) for row in results])
            con.execute("DELETE FROM site_probe_runs WHERE id NOT IN "
                        "(SELECT id FROM site_probe_runs ORDER BY id DESC LIMIT 50)")
    finally:
        con.close()
    return results


def recent_checks(con):
    ensure_schema(con)
    run = con.execute("SELECT * FROM site_probe_runs ORDER BY id DESC LIMIT 1").fetchone()
    if not run:
        return None
    previous = con.execute("SELECT id FROM site_probe_runs WHERE origin=? AND id<? "
                           "ORDER BY id DESC LIMIT 1", (run["origin"], run["id"])).fetchone()
    prior = {} if not previous else {row["path"]: row["outcome"] for row in con.execute(
        "SELECT path,outcome FROM site_probe_results WHERE run_id=?", (previous["id"],))}
    results = []
    for row in con.execute("SELECT path,status,elapsed_ms,outcome FROM site_probe_results "
                           "WHERE run_id=? ORDER BY path", (run["id"],)):
        result = dict(row)
        result["repaired"] = result["outcome"] == "ok" and prior.get(row["path"], "ok") != "ok"
        results.append(result)
    return {"origin": run["origin"], "checked_at": run["checked_at"], "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--db", required=True)
    args = parser.parse_args()
    rows = scan(args.origin, args.db)
    for path, status, elapsed, outcome in rows:
        print(f"{path}: {outcome} ({status if status is not None else '-'}, {elapsed} ms)")
    return int(any(row[3] != "ok" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())

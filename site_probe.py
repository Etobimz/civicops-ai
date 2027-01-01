"""Operator-run HTTP checks for a trusted CivicOps origin; no visitor-supplied URLs."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import time
import re
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

import httpx

# Fixed public entry points and assets only. Never fetch request tracking paths.
TARGETS = {
    "/": "text/html",
    "/guide": "text/html",
    "/static/style.css": "text/css",
    "/static/app.js": "javascript",
    "/api/health": "application/json",
    "/api/services": "application/json",
    "/api/notice": "application/json",
}
MAX_BODY = 512 * 1024
MAX_DISCOVERED = 24
PUBLIC_ASSET = re.compile(r"/static/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.(?:css|js|png|jpg|jpeg|webp|svg|ico|woff2)")
MEDIA_BY_EXTENSION = {
    "css": "text/css", "js": "javascript", "png": "image/", "jpg": "image/",
    "jpeg": "image/", "webp": "image/", "svg": "image/", "ico": "image/",
    "woff2": "font/",
}


class PublicLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.links = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.ids.add(values["id"])
        attr = "href" if tag in ("a", "link") else "src" if tag in ("script", "img") else None
        if attr and values.get(attr):
            self.links.append(values[attr])


def inspect_links(body, origin, page, discovered, page_ids=None, cross_links=None):
    """Inspect shipped HTML only. Never follow external, query or private URLs."""
    parser = PublicLinks()
    try:
        parser.feed(body.decode("utf-8"))
        parser.close()
    except (UnicodeError, ValueError):
        return "unexpected_content"
    if page_ids is not None:
        page_ids[page] = parser.ids
    issue = None
    for href in parser.links:
        try:
            absolute = urlsplit(urljoin(origin + page, href))
            trusted = urlsplit(origin)
        except ValueError:
            issue = issue or "unexpected_link"
            continue
        if (absolute.scheme, absolute.netloc) != (trusted.scheme, trusted.netloc):
            continue  # External links are deliberately outside this scanner's scope.
        if absolute.query:
            issue = issue or "unexpected_link"
            continue
        path = absolute.path or "/"
        fragment = unquote(absolute.fragment)
        if path == page and fragment and fragment not in parser.ids:
            issue = issue or "broken_anchor"
        elif path != page and fragment and path in ("/", "/guide") and cross_links is not None:
            # Keep fragment names in memory only, and never fetch arbitrary paths.
            cross_links.append((page, path, fragment))
        if path in TARGETS:
            continue
        if not PUBLIC_ASSET.fullmatch(path):
            issue = issue or "unexpected_link"
            continue
        if path not in discovered:
            if len(discovered) >= MAX_DISCOVERED:
                issue = issue or "link_limit"
                continue
            discovered[path] = MEDIA_BY_EXTENSION[path.rsplit(".", 1)[1]]
    return issue or "ok"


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
    con.execute("""CREATE TABLE IF NOT EXISTS site_incidents (
        id INTEGER PRIMARY KEY, origin TEXT NOT NULL, path TEXT NOT NULL,
        opened_at TEXT NOT NULL, last_checked_at TEXT NOT NULL,
        resolved_at TEXT, first_outcome TEXT NOT NULL, failure_count INTEGER NOT NULL)""")
    con.execute("""CREATE UNIQUE INDEX IF NOT EXISTS site_incidents_one_open
        ON site_incidents(origin,path) WHERE resolved_at IS NULL""")
    con.execute("""CREATE TABLE IF NOT EXISTS site_incident_alerts (
        incident_id INTEGER NOT NULL REFERENCES site_incidents(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK(kind IN ('failure','recovery')),
        recipient TEXT NOT NULL, captured_at TEXT NOT NULL,
        PRIMARY KEY(incident_id,kind))""")


def record_incidents(con, origin, checked_at, results):
    """Capture transitions atomically with the scan; no external delivery."""
    for path, _, _, outcome in results:
        active = con.execute(
            "SELECT id FROM site_incidents WHERE origin=? AND path=? AND resolved_at IS NULL",
            (origin, path)).fetchone()
        if outcome != "ok":
            if active:
                con.execute("""UPDATE site_incidents SET last_checked_at=?,
                    failure_count=failure_count+1 WHERE id=?""", (checked_at, active[0]))
            else:
                incident = con.execute("""INSERT INTO site_incidents
                    (origin,path,opened_at,last_checked_at,first_outcome,failure_count)
                    VALUES (?,?,?,?,?,1)""", (origin,path,checked_at,checked_at,outcome)).lastrowid
                con.execute("INSERT INTO site_incident_alerts VALUES (?,'failure','admin',?)",
                            (incident,checked_at))
        elif active:
            con.execute("""UPDATE site_incidents SET resolved_at=?,last_checked_at=?
                WHERE id=?""", (checked_at,checked_at,active[0]))
            con.execute("INSERT INTO site_incident_alerts VALUES (?,'recovery','admin',?)",
                        (active[0],checked_at))
    # Keep unresolved incidents; retain the latest 100 resolved ones.
    con.execute("""DELETE FROM site_incidents WHERE resolved_at IS NOT NULL AND id NOT IN
        (SELECT id FROM site_incidents WHERE resolved_at IS NOT NULL ORDER BY resolved_at DESC,id DESC LIMIT 100)""")


def recent_incidents(con):
    ensure_schema(con)
    origin = con.execute("SELECT origin FROM site_probe_runs ORDER BY id DESC LIMIT 1").fetchone()
    if not origin:
        return {"open": [], "resolved": []}
    rows = con.execute("""SELECT i.*, f.recipient,
        f.captured_at AS failure_alert_at, r.captured_at AS recovery_alert_at
        FROM site_incidents i
        JOIN site_incident_alerts f ON f.incident_id=i.id AND f.kind='failure'
        LEFT JOIN site_incident_alerts r ON r.incident_id=i.id AND r.kind='recovery'
        WHERE i.origin=? ORDER BY i.id DESC""", (origin[0],))
    result = {"open": [], "resolved": []}
    for row in rows:
        item = dict(row)
        result["resolved" if item["resolved_at"] else "open"].append(item)
    return result



def check(client, origin, path, media, discovered=None, page_ids=None, cross_links=None):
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
                elif path in ("/", "/guide") and b"CivicOps AI" not in chunks:
                    outcome = "unexpected_content"
                elif path in ("/", "/guide") and discovered is not None:
                    outcome = inspect_links(chunks, origin, path, discovered, page_ids, cross_links)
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
        discovered = {}
        page_ids, cross_links = {}, []
        results = [check(client, origin, path, media, discovered, page_ids, cross_links)
                   for path, media in TARGETS.items()]
        # Both fixed public pages were fetched once. Validate their cross-page
        # fragments without following links or storing raw fragment text.
        issues = {}
        for source, target, fragment in cross_links:
            if target not in page_ids:
                issues.setdefault(source, "anchor_unverified")
            elif fragment not in page_ids[target]:
                issues[source] = "broken_anchor"
        results = [(path, status, elapsed, issues.get(path, outcome) if outcome == "ok" else outcome)
                   for path, status, elapsed, outcome in results]
        results.extend(check(client, origin, path, media) for path, media in discovered.items())
    con = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        with con:
            ensure_schema(con)
            checked_at = datetime.now(timezone.utc).isoformat()
            run = con.execute("INSERT INTO site_probe_runs(origin,checked_at) VALUES (?,?)",
                (origin, checked_at)).lastrowid
            con.executemany("INSERT INTO site_probe_results VALUES (?,?,?,?,?)",
                [(run, *row) for row in results])
            record_incidents(con, origin, checked_at, results)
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

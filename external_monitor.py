"""Independent public-only monitor. No app database, credentials or external alerts."""
import argparse
import os
from pathlib import Path
import sqlite3
import time
from urllib.parse import urlsplit

import httpx
from site_probe import scan, validate_origin


def run(origin, state, *, allow_http=False):
    origin = validate_origin(origin)
    if not allow_http and urlsplit(origin).scheme != "https":
        raise ValueError("External monitoring requires the exact public HTTPS origin.")
    state = Path(state)
    # A dedicated state file is required, never the application's database.
    if not state.exists():
        fd = os.open(state, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    with sqlite3.connect(state) as con:
        tables = {row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if tables - {"site_probe_runs", "site_probe_results", "site_incidents", "site_incident_alerts"}:
            raise ValueError("Use a separate monitor state database, not application data.")
    return scan(origin, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--state", required=True)
    args = parser.parse_args()
    origin = validate_origin(args.origin)
    if urlsplit(origin).scheme != "https":
        parser.error("External monitoring requires HTTPS.")
    # The free preview can take about a minute to wake. Give it one bounded
    # warm-up opportunity before taking a recorded inspection.
    try:
        with httpx.Client(timeout=70, follow_redirects=False, trust_env=False) as client:
            response = client.get(origin + "/api/health")
            if response.status_code != 200:
                time.sleep(15)
    except httpx.HTTPError:
        pass
    rows = run(origin, args.state)
    for path, status, elapsed, outcome in rows:
        print(f"{path}: {outcome} ({status}, {elapsed} ms)")
    with sqlite3.connect(args.state) as con:
        # Summary only; no resident records, tokens or message delivery.
        counts = con.execute("SELECT kind, count(*) FROM site_incident_alerts GROUP BY kind")
        print("Retained local alert totals:", dict(counts))
    return int(any(row[3] != "ok" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())

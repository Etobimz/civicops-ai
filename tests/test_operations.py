import os
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import app, validate_demo_config
from site_probe import scan, recent_checks, validate_origin
from db_tools import copy_database


class ProbeHandler(BaseHTTPRequestHandler):
    broken = True
    extra_links = False
    broken_anchor = False
    unsafe_link = False
    broken_asset = False
    photo_link = False
    broken_photo = False
    cross_link = False
    broken_cross_anchor = False
    seen = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        type(self).seen.append(self.path)
        homepage = '<html><main id="main">CivicOps AI</main>'
        if self.extra_links:
            homepage += '<a href="#'+('missing' if self.broken_anchor else 'main')+'">Jump</a>'
            homepage += '<link rel="stylesheet" href="/static/guide.css">'
            homepage += '<a href="https://external.invalid/not-checked">External</a>'
        if self.photo_link:
            homepage += '<img src="/static/services/parks.webp" alt="">'
        if self.cross_link:
            homepage += '<a href="/guide#fictional-topic">Read guidance</a>'
        if self.unsafe_link:
            homepage += '<a href="/api/requests/fictional-private-reference">Unsafe</a>'
        homepage += '</html>'
        payloads = {
            "/": ("text/html", homepage.encode()),
            "/guide": ("text/html", ('<html>CivicOps AI guide<section id="' +
                      ('different' if self.broken_cross_anchor else 'fictional-topic') +
                      '"></section></html>').encode()),
            "/static/guide.css": ("text/css", b"body{}"),
            "/static/services/parks.webp": ("image/webp", b"fictional HTTP fixture"),
            "/static/style.css": ("text/css", b"body{}"),
            "/static/app.js": ("text/javascript", b"console.log(1)"),
            "/api/health": ("application/json", b'{"status":"ok","database":"ok"}'),
            "/api/services": ("application/json", b"[]"),
            "/api/notice": ("application/json", b"null"),
        }
        if self.path not in payloads:
            self.send_error(404)
            return
        media, body = payloads[self.path]
        broken = ((self.broken and self.path == "/static/app.js") or
                  (self.broken_asset and self.path == "/static/guide.css") or
                  (self.broken_photo and self.path == "/static/services/parks.webp"))
        self.send_response(404 if broken else 200)
        self.send_header("Content-Type", media)
        self.end_headers()
        self.wfile.write(body)


class OperationsTests(unittest.TestCase):
    def test_http_failure_repair_and_access(self):
        with tempfile.TemporaryDirectory() as folder:
            database = str(Path(folder) / "probe.db")
            with patch("app.DB", database):
                admin = TestClient(app)
                self.assertEqual(admin.get("/api/admin/metrics").status_code, 401)
                admin.post("/api/admin/login", json={"password": "test-password"})
                self.assertIsNone(admin.get("/api/admin/metrics").json()["site_checks"])
                staff = TestClient(app)
                staff.post("/api/admin/login", json={"username":"roads-clerk","password":"roads-test"})
                self.assertEqual(staff.get("/api/admin/metrics").status_code, 403)
                ProbeHandler.broken = True
                server = ThreadingHTTPServer(("127.0.0.1", 0), ProbeHandler)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                origin = f"http://127.0.0.1:{server.server_port}"
                try:
                    first = scan(origin, database)
                    self.assertIn(("/static/app.js", 404), [(r[0], r[1]) for r in first])
                    ProbeHandler.broken = False
                    second = scan(origin, database)
                    self.assertTrue(all(r[3] == "ok" for r in second))
                    checks = admin.get("/api/admin/metrics").json()["site_checks"]
                    self.assertEqual([r["path"] for r in checks["results"] if r["repaired"]],
                                     ["/static/app.js"])
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join()
                down = scan(origin, database)
                self.assertTrue(all(r[3] == "unreachable" for r in down))
                self.assertFalse(any(r["repaired"] for r in admin.get("/api/admin/metrics").json()["site_checks"]["results"]))
        for origin in ("file:///tmp/db", "http://user:secret@example.com", "https://example.com/api"):
            with self.assertRaises(ValueError):
                validate_origin(origin)

    def test_discovered_asset_anchor_and_private_link(self):
        with tempfile.TemporaryDirectory() as folder:
            database = str(Path(folder) / "links.db")
            with sqlite3.connect(database):
                pass
            server = ThreadingHTTPServer(("127.0.0.1", 0), ProbeHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            try:
                ProbeHandler.broken = False
                ProbeHandler.extra_links = ProbeHandler.broken_anchor = ProbeHandler.broken_asset = True
                ProbeHandler.seen = []
                first = {r[0]: r[3] for r in scan(origin, database)}
                self.assertEqual(first["/"], "broken_anchor")
                self.assertEqual(first["/static/guide.css"], "http_error")
                ProbeHandler.broken_anchor = ProbeHandler.broken_asset = False
                ProbeHandler.unsafe_link = True
                second = {r[0]: r[3] for r in scan(origin, database)}
                self.assertEqual(second["/"], "unexpected_link")
                self.assertEqual(second["/static/guide.css"], "ok")
                self.assertNotIn("/api/requests/fictional-private-reference", ProbeHandler.seen)
                with sqlite3.connect(database) as con:
                    con.row_factory = sqlite3.Row
                    rows = recent_checks(con)["results"]
                    self.assertTrue(next(r for r in rows if r["path"] == "/static/guide.css")["repaired"])
                    self.assertNotIn("fictional-private-reference", str(rows))
                ProbeHandler.unsafe_link = False
                self.assertTrue(all(r[3] == "ok" for r in scan(origin, database)))
                with sqlite3.connect(database) as con:
                    con.row_factory = sqlite3.Row
                    self.assertTrue(next(r for r in recent_checks(con)["results"] if r["path"] == "/")["repaired"])
            finally:
                ProbeHandler.extra_links = ProbeHandler.broken_anchor = ProbeHandler.broken_asset = ProbeHandler.unsafe_link = False
                server.shutdown()
                server.server_close()
                thread.join()

    def test_cross_page_anchor_failure_and_repair(self):
        with tempfile.TemporaryDirectory() as folder:
            database = str(Path(folder) / "cross-links.db")
            with sqlite3.connect(database):
                pass
            server = ThreadingHTTPServer(("127.0.0.1", 0), ProbeHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            try:
                ProbeHandler.broken = False
                ProbeHandler.cross_link = ProbeHandler.broken_cross_anchor = True
                ProbeHandler.seen = []
                for _ in range(2):
                    rows = {r[0]: r[3] for r in scan(origin, database)}
                    self.assertEqual(rows["/"], "broken_anchor")
                    self.assertEqual(rows["/guide"], "ok")
                ProbeHandler.broken_cross_anchor = False
                self.assertTrue(all(r[3] == "ok" for r in scan(origin, database)))
                self.assertEqual(ProbeHandler.seen.count("/guide"), 3)
                with sqlite3.connect(database) as con:
                    con.row_factory = sqlite3.Row
                    self.assertTrue(next(r for r in recent_checks(con)["results"] if r["path"] == "/")["repaired"])
                    self.assertEqual(con.execute("SELECT kind FROM site_incident_alerts ORDER BY kind").fetchall()[0][0], "failure")
                    self.assertEqual([r[0] for r in con.execute("SELECT kind FROM site_incident_alerts ORDER BY kind")],
                                     ["failure", "recovery"])
                    self.assertNotIn("fictional-topic", str(list(con.iterdump())))
            finally:
                ProbeHandler.cross_link = ProbeHandler.broken_cross_anchor = False
                server.shutdown()
                server.server_close()
                thread.join()

    def test_photo_incident_deduplicates_alerts_and_recovers(self):
        with tempfile.TemporaryDirectory() as folder:
            database = str(Path(folder) / "incidents.db")
            with patch("app.DB", database):
                admin, staff = TestClient(app), TestClient(app)
                self.assertEqual(admin.post("/api/admin/login", json={"password":"test-password"}).status_code, 200)
                self.assertEqual(staff.post("/api/admin/login", json={"username":"roads-clerk","password":"roads-test"}).status_code, 200)
                server = ThreadingHTTPServer(("127.0.0.1", 0), ProbeHandler)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                origin = f"http://127.0.0.1:{server.server_port}"
                photo = "/static/services/parks.webp"
                try:
                    ProbeHandler.broken = False
                    ProbeHandler.photo_link = ProbeHandler.broken_photo = True
                    for _ in range(2):
                        rows = {r[0]: r[3] for r in scan(origin, database)}
                        self.assertEqual(rows[photo], "http_error")
                    incidents = admin.get("/api/admin/metrics").json()["site_incidents"]
                    self.assertEqual(len(incidents["open"]), 1)
                    self.assertEqual(incidents["resolved"], [])
                    active = incidents["open"][0]
                    self.assertEqual((active["path"], active["failure_count"], active["recipient"]), (photo, 2, "admin"))
                    self.assertIsNotNone(active["failure_alert_at"])
                    self.assertIsNone(active["recovery_alert_at"])
                    self.assertEqual(staff.get("/api/admin/metrics").status_code, 403)
                    ProbeHandler.broken_photo = False
                    for _ in range(2):
                        self.assertTrue(all(r[3] == "ok" for r in scan(origin, database)))
                    incidents = admin.get("/api/admin/metrics").json()["site_incidents"]
                    self.assertEqual(incidents["open"], [])
                    self.assertEqual(len(incidents["resolved"]), 1)
                    self.assertEqual(incidents["resolved"][0]["id"], active["id"])
                    self.assertIsNotNone(incidents["resolved"][0]["recovery_alert_at"])
                    with sqlite3.connect(database) as con:
                        self.assertEqual(con.execute("SELECT kind,recipient FROM site_incident_alerts ORDER BY kind").fetchall(),
                                         [("failure","admin"),("recovery","admin")])
                finally:
                    ProbeHandler.photo_link = ProbeHandler.broken_photo = False
                    server.shutdown()
                    server.server_close()
                    thread.join()

    def test_backup_restore_tracking_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            source, backup, restored = [Path(folder) / name for name in ("live.db","backup.db","restore.db")]
            with patch("app.DB", str(source)):
                client = TestClient(app)
                receipt = client.post("/api/requests", json={
                    "category":"parks","description":"Fictional damaged playground",
                    "issue_type":"playground","incident_location":"Demo Park"
                }, headers={"Idempotency-Key":"demo-backup-test-123456"} )
                self.assertEqual(receipt.status_code, 201, receipt.text)
                rid = receipt.json()["id"]
                self.assertEqual(client.post("/api/admin/login", json={"password":"test-password"}).status_code, 200)
                token = client.cookies["civic_session"]
                copy_database(source, backup)
                self.assertEqual(client.get("/api/admin/metrics").status_code, 200)
            copy_database(backup, restored)
            with self.assertRaises(FileExistsError):
                copy_database(source, restored)
            with patch("app.DB", str(restored)):
                resident = TestClient(app)
                self.assertEqual(resident.get("/api/requests/"+rid).json()["status"], "Submitted")
                resident.cookies.set("civic_session", token)
                self.assertEqual(resident.get("/api/admin/metrics").status_code, 401)
                self.assertEqual(resident.post("/api/admin/login", json={"password":"test-password"}).status_code, 200)
                rows = resident.get("/api/admin/requests").json()["items"]
                self.assertEqual(rows[0]["incident_location"], "Demo Park")
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)

    def test_disposable_demo_capacity_and_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            database = str(Path(folder) / "demo.db")
            with patch("app.DB", database), patch("app.DISPOSABLE_DEMO", True), \
                 patch("app.DEMO_REQUEST_LIMIT", 1), patch("app.DEMO_METRIC_LIMIT", 3):
                resident = TestClient(app)
                payload = {"category":"permits","description":"Fictional zoning question"}
                headers = {"Idempotency-Key":"demo-capacity-test-key-123456"}
                first = resident.post("/api/requests", json=payload, headers=headers)
                self.assertEqual(first.status_code, 201)
                blocked = resident.post("/api/requests", json=payload)
                self.assertEqual(blocked.status_code, 503)
                again = resident.post("/api/requests", json=payload, headers=headers)
                self.assertEqual(again.json(), first.json())
                tracked = resident.get("/api/requests/"+first.json()["id"])
                self.assertEqual(tracked.status_code, 200)
                self.assertEqual(tracked.headers["Referrer-Policy"], "no-referrer")
                for _ in range(6):
                    resident.get("/api/services")
                with sqlite3.connect(database) as con:
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM requests").fetchone()[0], 1)
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM metrics").fetchone()[0], 3)

    def test_disposable_demo_rejects_insecure_configuration(self):
        accounts = {"admin":{"role":"admin","password":"fictional-strong-admin"},
                    "staff":{"role":"staff","password":"fictional-strong-staff"}}
        validate_demo_config(accounts, "https://example.test", "1")
        for origin, secure in (("http://example.test","1"), ("https://example.test/","1"),
                               ("https://example.test","0"), (None,"1")):
            with self.assertRaises(ValueError):
                validate_demo_config(accounts, origin, secure)
        with self.assertRaises(ValueError):
            validate_demo_config({"admin":accounts["admin"]}, "https://example.test", "1")

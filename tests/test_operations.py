import os
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import app
from site_probe import scan, recent_checks, validate_origin
from db_tools import copy_database


class ProbeHandler(BaseHTTPRequestHandler):
    broken = True

    def log_message(self, *args):
        pass

    def do_GET(self):
        payloads = {
            "/": ("text/html", b"<html>CivicOps AI</html>"),
            "/static/style.css": ("text/css", b"body{}"),
            "/static/app.js": ("text/javascript", b"console.log(1)"),
            "/api/health": ("application/json", b'{"status":"ok","database":"ok"}'),
            "/api/services": ("application/json", b"[]"),
            "/api/notice": ("application/json", b"null"),
        }
        media, body = payloads[self.path]
        self.send_response(404 if self.broken and self.path == "/static/app.js" else 200)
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

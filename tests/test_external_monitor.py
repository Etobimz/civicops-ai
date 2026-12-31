"""Independent monitor state survives separate invocations without app data."""
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from external_monitor import run
from site_probe import TARGETS


class IndependentMonitorTest(unittest.TestCase):
    def test_outage_repeated_and_repaired(self):
        image = "/static/services/parks.webp"
        class Handler(BaseHTTPRequestHandler):
            broken = True
            seen = []
            def log_message(self, *args):
                pass
            def do_GET(self):
                type(self).seen.append(self.path)
                if self.path == image:
                    status, media, data = (404 if self.broken else 200), "image/webp", b"synthetic"
                elif self.path in TARGETS:
                    status, media = 200, TARGETS[self.path]
                    if self.path in ("/", "/guide"):
                        data = b'<html>CivicOps AI<img src="/static/services/parks.webp"></html>'
                    elif self.path == "/api/health":
                        data = b'{"status":"ok","database":"ok"}'
                    else:
                        data = b"{}"
                else:
                    status, media, data = 404, "text/plain", b"unexpected"
                self.send_response(status)
                self.send_header("Content-Type", media)
                self.end_headers()
                self.wfile.write(data)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                state = Path(directory) / "monitor.sqlite"
                origin = f"http://127.0.0.1:{server.server_port}"
                with self.assertRaises(ValueError):
                    run(origin, state)
                for _ in range(2):
                    self.assertEqual([row[3] for row in run(origin, state, allow_http=True) if row[0] == image], ["http_error"])
                Handler.broken = False
                for _ in range(2):
                    self.assertTrue(all(row[3] == "ok" for row in run(origin, state, allow_http=True)))
                with sqlite3.connect(state) as con:
                    self.assertEqual(con.execute("SELECT path, failure_count, resolved_at IS NOT NULL FROM site_incidents").fetchall(), [(image, 2, 1)])
                    self.assertEqual(con.execute("SELECT kind,recipient FROM site_incident_alerts ORDER BY kind").fetchall(), [("failure","admin"), ("recovery","admin")])
                self.assertTrue(set(Handler.seen) <= set(TARGETS) | {image})
                app_db = Path(directory) / "app.sqlite"
                with sqlite3.connect(app_db) as con:
                    con.execute("CREATE TABLE requests (id TEXT)")
                with self.assertRaises(ValueError):
                    run(origin, app_db, allow_http=True)
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

import os, tempfile, time, unittest
from unittest.mock import patch
from pathlib import Path
from fastapi.testclient import TestClient
tmp=tempfile.TemporaryDirectory()
os.environ["CIVIC_DB"]=str(Path(tmp.name)/"test.db")
os.environ["CIVIC_ADMIN_PASSWORD"]="test-password"
from app import app, db

class CivicTests(unittest.TestCase):
    def setUp(self): self.client=TestClient(app)
    def test_health(self):
        self.assertEqual(self.client.get("/api/health").json()["status"],"ok")
    def test_routing(self):
        self.assertEqual(self.client.post("/api/assistant",json={"text":"pothole in the road"}).json()["category"],"roads")
        self.assertEqual(self.client.post("/api/assistant",json={"text":"garbage was not collected"}).json()["category"],"waste")
    def test_request_lifecycle(self):
        r=self.client.post("/api/requests",json={"category":"roads","description":"Large pothole on demo street"})
        self.assertEqual(r.status_code,201)
        rid=r.json()["id"]
        self.assertEqual(self.client.get("/api/requests/"+rid).json()["status"],"Submitted")
        self.assertEqual(self.client.patch("/api/admin/requests/"+rid,json={"status":"Resolved"}).status_code,401)
        self.assertEqual(self.client.post("/api/admin/login",json={"password":"test-password"}).status_code,200)
        self.assertEqual(self.client.patch("/api/admin/requests/"+rid,json={"status":"Resolved"}).status_code,200)
        self.assertEqual(self.client.get("/api/requests/"+rid).json()["status"],"Resolved")
        self.assertEqual(self.client.get("/api/admin/metrics").status_code,200)
    def test_admin_protected(self):
        self.assertEqual(self.client.get("/api/admin/requests").status_code,401)
    def test_activity_keeps_tracking_references_private(self):
        rid = self.client.post("/api/requests", json={
            "category": "roads", "description": "Fictional sidewalk repair"
        }).json()["id"]
        self.client.post("/api/admin/login", json={"password": "test-password"})
        self.assertEqual(self.client.get(f"/api/requests/{rid}").status_code, 200)
        self.assertEqual(self.client.patch(f"/api/admin/requests/{rid}",
                                          json={"status": "Resolved"}).status_code, 200)
        self.assertEqual(self.client.get(f"/api/missing/{rid}").status_code, 404)
        with db() as con:
            paths = [row["path"] for row in con.execute("SELECT path FROM metrics")]
            self.assertFalse(any(rid in path for path in paths))
            self.assertIn("/api/requests/{rid}", paths)
            self.assertIn("/api/admin/requests/{rid}", paths)
            self.assertIn("/api/(unmatched)", paths)
            con.execute("INSERT INTO metrics(path,status,ms,created) VALUES (?,?,?,?)",
                        (f"/api/admin/requests/{rid}", 200, 1, "legacy"))
        activity = self.client.get("/api/admin/metrics").json()["recent"]
        self.assertEqual(activity[0]["path"], "/api/admin/requests/{rid}")
        self.assertFalse(any(rid in row["path"] for row in activity))
    def test_home(self):
        self.assertIn("CivicOps AI",self.client.get("/").text)

    def sign_in(self, client):
        response = client.post("/api/admin/login", json={"password": "test-password"})
        self.assertEqual(response.status_code, 200)
        return client.cookies["civic_session"]

    def assert_session_denied(self, token):
        client = TestClient(app)
        client.cookies.set("civic_session", token)
        for path in ("/api/admin/metrics", "/api/admin/requests"):
            self.assertEqual(client.get(path).status_code, 401)
        response = client.patch("/api/admin/requests/example", json={"status": "Resolved"})
        self.assertEqual(response.status_code, 401)

    def test_logout_revokes_only_the_current_login(self):
        other = TestClient(app)
        token = self.sign_in(self.client)
        self.assertNotEqual(token, self.sign_in(other))
        self.assertEqual(self.client.post("/api/admin/logout").status_code, 200)
        self.assert_session_denied(token)
        metrics = other.get("/api/admin/metrics")
        self.assertEqual(metrics.status_code, 200)
        self.assertEqual(metrics.headers["Cache-Control"], "no-store")
        self.assertGreater(float(metrics.headers["X-Session-Seconds"]), 0)

    def test_relogin_and_expiry(self):
        old = self.sign_in(self.client)
        current = self.sign_in(self.client)
        self.assert_session_denied(old)
        with patch("app.time.time", return_value=time.time() + 3601):
            self.assert_session_denied(current)
            self.assertEqual(self.client.get("/api/services").status_code, 200)

    def test_login_limit_and_recovery(self):
        start = int(time.time())
        with patch("app.time.time", return_value=start):
            for _ in range(5):
                response = self.client.post("/api/admin/login", json={"password": "wrong-é"})
                self.assertEqual(response.status_code, 401)
            blocked = self.client.post("/api/admin/login", json={"password": "test-password"})
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers["Retry-After"], "300")
        with patch("app.time.time", return_value=start + 300):
            self.sign_in(self.client)

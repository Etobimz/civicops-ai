import os, tempfile, unittest
from pathlib import Path
from fastapi.testclient import TestClient
tmp=tempfile.TemporaryDirectory()
os.environ["CIVIC_DB"]=str(Path(tmp.name)/"test.db")
os.environ["CIVIC_ADMIN_PASSWORD"]="test-password"
from app import app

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
    def test_home(self):
        self.assertIn("CivicOps AI",self.client.get("/").text)

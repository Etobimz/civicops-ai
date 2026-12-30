"""Rate-limit regression tests using only fictional reports."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import app


class SubmissionLimitTests(unittest.TestCase):
    def test_limit_preserves_retry_and_reopens_after_window(self):
        with tempfile.TemporaryDirectory() as folder:
            database = str(Path(folder) / "limits.db")
            with patch("app.DB", database), patch("app.DISPOSABLE_DEMO", True), patch("app.DEMO_SUBMISSION_LIMIT", 2):
                resident = TestClient(app)
                roads = {"category":"roads","description":"Fictional damaged pavement"}
                water = {"category":"water","description":"Fictional drainage concern"}
                key = {"Idempotency-Key":"fictional-limit-key-first-1234"}
                first = resident.post("/api/requests",json=roads,headers=key)
                self.assertEqual(first.status_code,201)
                self.assertEqual(resident.post("/api/requests",json={"category":"water","description":" "}).status_code,422)
                second = resident.post("/api/requests",json=water)
                self.assertEqual(second.status_code,201)
                blocked = resident.post("/api/requests",json=water,headers={"Idempotency-Key":"fictional-limit-key-third-1234"})
                self.assertEqual(blocked.status_code,429)
                self.assertGreater(int(blocked.headers["Retry-After"]),0)
                self.assertEqual(resident.post("/api/requests",json=roads,headers=key).json(),first.json())
                self.assertEqual(resident.post("/api/requests",json=water,headers=key).status_code,409)
                self.assertEqual(resident.get("/api/requests/"+first.json()["id"]).status_code,200)
                with sqlite3.connect(database) as con:
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM requests").fetchone()[0],2)
                    self.assertEqual(con.execute("SELECT accepted FROM submission_limits").fetchone()[0],2)
                    con.execute("UPDATE submission_limits SET until=0")
                recovered = resident.post("/api/requests",json=water,headers={"Idempotency-Key":"fictional-limit-key-third-1234"})
                self.assertEqual(recovered.status_code,201)
                self.assertNotEqual(recovered.json()["id"],second.json()["id"])

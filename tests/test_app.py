import os, tempfile, time, unittest, secrets
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from pathlib import Path
from fastapi.testclient import TestClient
tmp=tempfile.TemporaryDirectory()
os.environ["CIVIC_DB"]=str(Path(tmp.name)/"test.db")
os.environ["CIVIC_ADMIN_PASSWORD"]="test-password"
os.environ["CIVIC_STAFF_ACCOUNTS"] = '{"roads-clerk":{"password":"roads-test","department":"roads"},"waste-clerk":{"password":"waste-test","department":"waste"},"roads-second":{"password":"roads-second-test","department":"roads"}}'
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
        self.assertEqual(self.client.patch("/api/admin/requests/"+rid,json={"status":"Resolved","expected_revision":0}).status_code,401)
        self.assertEqual(self.client.post("/api/admin/login",json={"password":"test-password"}).status_code,200)
        self.assertEqual(self.client.patch("/api/admin/requests/"+rid,json={"status":"Resolved","expected_revision":0}).status_code,200)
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
                                          json={"status":"Resolved","expected_revision":0}).status_code, 200)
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
    def test_service_photos_are_webp(self):
        for service in self.client.get("/api/services").json():
            with self.subTest(department=service["id"]):
                photo = self.client.get(f"/static/services/{service['id']}.webp")
                self.assertEqual(photo.status_code, 200)
                self.assertEqual(photo.headers["content-type"], "image/webp")
                self.assertEqual(photo.content[:4], b"RIFF")
                self.assertEqual(photo.content[8:12], b"WEBP")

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
        response = client.patch("/api/admin/requests/example", json={"status":"Resolved","expected_revision":0})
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

    def test_staff_department_scope_and_resident_update(self):
        roads = self.client.post("/api/requests", json={"category": "roads", "description": "Fictional cracked pavement"}).json()["id"]
        waste = self.client.post("/api/requests", json={"category": "waste", "description": "Fictional missed recycling"}).json()["id"]
        staff = TestClient(app)
        self.assertEqual(staff.post("/api/admin/login", json={"username":"roads-clerk","password":"roads-test"}).status_code, 200)
        self.assertEqual(staff.get("/api/admin/session").json(), {"username":"roads-clerk","role":"staff","department":"roads"})
        page = staff.get("/api/admin/requests").json()
        self.assertTrue(all(r["category"] == "roads" for r in page["items"]))
        self.assertIn(roads, [r["id"] for r in page["items"]])
        self.assertNotIn(waste, [r["id"] for r in page["items"]])
        self.assertEqual(staff.get("/api/admin/metrics").status_code, 403)
        self.assertEqual(staff.patch(f"/api/admin/requests/{waste}",json={"status":"Resolved","expected_revision":0}).status_code, 404)
        self.assertEqual(staff.patch(f"/api/admin/requests/{roads}",json={"status":"Resolved","expected_revision":0}).status_code, 403)
        self.assertEqual(staff.patch(f"/api/admin/requests/{roads}/assignment",json={"assignee":"roads-clerk","expected_revision":0}).status_code, 200)
        self.assertEqual(staff.patch(f"/api/admin/requests/{roads}",json={"status":"Resolved","expected_revision":1}).status_code, 200)
        self.assertEqual(self.client.get(f"/api/requests/{roads}").json()["status"], "Resolved")
        self.assertEqual(self.client.get(f"/api/requests/{waste}").json()["status"], "Submitted")
        self.sign_in(self.client)
        ids = [r["id"] for r in self.client.get("/api/admin/requests").json()["items"]]
        self.assertIn(roads, ids)
        self.assertIn(waste, ids)
        self.assertEqual(self.client.get("/api/admin/metrics").status_code, 200)
        token = staff.cookies["civic_session"]
        self.assertEqual(staff.post("/api/admin/logout").status_code, 200)
        self.assert_session_denied(token)

    def test_queue_pagination_keeps_old_reports_reachable(self):
        # Isolate the bulk records so prior tests cannot affect expected ordering.
        with db() as con:
            con.execute("DELETE FROM requests")
            con.executemany("INSERT INTO requests VALUES (?,?,?,?,?)",
                [(f"fictional-{i:03}", "roads", "Fictional road defect", "Submitted", "2026-12-23") for i in range(125)])
            con.execute("INSERT INTO requests VALUES (?,?,?,?,?)", ("other-dept", "waste", "Fictional bin issue", "Submitted", "2026-12-23"))
        staff = TestClient(app)
        self.assertEqual(staff.post("/api/admin/login",json={"username":"roads-clerk","password":"roads-test"}).status_code, 200)
        page = staff.get("/api/admin/requests?limit=50").json()
        snapshot = page["snapshot"]
        first_ids = [r["id"] for r in page["items"]]
        seen = list(first_ids)
        self.assertEqual(len(seen), 50)
        # A new request must not shift the remaining pages.
        newer = self.client.post("/api/requests",json={"category":"roads","description":"New fictional pothole"}).json()["id"]
        while page["next_before"] is not None:
            page = staff.get("/api/admin/requests",params={"before":page["next_before"],"limit":50,"snapshot":snapshot}).json()
            seen.extend(r["id"] for r in page["items"])
        self.assertEqual(len(seen), 125)
        self.assertEqual(len(set(seen)), 125)
        self.assertEqual(seen[-1], "fictional-000")
        self.assertNotIn(newer, seen)
        self.assertNotIn("other-dept", seen)
        previous = staff.get("/api/admin/requests",params={"snapshot":snapshot,"limit":50}).json()
        self.assertEqual([r["id"] for r in previous["items"]], first_ids)
        refreshed = staff.get("/api/admin/requests").json()
        self.assertEqual(refreshed["items"][0]["id"], newer)
        self.assertEqual(staff.patch("/api/admin/requests/fictional-000/assignment",json={"assignee":"roads-clerk","expected_revision":0}).status_code, 200)
        self.assertEqual(staff.patch("/api/admin/requests/fictional-000",json={"status":"In progress","expected_revision":1}).status_code, 200)
        self.assertEqual(self.client.get("/api/requests/fictional-000").json()["status"], "In progress")
        self.assertEqual(staff.get("/api/admin/requests?limit=0").status_code, 422)
        self.assertEqual(staff.get("/api/admin/requests?before=-1").status_code, 422)
        self.assertEqual(staff.get("/api/admin/requests?before=9223372036854775808").status_code, 422)
        self.assertEqual(staff.get("/api/admin/requests?snapshot=9223372036854775808").status_code, 422)

    def test_request_description_trim_and_validate(self):
        for invalid in ("        ", "  ice  ", "   "):
            result = self.client.post("/api/requests",json={"category":"roads","description":invalid})
            self.assertEqual(result.status_code, 422)
            self.assertIn("8 characters", result.json()["detail"])
        result = self.client.post("/api/requests",json={"category":"roads","description":"   Fictional icy sidewalk   "})
        self.assertEqual(result.status_code, 201)
        with db() as con:
            row = con.execute("SELECT description FROM requests WHERE id=?", (result.json()["id"],)).fetchone()
        self.assertEqual(row["description"], "Fictional icy sidewalk")

    def test_changed_staff_scope_revokes_session(self):
        staff = TestClient(app)
        self.assertEqual(staff.post("/api/admin/login",json={"username":"roads-clerk","password":"roads-test"}).status_code, 200)
        from app import ACCOUNTS
        with patch.dict(ACCOUNTS, {"roads-clerk":{"password":"roads-test","role":"staff","department":"waste"}}):
            self.assertEqual(staff.get("/api/admin/requests").status_code, 401)

    def test_safe_submission_retry_after_lost_response(self):
        payload = {"category":"roads","description":"Fictional sidewalk needs repair"}
        headers = {"Idempotency-Key": secrets.token_urlsafe(24)}
        # Simulate a lost first response: a second client retries the same key.
        first = self.client.post("/api/requests", json=payload, headers=headers)
        retry = TestClient(app).post("/api/requests", json=payload, headers=headers)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(retry.status_code, 201)
        self.assertEqual(first.json(), retry.json())
        rid = retry.json()["id"]
        with db() as con:
            rows = con.execute("SELECT COUNT(*) FROM requests WHERE id=?", (rid,)).fetchone()[0]
            self.assertEqual(rows, 1)
        # A retry returns the original receipt even after staff changed the status.
        self.sign_in(self.client)
        self.assertEqual(self.client.patch(f"/api/admin/requests/{rid}", json={"status":"Resolved","expected_revision":0}).status_code, 200)
        self.assertEqual(self.client.post("/api/requests", json=payload, headers=headers).json(), first.json())
        self.assertEqual(self.client.get(f"/api/requests/{rid}").json()["status"], "Resolved")
        distinct = self.client.post("/api/requests", json=payload,
                                    headers={"Idempotency-Key": secrets.token_urlsafe(24)})
        self.assertEqual(distinct.status_code, 201)
        self.assertNotEqual(distinct.json()["id"], rid)

    def test_concurrent_submission_retries_and_key_conflicts(self):
        payload = {"category":"waste","description":"Fictional missed bin collection"}
        key = secrets.token_urlsafe(24)
        headers = {"Idempotency-Key":key}
        def send(_):
            with TestClient(app) as client:
                return client.post("/api/requests",json=payload,headers=headers)
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(send,range(4)))
        self.assertTrue(all(r.status_code == 201 for r in responses))
        self.assertEqual(len({r.json()["id"] for r in responses}), 1)
        self.assertEqual(self.client.post("/api/requests",json={**payload,"description":"Different fictional report"},
                                          headers=headers).status_code, 409)
        self.assertEqual(self.client.post("/api/requests",json=payload,
                                          headers={"Idempotency-Key":"bad"}).status_code, 400)
        # Surrounding spaces are normalized before checking payload equality.
        padded = self.client.post("/api/requests",json={**payload,"description":"  "+payload["description"]+"  "},headers=headers)
        self.assertEqual(padded.json(), responses[0].json())
        with db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM submission_keys WHERE request_id=?",
                                         (padded.json()["id"],)).fetchone()[0],1)

    def test_private_resident_responses_not_cached(self):
        created = self.client.post("/api/requests",json={"category":"parks","description":"Fictional broken park bench"})
        self.assertEqual(created.headers["Cache-Control"],"no-store")
        tracked = self.client.get("/api/requests/"+created.json()["id"])
        self.assertEqual(tracked.headers["Cache-Control"],"no-store")
        self.assertNotIn("description", tracked.json())
        missing = self.client.get("/api/requests/not-a-real-reference")
        self.assertEqual(missing.status_code,404)
        self.assertEqual(missing.headers["Cache-Control"],"no-store")

    def test_case_assignment_and_revision_conflicts(self):
        rid = self.client.post("/api/requests", json={"category":"roads","description":"Fictional pothole beside park"}).json()["id"]
        path = f"/api/admin/requests/{rid}"
        first, second = TestClient(app), TestClient(app)
        for client, username, password in ((first,"roads-clerk","roads-test"),(second,"roads-second","roads-second-test")):
            self.assertEqual(client.post("/api/admin/login",json={"username":username,"password":password}).status_code,200)
        self.assertEqual(first.patch(path+"/assignment",json={"assignee":"roads-second","expected_revision":0}).status_code,403)
        self.assertEqual(first.patch(path+"/assignment",json={"assignee":"roads-clerk","expected_revision":0}).status_code,200)
        self.assertEqual(second.patch(path+"/assignment",json={"assignee":"roads-second","expected_revision":0}).status_code,409)
        self.assertEqual(second.patch(path+"/assignment",json={"assignee":"roads-second","expected_revision":1}).status_code,403)
        self.assertEqual(second.patch(path,json={"status":"Resolved","expected_revision":1}).status_code,403)
        self.assertEqual(first.patch(path,json={"status":"In progress","expected_revision":1}).status_code,200)
        self.assertEqual(first.patch(path,json={"status":"Resolved","expected_revision":1}).status_code,409)
        self.sign_in(self.client)
        self.assertEqual(self.client.patch(path+"/assignment",json={"assignee":"waste-clerk","expected_revision":2}).status_code,400)
        self.assertEqual(self.client.patch(path+"/assignment",json={"assignee":"missing-account","expected_revision":2}).status_code,400)
        self.assertEqual(self.client.patch(path+"/assignment",json={"assignee":"roads-second","expected_revision":2}).status_code,200)
        self.assertEqual(first.patch(path,json={"status":"Resolved","expected_revision":3}).status_code,403)
        self.assertEqual(second.patch(path,json={"status":"Resolved","expected_revision":3}).status_code,200)
        self.assertEqual(second.patch(path+"/assignment",json={"assignee":None,"expected_revision":4}).status_code,200)
        row = next(r for r in second.get("/api/admin/requests").json()["items"] if r["id"]==rid)
        self.assertIsNone(row["assignee"])
        self.assertEqual(row["revision"],5)
        self.assertEqual(row["status"],"Resolved")
        public = TestClient(app).get(f"/api/requests/{rid}").json()
        self.assertEqual(public["status"],"Resolved")
        self.assertNotIn("assignee",public)
        self.assertNotIn("revision",public)
        self.assertEqual(TestClient(app).patch(path+"/assignment",json={"assignee":None,"expected_revision":5}).status_code,401)

    def test_concurrent_claim_has_one_winner(self):
        rid = self.client.post("/api/requests",json={"category":"roads","description":"Fictional damaged crossing"}).json()["id"]
        first, second = TestClient(app), TestClient(app)
        self.assertEqual(first.post("/api/admin/login",json={"username":"roads-clerk","password":"roads-test"}).status_code,200)
        self.assertEqual(second.post("/api/admin/login",json={"username":"roads-second","password":"roads-second-test"}).status_code,200)
        def claim(pair):
            client, username = pair
            return client.patch(f"/api/admin/requests/{rid}/assignment",json={"assignee":username,"expected_revision":0})
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(claim,[(first,"roads-clerk"),(second,"roads-second")]))
        self.assertEqual(sorted(r.status_code for r in responses),[200,409])
        with db() as con:
            row = con.execute("SELECT assignee, revision FROM request_workflow WHERE request_id=?",(rid,)).fetchone()
        self.assertIn(row["assignee"],["roads-clerk","roads-second"])
        self.assertEqual(row["revision"],1)

    def test_pothole_details_staff_scope_retry_and_tracking(self):
        payload = {"category":"roads", "description":"Fictional deep pothole in lane",
                   "issue_type":"pothole", "incident_location":"  Maple Street at Lake Road  "}
        headers = {"Idempotency-Key": secrets.token_urlsafe(24)}
        first = self.client.post("/api/requests", json=payload, headers=headers)
        self.assertEqual(first.status_code, 201)
        rid = first.json()["id"]
        # A second client repeats the request after the first response is lost.
        retry = TestClient(app).post("/api/requests", json={**payload, "incident_location":"Maple Street at Lake Road"}, headers=headers)
        self.assertEqual(retry.json(), first.json())
        self.assertEqual(self.client.post("/api/requests",json={**payload,"incident_location":"Demo Library"},headers=headers).status_code,409)
        with db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM request_details WHERE request_id=?", (rid,)).fetchone()[0],1)
        public = TestClient(app).get(f"/api/requests/{rid}").json()
        self.assertNotIn("incident_location", public)
        self.assertNotIn("description", public)
        self.assertNotIn("issue_type", public)
        roads, waste = TestClient(app), TestClient(app)
        self.assertEqual(roads.post("/api/admin/login",json={"username":"roads-clerk","password":"roads-test"}).status_code,200)
        self.assertEqual(waste.post("/api/admin/login",json={"username":"waste-clerk","password":"waste-test"}).status_code,200)
        row = next(r for r in roads.get("/api/admin/requests").json()["items"] if r["id"] == rid)
        self.assertEqual(row["issue_type"],"pothole")
        self.assertEqual(row["incident_location"],"Maple Street at Lake Road")
        self.assertNotIn(rid,[r["id"] for r in waste.get("/api/admin/requests").json()["items"]])
        path = f"/api/admin/requests/{rid}"
        self.assertEqual(waste.patch(path+"/assignment",json={"assignee":"waste-clerk","expected_revision":0}).status_code,404)
        self.assertEqual(roads.patch(path+"/assignment",json={"assignee":"roads-clerk","expected_revision":0}).status_code,200)
        self.assertEqual(roads.patch(path,json={"status":"In progress","expected_revision":1}).status_code,200)
        self.assertEqual(self.client.get(f"/api/requests/{rid}").json()["status"],"In progress")

    def test_structured_report_validation_and_legacy_compatibility(self):
        legacy = {"category":"roads", "description":"Fictional damaged roadway"}
        key = {"Idempotency-Key":secrets.token_urlsafe(24)}
        for extras in (
            {"issue_type":"pothole","incident_location":"  "},
            {"issue_type":"pothole","incident_location":"x"*161},
            {"issue_type":"unknown","incident_location":"Demo Library"},
            {"category":"waste","issue_type":"pothole","incident_location":"Demo Library"},
            {"incident_location":"Demo Library"},
        ):
            response = self.client.post("/api/requests",json={**legacy,**extras},headers=key)
            self.assertEqual(response.status_code,422)
            self.assertEqual(response.json()["detail"][0]["loc"][0],"body")
        created = self.client.post("/api/requests",json=legacy,headers=key)
        self.assertEqual(created.status_code,201)
        retry = self.client.post("/api/requests",json={**legacy,"issue_type":None,"incident_location":None},headers=key)
        self.assertEqual(retry.json(),created.json())
        self.sign_in(self.client)
        row = next(r for r in self.client.get("/api/admin/requests").json()["items"] if r["id"] == created.json()["id"])
        self.assertIsNone(row["issue_type"])
        self.assertIsNone(row["incident_location"])

    def test_all_service_types_and_location_rules(self):
        services = self.client.get("/api/services").json()
        self.assertEqual({s["id"] for s in services}, {"roads","parks","water","waste","permits","general"})
        seen = set()
        for service in services:
            self.assertTrue(service["issues"])
            for issue in service["issues"]:
                with self.subTest(issue=issue["id"]):
                    self.assertNotIn(issue["id"], seen)
                    seen.add(issue["id"])
                    payload = {"category":service["id"], "issue_type":issue["id"],
                               "description":"Fictional service request"}
                    key = {"Idempotency-Key":secrets.token_urlsafe(24)}
                    invalid = dict(payload)
                    if issue["location_prompt"]:
                        payload["incident_location"] = "Northhaven Library"
                    else:
                        invalid["incident_location"] = "Unnecessary location"
                    bad = self.client.post("/api/requests", json=invalid, headers=key)
                    self.assertEqual(bad.status_code, 422)
                    self.assertEqual(bad.json()["detail"][0]["loc"][-1], "incident_location")
                    result = self.client.post("/api/requests", json=payload, headers=key)
                    self.assertEqual(result.status_code, 201)
                    self.assertEqual(self.client.post("/api/requests", json=payload, headers=key).json(), result.json())
                    other = "water" if service["id"] != "water" else "parks"
                    self.assertEqual(self.client.post("/api/requests", json={**payload, "category":other}).status_code, 422)

    def test_department_transfer_access_history_and_private_tracking(self):
        payload = {"category":"roads","issue_type":"streetlight","incident_location":"Demo Lane",
                   "description":"Uncollected recycling next to the streetlight"}
        headers = {"Idempotency-Key":secrets.token_urlsafe(24)}
        receipt = self.client.post("/api/requests",json=payload,headers=headers).json()
        rid = receipt["id"]
        path = f"/api/admin/requests/{rid}"
        change = {"category":"waste","reason":"  Collection issue  ","expected_revision":1}
        self.assertEqual(self.client.patch(path+"/department",json=change).status_code,401)
        self.assertEqual(self.client.get(path+"/department-history").status_code,401)
        roads, waste = TestClient(app), TestClient(app)
        for staff, department in [(roads, "roads"), (waste, "waste")]:
            self.assertEqual(staff.post("/api/admin/login", json={
                "username":department+"-clerk", "password":department+"-test"}).status_code, 200)
            self.assertEqual(staff.patch(path+"/department",json=change).status_code,403)
            self.assertEqual(staff.get(path+"/department-history").status_code,403)
        self.assertEqual(roads.patch(path+"/assignment",json={"assignee":"roads-clerk","expected_revision":0}).status_code,200)
        self.sign_in(self.client)
        for fields, status in [({"expected_revision":0},409),({"reason":"   "},422),
                               ({"reason":"x"*241},422),({"category":"roads"},400),({"category":"unknown"},400)]:
            self.assertEqual(self.client.patch(path+"/department",json={**change, **fields}).status_code,status)
        self.assertEqual(self.client.get(path+"/department-history").json(),[])
        result = self.client.patch(path+"/department",json=change)
        self.assertEqual(result.json()["revision"],2)
        self.assertEqual(self.client.patch(path+"/department",json=change).status_code,409)
        self.assertEqual(roads.patch(path,json={"status":"Resolved","expected_revision":2}).status_code,404)
        self.assertNotIn(rid,[r["id"] for r in roads.get("/api/admin/requests").json()["items"]])
        item = next(r for r in waste.get("/api/admin/requests").json()["items"] if r["id"] == rid)
        self.assertIsNone(item["assignee"])
        self.assertEqual(item["incident_location"],"Demo Lane")
        self.assertNotIn("reason",item)
        self.assertEqual(waste.patch(path+"/assignment",json={"assignee":"waste-clerk","expected_revision":2}).status_code,200)
        self.assertEqual(waste.patch(path,json={"status":"In progress","expected_revision":3}).status_code,200)
        self.assertEqual(self.client.post("/api/requests",json=payload,headers=headers).json(),receipt)
        public = TestClient(app).get(f"/api/requests/{rid}").json()
        self.assertEqual(set(public),{"id","category","status","created"})
        self.assertEqual((public["category"],public["status"]),("waste","In progress"))
        history = self.client.get(path+"/department-history")
        self.assertEqual(history.headers["cache-control"],"no-store")
        entry, = history.json()
        self.assertEqual([entry[k] for k in ("previous","destination","reason","actor","revision")],
                         ["roads","waste","Collection issue","admin",2])
        self.assertTrue(entry["changed_at"])
        self.assertNotIn(rid,self.client.get("/api/admin/metrics").text)

    def test_competing_transfers_only_one_succeeds(self):
        rid = self.client.post("/api/requests", json={"category":"general","description":"Fictional inquiry"}).json()["id"]
        clients = [TestClient(app),TestClient(app)]
        for client in clients:
            self.sign_in(client)
        path = f"/api/admin/requests/{rid}"
        def move(client, category):
            return client.patch(path+"/department",json={"category":category,"reason":"Change routing","expected_revision":0})
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(move, clients, ["parks","permits"]))
        self.assertEqual(sorted(r.status_code for r in results),[200,409])
        entry, = clients[0].get(path+"/department-history").json()
        self.assertEqual(entry["destination"],self.client.get(f"/api/requests/{rid}").json()["category"])

    def test_workload_spans_pages_and_excludes_resolved(self):
        with db() as con:
            con.execute("DELETE FROM requests")
            con.executemany("INSERT INTO requests VALUES (?,?,?,?,?)",[
                (f"demo-{i}","waste","Demo collection","Submitted","2026-12-26") for i in range(54)])
        self.sign_in(self.client)
        path = "/api/admin/requests/demo-"
        self.client.patch(path+"0/assignment",json={"expected_revision":0,"assignee":"waste-clerk"})
        self.client.patch(path+"1",json={"status":"Resolved","expected_revision":0})
        self.client.patch(path+"2/department",json={"category":"water","reason":"Drain issue","expected_revision":0})
        workload = self.client.get("/api/admin/metrics").json()["workload"]
        self.assertCountEqual(workload, [{"category":"waste","open_count":52,"unassigned":51},
                                         {"category":"water","open_count":1,"unassigned":1}])


    def test_notice_draft_publish_rollback_expiry_and_permissions(self):
        # Isolate the singleton from any other notice tests.
        with db() as con:
            con.execute("DELETE FROM notice_publications")
            con.execute("DELETE FROM notice_state")
            con.execute("DELETE FROM notice_versions")
        public = TestClient(app)
        self.assertIsNone(public.get("/api/notice").json())
        staff = TestClient(app)
        self.assertEqual(staff.post("/api/admin/login",json={"username":"waste-clerk","password":"waste-test"}).status_code,200)
        draft = {"title":"  Fictional collection delay  ","body":"Bins collected tomorrow.",
                 "expires_at":int(time.time())+3600,"expected_revision":0}
        self.assertEqual(public.post("/api/admin/notice/draft",json=draft).status_code,401)
        self.assertEqual(staff.post("/api/admin/notice/draft",json=draft).status_code,403)
        self.assertEqual(staff.get("/api/admin/notice").status_code,403)
        self.sign_in(self.client)
        admin = self.client
        self.assertEqual(admin.post("/api/admin/notice/draft",json={**draft,"title":"  "}).status_code,422)
        self.assertEqual(admin.post("/api/admin/notice/draft",json={**draft,"expires_at":1}).status_code,422)
        self.assertEqual(admin.post("/api/admin/notice/draft",json=draft).status_code,200)
        self.assertIsNone(public.get("/api/notice").json())
        first = admin.get("/api/admin/notice").json()["draft"]["id"]
        self.assertEqual(admin.post("/api/admin/notice/rollback",json={"expected_revision":1,"version_id":first}).status_code,400)
        self.assertEqual(admin.post("/api/admin/notice/publish",json={"expected_revision":0,"version_id":first}).status_code,409)
        self.assertEqual(admin.post("/api/admin/notice/publish",json={"expected_revision":1,"version_id":first}).status_code,200)
        response = public.get("/api/notice")
        self.assertEqual(response.headers["cache-control"],"no-store")
        self.assertEqual(set(response.json()),{"title","body","expires_at"})
        self.assertEqual(response.json()["title"],"Fictional collection delay")
        self.assertEqual(admin.post("/api/admin/notice/draft",json={**draft,"expected_revision":2,"title":"Fictional correction"}).status_code,200)
        self.assertEqual(public.get("/api/notice").json()["title"],"Fictional collection delay")
        second = admin.get("/api/admin/notice").json()["draft"]["id"]
        self.assertEqual(admin.post("/api/admin/notice/publish",json={"expected_revision":3,"version_id":second}).status_code,200)
        self.assertEqual(public.get("/api/notice").json()["title"],"Fictional correction")
        self.assertEqual(admin.post("/api/admin/notice/rollback",json={"expected_revision":4,"version_id":first}).status_code,200)
        self.assertEqual(public.get("/api/notice").json()["title"],"Fictional collection delay")
        self.assertEqual([row["action"] for row in admin.get("/api/admin/notice").json()["history"]],
                         ["rollback","publish","publish"])
        # Expiry enforced at read and at rollback; no scheduled job required.
        with db() as con:
            con.execute("UPDATE notice_versions SET expires_at=1 WHERE id=?", (first,))
        self.assertIsNone(public.get("/api/notice").json())
        self.assertEqual(admin.post("/api/admin/notice/withdraw",json={"expected_revision":5}).status_code,200)
        self.assertEqual(admin.post("/api/admin/notice/rollback",json={"expected_revision":6,"version_id":first}).status_code,409)
        self.assertIsNone(public.get("/api/notice").json())

    def test_cross_origin_administrative_writes_rejected(self):
        self.sign_in(self.client)
        for headers in ({"Origin":"https://other.example"}, {"Origin":"null"},
                        {"Sec-Fetch-Site":"same-site"}, {"Sec-Fetch-Site":"cross-site"}):
            self.assertEqual(self.client.post("/api/admin/logout",headers=headers).status_code,403)
            self.assertEqual(self.client.get("/api/admin/session").status_code,200)
            self.assertEqual(self.client.post("/api/admin/notice/draft",headers=headers,json={
                "title":"Blocked", "body":"Not allowed", "expires_at":int(time.time())+600,
                "expected_revision":0}).status_code,403)
        with patch.dict(os.environ,{"CIVIC_PUBLIC_ORIGIN":"https://demo.example"}):
            self.assertEqual(self.client.post("/api/admin/logout",headers={"Origin":"http://testserver"}).status_code,403)
            self.assertEqual(self.client.post("/api/admin/logout",headers={
                "Origin":"https://demo.example","Sec-Fetch-Site":"same-origin"}).status_code,200)
        self.assertEqual(self.client.get("/api/admin/session").status_code,401)

import unittest
from fastapi.testclient import TestClient
from app import app
from service_guide import ARTICLES, VERSION


class GuideTests(unittest.TestCase):
    def test_all_topics_have_resolvable_exact_citations(self):
        client = TestClient(app)
        guide = client.get("/guide")
        self.assertEqual(guide.status_code, 200)
        self.assertIn(VERSION, guide.text)
        for key, title, phrases, excerpt in ARTICLES:
            with self.subTest(key=key):
                response = client.post("/api/guide/lookup", json={"text": "Tell me about " + phrases[0]})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                result = response.json()
                self.assertTrue(result["found"])
                self.assertEqual(result["message"], excerpt)
                self.assertEqual(result["source"], {"title": title, "url": "/guide#" + key, "version": VERSION})
                self.assertIn(f'id="{key}"', guide.text)
                self.assertIn(excerpt, guide.text)

    def test_unknown_and_ambiguous_questions_abstain(self):
        client = TestClient(app)
        for question in ("What is the moon made of?", "pothole and blocked drain", "unrecognized code 349"):
            result = client.post("/api/guide/lookup", json={"text": question}).json()
            self.assertFalse(result["found"])
            self.assertIsNone(result["source"])
        self.assertEqual(client.post("/api/guide/lookup", json={"text": "a"*501}).status_code, 422)
        result = client.post("/api/guide/lookup", json={"text": "What is the exact building permit fee?"}).json()
        self.assertIn("does not establish", result["message"])

    def test_haven_routes_with_evidence_and_a_safe_fallback(self):
        client = TestClient(app)
        def ask(text):
            result = client.post("/api/haven", json={"text": text})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.headers["Cache-Control"], "no-store")
            return result.json()

        for key, _, phrases, excerpt in ARTICLES:
            with self.subTest(section=key):
                reply = ask(phrases[0])
                self.assertEqual(reply["guide"]["message"], excerpt)
                self.assertEqual(reply["guide"]["source"]["url"], "/guide#" + key)
                if key not in ("tracking", "emergency"):
                    self.assertEqual(reply["category"], key)
        suggestion = ask("My compost cart is missing")
        self.assertEqual(suggestion["category"], "waste")
        self.assertFalse(suggestion["guide"]["found"])
        self.assertIsNone(suggestion["guide"]["source"])
        self.assertEqual(ask("My recycling hasn't been collected")["category"],"waste")
        self.assertEqual(ask("What is the moon made of?")["intent"],"clarify")
        self.assertCountEqual(ask("A pothole and a water leak")["choices"],["roads","water"])
        self.assertEqual(ask("Track my request about a pothole")["intent"],"tracking")
        self.assertEqual(ask("Emergency water leak")["intent"],"emergency")
        self.assertEqual(client.post("/api/haven",json={"text":"x"*501}).status_code,422)

    def test_haven_recognizes_everyday_questions_without_inventing_dates(self):
        client = TestClient(app)
        for text in ("What happened to my report?", "Any updates on my streetlight complaint?",
                     "What's the status of our missed collection request?"):
            with self.subTest(text=text):
                result = client.post("/api/haven", json={"text": text}).json()
                self.assertEqual(result["intent"], "tracking")
                self.assertEqual(result["guide"]["source"]["url"], "/guide#tracking")
        for text in ("What day do they take the bins out?", "When is recycling picked up?"):
            result = client.post("/api/haven", json={"text": text}).json()
            self.assertEqual(result["category"], "waste")
            self.assertIn("no actual collection dates", result["guide"]["message"])
        for text in ("What happened to my bin?", "When does the park open?", "I want to report a pothole"):
            result = client.post("/api/haven", json={"text": text}).json()
            self.assertNotEqual(result["intent"], "tracking")
            source = result.get("guide", {}).get("source") or {}
            self.assertNotEqual(source.get("url"), "/guide#waste")

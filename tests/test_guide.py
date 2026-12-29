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

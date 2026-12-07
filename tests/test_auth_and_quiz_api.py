import json
import os
import tempfile
import unittest
import uuid

from fastapi.testclient import TestClient

import app


class AuthAndQuizApiTests(unittest.TestCase):
    def setUp(self):
        self.original_db_path = app.DB_PATH
        self.temp_dir = tempfile.TemporaryDirectory()
        app.DB_PATH = os.path.join(self.temp_dir.name, "test.db")
        app.sessions.clear()
        app.init_db()
        self.client = TestClient(app.app)

    def tearDown(self):
        app.DB_PATH = self.original_db_path
        app.sessions.clear()
        self.temp_dir.cleanup()

    def test_signup_shared_quiz_submission_and_persisted_result(self):
        unauthorized = self.client.get("/api/quizzes/not-authorized")
        self.assertEqual(unauthorized.status_code, 401)

        signup = self.client.post("/api/auth/signup", json={
            "name": "Eco Learner", "email": f"{uuid.uuid4()}@example.com", "password": "secure-pass-123"
        })
        self.assertEqual(signup.status_code, 200, signup.text)
        token = signup.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        login = self.client.post("/api/auth/login", json={
            "email": signup.json()["user"]["email"], "password": "secure-pass-123"
        })
        self.assertEqual(login.status_code, 200, login.text)

        quiz_id = str(uuid.uuid4())
        questions = [{"question": "Which is renewable?", "options": ["Solar", "Coal", "Oil", "Gas"],
                      "answer_index": 0, "explanation": "Sunlight is renewable.", "topic": "Energy", "evidence": ""}]
        user = app.current_user(headers["Authorization"])
        with app.db_session() as conn:
            conn.execute("INSERT INTO saved_quizzes (id, owner_id, source_name, topic, difficulty, questions_json) VALUES (?, ?, ?, ?, ?, ?)",
                         (quiz_id, user["id"],
                          "notes.pdf", "Energy", "Easy", json.dumps(questions)))
            conn.commit()

        shared = self.client.get(f"/api/quizzes/{quiz_id}", headers=headers)
        self.assertEqual(shared.status_code, 200, shared.text)
        self.assertIn(f"?quiz={quiz_id}", shared.json()["share_url"])
        self.assertTrue(shared.json()["qr_code"].startswith("data:image/png;base64,"))

        app.sessions.clear()  # The quiz can be reloaded from the database after a process restart.
        result = self.client.post("/api/submit", headers=headers,
                                  json={"session_id": quiz_id, "answers": [2]})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual((result.json()["total"], result.json()["correct"], result.json()["incorrect"], result.json()["percentage"]), (1, 0, 1, 0))
        history = self.client.get("/api/history", headers=headers)
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(history.json()["history"][0]["incorrect"], 1)


if __name__ == "__main__":
    unittest.main()

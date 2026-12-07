import unittest
from quiz_utils import calculate_score, normalize_question, validate_question


class QuizUtilsTests(unittest.TestCase):
    def test_normalize_question(self):
        self.assertEqual(normalize_question("What is Biodiversity?"), "whatisbiodiversity")

    def test_valid_question(self):
        q = {"question": "Which is renewable?", "options": ["Solar", "Coal", "Oil", "Gas"],
             "answer_index": 0, "explanation": "Solar energy is renewable."}
        self.assertTrue(validate_question(q))

    def test_reject_duplicate_options(self):
        q = {"question": "Which is renewable?", "options": ["Solar", "Solar", "Oil", "Gas"],
             "answer_index": 0, "explanation": "Solar energy is renewable."}
        self.assertFalse(validate_question(q))

    def test_reject_invalid_answer_index(self):
        q = {"question": "Which is renewable?", "options": ["Solar", "Coal", "Oil", "Gas"],
             "answer_index": 4, "explanation": "Solar energy is renewable."}
        self.assertFalse(validate_question(q))

    def test_calculate_score_and_topic_stats(self):
        qs = [
            {"question": "Q1", "options": ["A", "B", "C", "D"], "answer_index": 1,
             "explanation": "x", "topic": "Biodiversity"},
            {"question": "Q2", "options": ["A", "B", "C", "D"], "answer_index": 0,
             "explanation": "y", "topic": "Pollution"},
        ]
        result = calculate_score(qs, [1, 2])
        self.assertEqual(result["score"], 1)
        self.assertEqual(result["percentage"], 50)
        self.assertEqual(result["topic_stats"][0]["topic"], "Biodiversity")

    def test_score_rejects_mismatched_answers(self):
        with self.assertRaises(ValueError):
            calculate_score([], [0])


if __name__ == "__main__":
    unittest.main()

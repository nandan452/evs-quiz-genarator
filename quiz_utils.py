import re
from typing import Any


def normalize_question(text: str) -> str:
    return re.sub(r"\W+", "", (text or "").lower())


def validate_question(question: dict[str, Any]) -> bool:
    if not isinstance(question, dict):
        return False
    text = str(question.get("question", "")).strip()
    options = question.get("options", [])
    try:
        answer_index = int(question.get("answer_index", -1))
    except (TypeError, ValueError):
        return False
    if not text or not isinstance(options, list) or len(options) != 4:
        return False
    options = [str(option).strip() for option in options]
    if any(not option for option in options):
        return False
    if len({option.casefold() for option in options}) != 4:
        return False
    if answer_index not in range(4):
        return False
    if not str(question.get("explanation", "")).strip():
        return False
    return True


def calculate_score(questions: list[dict[str, Any]], answers: list[int]) -> dict[str, Any]:
    if len(questions) != len(answers):
        raise ValueError("Answer count does not match question count.")
    score = 0
    review = []
    topic_stats: dict[str, dict[str, int]] = {}
    for question, selected in zip(questions, answers):
        if selected not in range(4):
            selected = -1
        correct = selected == int(question["answer_index"])
        score += int(correct)
        topic = str(question.get("topic") or "Environmental Science")
        stats = topic_stats.setdefault(topic, {"correct": 0, "total": 0})
        stats["total"] += 1
        stats["correct"] += int(correct)
        review.append({
            "question": question["question"],
            "options": question["options"],
            "selected_index": selected,
            "answer_index": int(question["answer_index"]),
            "correct": correct,
            "explanation": question.get("explanation", ""),
            "evidence": question.get("evidence", ""),
            "topic": topic,
        })
    return {
        "score": score,
        "total": len(questions),
        "percentage": round(score / len(questions) * 100) if questions else 0,
        "topic_stats": [
            {"topic": topic, "correct": stats["correct"], "total": stats["total"],
             "accuracy": round(stats["correct"] / stats["total"] * 100)}
            for topic, stats in topic_stats.items()
        ],
        "review": review,
    }

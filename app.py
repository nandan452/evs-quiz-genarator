import os
import json
import re
import uuid
import base64
import io
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import fitz
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from groq import Groq
from pydantic import BaseModel
import bcrypt
import jwt
import qrcode
from quiz_utils import normalize_question, validate_question, calculate_score
import sqlite3
from contextlib import contextmanager
from collections import Counter
import math

load_dotenv()

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(APP_DIR, "static")
MAX_FILE_BYTES = 15 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf"}

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://127.0.0.1:8000").rstrip("/")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
JWT_SECRET = os.getenv("JWT_SECRET", "local-development-secret-change-before-deploy")
JWT_ALGORITHM = "HS256"
IS_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))

if os.getenv("RENDER"):
    if not IS_POSTGRES:
        raise RuntimeError("Set DATABASE_URL to the Neon PostgreSQL connection string on Render.")
    if not os.getenv("FRONTEND_URL", "").startswith("https://"):
        raise RuntimeError("Set FRONTEND_URL to the deployed HTTPS Vercel origin on Render.")
    if not os.getenv("JWT_SECRET") or JWT_SECRET == "local-development-secret-change-before-deploy":
        raise RuntimeError("Set a unique JWT_SECRET in the Render environment.")

app = FastAPI(title="EcoQuiz AI", version="1.0.0")
allowed_origins = [origin.strip().rstrip("/") for origin in os.getenv("CORS_ORIGINS", FRONTEND_URL).split(",") if origin.strip()]
app.add_middleware(CORSMiddleware, allow_origins=allowed_origins, allow_credentials=True, allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Authorization", "Content-Type"])
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

sessions = {}
DB_PATH = os.getenv("SQLITE_PATH", os.path.join(APP_DIR, "ecoquiz.db"))


def db_connect():
    if IS_POSTGRES:
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(DATABASE_URL, row_factory=dict_row)
    return sqlite3.connect(DB_PATH)


@contextmanager
def db_session():
    conn = db_connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def db_sql(sql):
    return sql.replace("?", "%s") if IS_POSTGRES else sql


def init_db():
    with db_session() as conn:
        if IS_POSTGRES:
            conn.execute("""CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS saved_quizzes (
                id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id),
                source_name TEXT, topic TEXT NOT NULL, difficulty TEXT NOT NULL,
                questions_json TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS quiz_history (
                id BIGSERIAL PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
                quiz_id TEXT NOT NULL REFERENCES saved_quizzes(id), created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                source_name TEXT, topic TEXT, difficulty TEXT, score INTEGER NOT NULL,
                total INTEGER NOT NULL, incorrect INTEGER NOT NULL, percentage INTEGER NOT NULL)""")
        else:
            conn.execute("""CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS saved_quizzes (
                id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id),
                source_name TEXT, topic TEXT NOT NULL, difficulty TEXT NOT NULL,
                questions_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS quiz_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                source_name TEXT, topic TEXT, difficulty TEXT, score INTEGER NOT NULL,
                total INTEGER NOT NULL, percentage INTEGER NOT NULL, user_id TEXT,
                quiz_id TEXT, incorrect INTEGER NOT NULL DEFAULT 0)""")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(quiz_history)").fetchall()}
            for name, kind in (("user_id", "TEXT"), ("quiz_id", "TEXT"), ("incorrect", "INTEGER NOT NULL DEFAULT 0")):
                if name not in columns:
                    conn.execute(f"ALTER TABLE quiz_history ADD COLUMN {name} {kind}")
        conn.commit()


init_db()


class QuizAnswer(BaseModel):
    session_id: str
    answers: List[int]


class Credentials(BaseModel):
    name: Optional[str] = None
    email: str
    password: str


def current_user(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Please log in to continue.")
    try:
        payload = jwt.decode(authorization.split(" ", 1)[1], JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("sub")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Your login has expired. Please log in again.")
    with db_session() as conn:
        user = conn.execute(db_sql("SELECT id, name, email FROM users WHERE id = ?"), (user_id,)).fetchone()
    if not user:
        raise HTTPException(status_code=401, detail="Please log in to continue.")
    return dict(user) if IS_POSTGRES else {"id": user[0], "name": user[1], "email": user[2]}


def issue_token(user):
    token = jwt.encode({"sub": user["id"], "exp": datetime.now(timezone.utc) + timedelta(days=7)}, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return {"token": token, "user": {"name": user["name"], "email": user["email"]}}


def quiz_qr(quiz_id):
    url = f"{FRONTEND_URL}/?quiz={quiz_id}"
    image = qrcode.make(url)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return {"share_url": url, "qr_code": "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")}


def extract_pdf_text(data: bytes) -> str:
    try:
        doc = fitz.open(stream=data, filetype="pdf")
        text = "\n".join(page.get_text("text") for page in doc)
        doc.close()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read this PDF: {exc}")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 100:
        raise HTTPException(
            status_code=400,
            detail="Very little selectable text was found. Please upload a text-based PDF, not a scanned image PDF."
        )
    return text


def chunk_text(text: str, chunk_words: int = 180, overlap: int = 35) -> List[str]:
    words = text.split()
    if not words:
        return []
    chunks = []
    start = 0
    while start < len(words):
        end = min(start + chunk_words, len(words))
        chunks.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start = end - overlap
    return chunks


def retrieve_chunks(text: str, query: str, top_k: int = 5):
    chunks = chunk_text(text)
    if not chunks:
        raise HTTPException(status_code=400, detail="No usable text chunks were found.")
    stop_words = {
        "the", "and", "for", "with", "from", "that", "this", "into", "about", "most",
        "useful", "content", "multiple", "choice", "questions", "question", "quiz",
        "environmental", "science", "easy", "medium", "hard",
    }
    query_terms = {
        term for term in re.findall(r"[a-z0-9]{2,}", query.lower()) if term not in stop_words
    }
    if not query_terms:
        query_terms = set(re.findall(r"[a-z0-9]{2,}", query.lower()))

    tokenized = [re.findall(r"[a-z0-9]{2,}", chunk.lower()) for chunk in chunks]
    document_frequency = Counter(term for terms in tokenized for term in set(terms))
    total_chunks = len(chunks)
    ranked = []
    for index, terms in enumerate(tokenized):
        frequencies = Counter(terms)
        length = max(len(terms), 1)
        score = sum(
            math.log(1 + (total_chunks - document_frequency[term] + 0.5) / (document_frequency[term] + 0.5))
            * (frequencies[term] * 2.2 / (frequencies[term] + 1.2 * (0.25 + 0.75 * length / 180)))
            for term in query_terms
            if frequencies[term]
        )
        ranked.append((score, index))

    ranked.sort(key=lambda item: (-item[0], item[1]))
    matches = [item for item in ranked if item[0] > 0][:top_k]
    if not matches:
        matches = ranked[:top_k]
    selected = [{"text": chunks[index], "similarity": float(score)} for score, index in matches]
    return selected, total_chunks


def get_groq_client():
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise HTTPException(
            status_code=400,
            detail="Groq API key is missing. Add GROQ_API_KEY to the .env file, then restart the app."
        )
    return Groq(api_key=key)


def parse_json_from_model(content: str):
    content = content.strip()
    content = re.sub(r"^```(?:json)?\s*", "", content, flags=re.IGNORECASE)
    content = re.sub(r"\s*```$", "", content)
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, flags=re.DOTALL)
        if not match:
            raise ValueError("The AI did not return valid JSON.")
        return json.loads(match.group(0))


def generate_questions(context: str, topic: str, difficulty: str, count: int):
    client = get_groq_client()
    model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    prompt = f"""
You are an educational quiz generator for Environmental Science.
Create exactly {count} multiple-choice questions using ONLY the SOURCE MATERIAL below.
Do not use outside knowledge. If the source does not support enough questions, create fewer questions rather than inventing facts.
Topic requested: {topic}
Difficulty: {difficulty}

Return only valid JSON with this exact shape:
{{
  "questions": [
    {{
      "question": "Question text",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "answer_index": 0,
      "explanation": "Short explanation supported by the source",
      "topic": "Short topic label",
      "evidence": "Short exact or near-exact supporting phrase from the source"
    }}
  ]
}}

Rules:
- Each question must have exactly four distinct options.
- answer_index must be an integer from 0 to 3.
- Exactly one option should be correct.
- Avoid ambiguous wording, trick questions, and duplicate questions.
- Explanations and evidence must be grounded in the source material.
- Keep options concise and plausible.
- Do not include markdown or text outside JSON.

SOURCE MATERIAL:
<source>
{context[:24000]}
</source>
"""
    try:
        completion = client.chat.completions.create(
            model=model_name,
            messages=[
                {"role": "system", "content": "Follow the user's constraints exactly. Return strict JSON only."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "evs_quiz",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "properties": {
                            "questions": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "question": {"type": "string"},
                                        "options": {"type": "array", "items": {"type": "string"}},
                                        "answer_index": {"type": "integer", "enum": [0, 1, 2, 3]},
                                        "explanation": {"type": "string"},
                                        "topic": {"type": "string"},
                                        "evidence": {"type": "string"},
                                    },
                                    "required": ["question", "options", "answer_index", "explanation", "topic", "evidence"],
                                    "additionalProperties": False,
                                },
                            }
                        },
                        "required": ["questions"],
                        "additionalProperties": False,
                    },
                },
            },
        )
        content = completion.choices[0].message.content or ""
        data = parse_json_from_model(content)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Groq request failed: {exc}")

    raw_questions = data.get("questions", [])
    valid = []
    seen = set()
    for q in raw_questions:
        if not isinstance(q, dict):
            continue
        question = str(q.get("question", "")).strip()
        options = q.get("options", [])
        explanation = str(q.get("explanation", "")).strip()
        evidence = str(q.get("evidence", "")).strip()
        topic_label = str(q.get("topic", topic)).strip() or topic
        try:
            answer_index = int(q.get("answer_index", -1))
        except (TypeError, ValueError):
            answer_index = -1
        if not question or len(options) != 4 or answer_index not in range(4):
            continue
        options = [str(x).strip() for x in options]
        if any(not x for x in options) or len(set(x.casefold() for x in options)) != 4:
            continue
        normalized = re.sub(r"\W+", "", question.lower())
        if normalized in seen:
            continue
        seen.add(normalized)
        # Basic evidence check: retain a question only if its evidence has some overlap with source.
        source_lower = context.lower()
        evidence_words = [w for w in re.findall(r"\b[a-zA-Z]{4,}\b", evidence.lower())]
        overlap = sum(1 for w in set(evidence_words) if w in source_lower)
        if evidence and evidence_words and overlap / max(len(set(evidence_words)), 1) < 0.45:
            continue
        valid.append({
            "question": question,
            "options": options,
            "answer_index": answer_index,
            "explanation": explanation,
            "topic": topic_label,
            "evidence": evidence,
        })
    if not valid:
        raise HTTPException(
            status_code=502,
            detail="The AI returned no questions that passed basic validation. Try a different topic or upload a text-rich PDF."
        )
    return valid[:count]


@app.get("/", response_class=HTMLResponse)
def home():
    with open(os.path.join(STATIC_DIR, "index.html"), "r", encoding="utf-8") as f:
        return f.read()


@app.get("/config.js")
def frontend_config():
    return Response(content="window.ECOQUIZ_API_URL = '';", media_type="application/javascript")


@app.get("/api/health")
def health():
    return {"status": "ok", "groq_key_configured": bool(os.getenv("GROQ_API_KEY", "").strip())}


@app.post("/api/auth/signup")
def signup(payload: Credentials):
    name = (payload.name or "").strip()
    email = payload.email.strip().lower()
    if not name or len(name) > 100:
        raise HTTPException(status_code=400, detail="Enter your name (up to 100 characters).")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    if len(payload.password) < 8 or len(payload.password.encode("utf-8")) > 72:
        raise HTTPException(status_code=400, detail="Password must be 8 to 72 UTF-8 bytes long.")
    user = {"id": str(uuid.uuid4()), "name": name, "email": email,
            "password_hash": bcrypt.hashpw(payload.password.encode(), bcrypt.gensalt()).decode()}
    try:
        with db_session() as conn:
            conn.execute(db_sql("INSERT INTO users (id, name, email, password_hash) VALUES (?, ?, ?, ?)"),
                         (user["id"], name, email, user["password_hash"]))
            conn.commit()
    except Exception as exc:
        if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        raise
    return issue_token(user)


@app.post("/api/auth/login")
def login(payload: Credentials):
    email = payload.email.strip().lower()
    if len(payload.password.encode("utf-8")) > 72:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    with db_session() as conn:
        row = conn.execute(db_sql("SELECT id, name, email, password_hash FROM users WHERE email = ?"), (email,)).fetchone()
    user = dict(row) if IS_POSTGRES and row else (dict(zip(("id", "name", "email", "password_hash"), row)) if row else None)
    if not user or not bcrypt.checkpw(payload.password.encode(), user["password_hash"].encode()):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    return issue_token(user)


@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return {"user": {"name": user["name"], "email": user["email"]}}


@app.post("/api/generate")
async def generate_quiz(
    file: UploadFile = File(...),
    topic: str = Form("Environmental Science"),
    difficulty: str = Form("Medium"),
    count: int = Form(10),
    user=Depends(current_user),
):
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")
    if count < 3 or count > 15:
        raise HTTPException(status_code=400, detail="Choose between 3 and 15 questions.")
    if difficulty not in {"Easy", "Medium", "Hard"}:
        raise HTTPException(status_code=400, detail="Choose Easy, Medium, or Hard difficulty.")
    data = await file.read()
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="PDF is too large. Maximum size is 15 MB.")
    text = extract_pdf_text(data)
    query = f"Environmental Science topic: {topic}. Find the most useful content for {difficulty} multiple-choice quiz questions."
    retrieved, chunk_count = retrieve_chunks(text, query, top_k=6)
    context = "\n\n--- Retrieved source section ---\n\n".join(item["text"] for item in retrieved)
    questions = generate_questions(context, topic.strip() or "Environmental Science", difficulty, count)
    session_id = str(uuid.uuid4())
    sessions[session_id] = {
        "questions": questions,
        "topic": topic.strip() or "Environmental Science",
        "difficulty": difficulty,
        "source_name": file.filename,
        "quiz_id": session_id,
    }
    public_questions = [
        {
            "question": q["question"],
            "options": q["options"],
            "topic": q["topic"],
            "explanation": q["explanation"],
        }
        for q in questions
    ]
    with db_session() as conn:
        conn.execute(db_sql("INSERT INTO saved_quizzes (id, owner_id, source_name, topic, difficulty, questions_json) VALUES (?, ?, ?, ?, ?, ?)"),
                     (session_id, user["id"], file.filename, topic.strip() or "Environmental Science", difficulty, json.dumps(questions)))
        conn.commit()
    return {
        "session_id": session_id,
        "questions": public_questions,
        "source_name": file.filename,
        "chunks_processed": chunk_count,
        "chunks_retrieved": len(retrieved),
        "question_count": len(public_questions),
        "difficulty": difficulty,
        "topic": topic.strip() or "Environmental Science",
        **quiz_qr(session_id),
    }


@app.get("/api/quizzes/{quiz_id}")
def get_quiz(quiz_id: str, user=Depends(current_user)):
    with db_session() as conn:
        row = conn.execute(db_sql("SELECT id, source_name, topic, difficulty, questions_json FROM saved_quizzes WHERE id = ?"), (quiz_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="This quiz link is invalid or expired.")
    record = dict(row) if IS_POSTGRES else dict(zip(("id", "source_name", "topic", "difficulty", "questions_json"), row))
    questions = json.loads(record["questions_json"])
    sessions[quiz_id] = {"questions": questions, "topic": record["topic"], "difficulty": record["difficulty"], "source_name": record["source_name"], "quiz_id": quiz_id}
    return {"session_id": quiz_id, "questions": [{"question": q["question"], "options": q["options"], "topic": q["topic"], "explanation": q["explanation"]} for q in questions],
            "source_name": record["source_name"], "question_count": len(questions), "difficulty": record["difficulty"], "topic": record["topic"], **quiz_qr(quiz_id)}


@app.get("/api/history")
def quiz_history(user=Depends(current_user)):
    with db_session() as conn:
        rows = conn.execute(db_sql("SELECT created_at, source_name, topic, difficulty, score, total, percentage, incorrect FROM quiz_history WHERE user_id = ? ORDER BY id DESC LIMIT 20"), (user["id"],)).fetchall()
    keys = ("created_at", "source_name", "topic", "difficulty", "score", "total", "percentage", "incorrect")
    return {"history": [dict(row) if IS_POSTGRES else dict(zip(keys, row)) for row in rows]}


@app.post("/api/submit")
def submit_quiz(payload: QuizAnswer, user=Depends(current_user)):
    session = sessions.get(payload.session_id)
    if not session:
        get_quiz(payload.session_id, user)
        session = sessions[payload.session_id]
    questions = session["questions"]
    if len(payload.answers) != len(questions):
        raise HTTPException(status_code=400, detail="Answer count does not match the quiz.")
    score = 0
    topic_stats = {}
    review = []
    for i, (q, selected) in enumerate(zip(questions, payload.answers)):
        if selected not in range(4):
            selected = -1
        correct = selected == q["answer_index"]
        score += int(correct)
        label = q.get("topic") or session["topic"]
        stats = topic_stats.setdefault(label, {"correct": 0, "total": 0})
        stats["total"] += 1
        stats["correct"] += int(correct)
        review.append({
            "question": q["question"],
            "options": q["options"],
            "selected_index": selected,
            "answer_index": q["answer_index"],
            "correct": correct,
            "explanation": q["explanation"],
            "evidence": q.get("evidence", ""),
            "topic": label,
        })
    weak_topics = [
        {"topic": topic, "accuracy": round(stats["correct"] / stats["total"] * 100)}
        for topic, stats in topic_stats.items()
        if stats["correct"] < stats["total"]
    ]
    weak_topics.sort(key=lambda x: x["accuracy"])
    result = {
        "score": score,
        "total": len(questions),
        "correct": score,
        "incorrect": len(questions) - score,
        "percentage": round(score / len(questions) * 100),
        "topic_stats": [
            {"topic": topic, "correct": stats["correct"], "total": stats["total"],
             "accuracy": round(stats["correct"] / stats["total"] * 100)}
            for topic, stats in topic_stats.items()
        ],
        "weak_topics": weak_topics,
        "review": review,
    }
    with db_session() as conn:
        conn.execute(db_sql("INSERT INTO quiz_history (user_id, quiz_id, source_name, topic, difficulty, score, total, incorrect, percentage) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"),
                     (user["id"], session["quiz_id"], session["source_name"], session["topic"], session["difficulty"], score, len(questions), len(questions) - score, result["percentage"]))
        conn.commit()
    return result

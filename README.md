# EcoQuiz AI — RAG Quiz Generator Prototype

A local web prototype for generating Environmental Science MCQs from a student's PDF study material.

## Features
- PDF upload and text extraction
- Text chunking and fast keyword-based passage retrieval
- Question generation through the Groq API
- Basic output validation and duplicate filtering
- Interactive multiple-choice quiz
- Score, answer explanations, and weak-topic feedback

## Requirements
- Python 3.10 or 3.11 recommended
- Internet connection for installing packages and calling Groq
- Groq API key

## Setup on Windows (VS Code)

1. Extract this ZIP.
2. Open the `evs_rag_quiz_prototype` folder in VS Code.
3. Open **Terminal → New Terminal**.
4. Create a virtual environment:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If `py -3.11` is unavailable, try `python -m venv .venv`.

5. Install dependencies:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

6. Copy `.env.example` to a new file named `.env`. Put your own Groq API key in `GROQ_API_KEY`.
   - Never share or commit your `.env` file.
   - Get API access from the official Groq console. Availability, model names, and free limits can change.

7. Start the server:

   ```powershell
   uvicorn app:app --reload
   ```

8. Open `http://127.0.0.1:8000` in your browser.

## First run
Quiz generation sends selected PDF passages to Groq. Use a PDF with selectable text; scanned PDFs need OCR, which is not included in this first prototype. The first request may take longer while the free Render service wakes up.
Choose 10, 15, or 20 questions. The generator uses a wider set of PDF sections to support the selected question count.

## Important limitations
- This is a student-project prototype, not a production service.
- Active browser timers reset if a learner reloads the page; saved quizzes and account results are stored in the configured database.
- The validator performs format checks, duplicate filtering, and a lightweight evidence-overlap check. This does not guarantee factual correctness; faculty review is still needed.
- The `topic` field guides retrieval, but a generic PDF may not contain the selected topic.
- API calls may incur usage or rate limits according to your Groq account.


## Tests
Run the lightweight utility tests with:

```powershell
python -m unittest discover -s tests -v
```

Local quiz summaries are recorded in `ecoquiz.db` (SQLite), and deployed quiz summaries are stored in PostgreSQL. Uploaded PDF contents are not stored in the database.

## Accounts, quiz links, and deployment

Accounts use bcrypt password hashes and signed JWTs. Quiz question sets are stored in the database so QR links remain valid after a server restart. Each learner's score history is saved against their account. Local runs use SQLite; setting `DATABASE_URL` switches the backend to PostgreSQL (including Neon).

### Run locally

1. Copy `.env.example` to `.env` and set `GROQ_API_KEY`.
2. Install dependencies with `pip install -r requirements.txt`.
3. Start the backend with `uvicorn app:app --reload` and open `http://127.0.0.1:8000`.
4. Create an account, generate a quiz, and use its QR or copyable quiz link to open it in a private browser window. Sign in there to verify it returns to the quiz.

### Neon PostgreSQL

Create a Neon project and database, then copy its pooled or direct connection string. Keep the `sslmode=require` query parameter and set this as Render's `DATABASE_URL`. The backend creates the user, quiz, and score tables when it starts. Never commit the connection string.

### Render backend

Create a Render web service from this repository. `render.yaml` supplies the Python build and start commands. Configure these environment variables in Render:

- `GROQ_API_KEY`: your Groq API key.
- `GROQ_MODEL`: optional Groq model ID; defaults to `openai/gpt-oss-20b`.
- `DATABASE_URL`: the Neon connection string.
- `JWT_SECRET`: a unique, long random secret (Render can generate one).
- `FRONTEND_URL`: your deployed Vercel origin, for example `https://ecoquiz.example.com`.
- `CORS_ORIGINS`: the same Vercel origin; add any additional trusted frontend origins as comma-separated values.
- `ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH`: optional separate administrator credentials for the protected student-performance dashboard. Generate the bcrypt hash locally with:

  ```powershell
  python -c "import bcrypt,getpass; print(bcrypt.hashpw(getpass.getpass('Admin password: ').encode(), bcrypt.gensalt()).decode())"
  ```

  Add the email and generated hash as Render environment variables. Open `https://<your-vercel-domain>/admin.html` to sign in. Admin access is separate from student signup and is disabled until both environment variables are set.

The Render URL is the backend API URL, for example `https://ecoquiz-api.onrender.com`.

### Vercel frontend

Import the repository as a Vercel project, keeping the repository root as the project root. The included build script publishes only the existing `static` frontend files. Set the Vercel environment variable `ECOQUIZ_API_URL` to the Render backend origin (for example `https://ecoquiz-api.onrender.com`), then deploy. Set the Render `FRONTEND_URL` and `CORS_ORIGINS` to the resulting Vercel production origin and redeploy the backend. QR links use `FRONTEND_URL`, so it must be the public frontend origin, not the API URL or localhost.

### Deployment notes

- Keep `.env` local. Use `.env.example` as the variable checklist for local development; configure production secrets in the hosting dashboards.
- If the Vercel production domain changes, update Render's `FRONTEND_URL` and `CORS_ORIGINS` so new QR codes and browser requests use the new origin.
- Render's local filesystem is temporary; production quiz and account data belongs in Neon, not the local SQLite file.
- Existing browser UI, PDF retrieval, question generation, timer, answer review, and weak-topic feedback are retained.

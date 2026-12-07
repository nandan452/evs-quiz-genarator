const uploadForm = document.querySelector("#upload-form");
const fileInput = document.querySelector("#pdf-file");
const uploadZone = document.querySelector("#upload-zone");
const fileTitle = document.querySelector("#file-title");
const fileSubtitle = document.querySelector("#file-subtitle");
const notice = document.querySelector("#notice");
const generateBtn = document.querySelector("#generate-btn");
const quizSection = document.querySelector("#quiz-section");
const quizForm = document.querySelector("#quiz-form");
const questionList = document.querySelector("#question-list");
const progressFill = document.querySelector("#progress-fill");
const progressLabel = document.querySelector("#progress-label");
const resultsSection = document.querySelector("#results-section");
const API_BASE = (window.ECOQUIZ_API_URL || "").replace(/\/$/, "");
const authPanel = document.querySelector("#auth-panel");
const authForm = document.querySelector("#auth-form");
const authTokenKey = "ecoquiz_auth_token";
let authMode = "login";
let pendingQuizId = new URLSearchParams(window.location.search).get("quiz");
let activeQuiz = null;
let timerInterval = null;
let timeRemaining = 0;
let quizFinished = false;

function authToken() { return localStorage.getItem(authTokenKey); }
function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (authToken()) headers.set("Authorization", `Bearer ${authToken()}`);
  return fetch(`${API_BASE}${path}`, { ...options, headers });
}

function setLoggedIn(loggedIn) {
  document.body.classList.toggle("logged-out", !loggedIn);
  authPanel.classList.toggle("hidden", loggedIn);
  document.querySelector("#logout-btn").classList.toggle("hidden", !loggedIn);
}

function updateAuthMode() {
  const signup = authMode === "signup";
  document.querySelector("#auth-title").textContent = signup ? "Create your account" : "Welcome back";
  document.querySelector("#auth-description").textContent = pendingQuizId ? "Log in to open your shared quiz." : "Log in or create an account to get started.";
  document.querySelector("#auth-name-label").classList.toggle("hidden", !signup);
  document.querySelector("#auth-name").required = signup;
  document.querySelector("#auth-password").autocomplete = signup ? "new-password" : "current-password";
  document.querySelector("#auth-submit span").textContent = signup ? "Create account" : "Log in";
  document.querySelector("#auth-switch-copy").innerHTML = signup
    ? 'Already have an account? <button id="auth-switch" type="button">Log in</button>'
    : 'New to EcoQuiz? <button id="auth-switch" type="button">Create an account</button>';
  document.querySelector("#auth-switch").addEventListener("click", () => { authMode = signup ? "login" : "signup"; updateAuthMode(); });
}

async function loadSharedQuiz() {
  if (!pendingQuizId) return;
  try {
    const response = await apiFetch(`/api/quizzes/${encodeURIComponent(pendingQuizId)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Could not open this quiz.");
    activeQuiz = data;
    quizFinished = false;
    renderQuiz(data);
    startQuizTimer(data.questions.length);
    quizSection.classList.remove("hidden");
    resultsSection.classList.add("hidden");
    quizSection.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) { showNotice(err.message, true); }
}

async function checkAuthentication() {
  if (!authToken()) { setLoggedIn(false); updateAuthMode(); return; }
  try {
    const response = await apiFetch("/api/auth/me");
    if (!response.ok) throw new Error("login expired");
    setLoggedIn(true);
    if (pendingQuizId) await loadSharedQuiz();
  } catch (_) { localStorage.removeItem(authTokenKey); setLoggedIn(false); updateAuthMode(); }
}

authForm.addEventListener("submit", async event => {
  event.preventDefault();
  const notice = document.querySelector("#auth-notice");
  notice.classList.add("hidden");
  const submit = document.querySelector("#auth-submit");
  submit.disabled = true;
  try {
    const response = await fetch(`${API_BASE}/api/auth/${authMode}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: document.querySelector("#auth-name").value, email: document.querySelector("#auth-email").value, password: document.querySelector("#auth-password").value })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Could not sign in.");
    localStorage.setItem(authTokenKey, data.token);
    setLoggedIn(true);
    if (pendingQuizId) await loadSharedQuiz();
  } catch (err) { notice.textContent = err.message; notice.classList.remove("hidden"); notice.classList.add("error"); }
  finally { submit.disabled = false; }
});

document.querySelector("#logout-btn").addEventListener("click", () => {
  localStorage.removeItem(authTokenKey);
  activeQuiz = null;
  quizSection.classList.add("hidden");
  resultsSection.classList.add("hidden");
  setLoggedIn(false);
  updateAuthMode();
});

document.querySelector("#copy-share-link").addEventListener("click", async () => {
  if (!activeQuiz?.share_url) return;
  await navigator.clipboard.writeText(activeQuiz.share_url);
  document.querySelector("#share-link-status").textContent = " Link copied";
});

checkAuthentication();

function showNotice(message, isError = false) {
  notice.textContent = message;
  notice.classList.remove("hidden", "error");
  if (isError) notice.classList.add("error");
}
function hideNotice() { notice.classList.add("hidden"); }

fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  if (!file) return;
  fileTitle.textContent = file.name;
  fileSubtitle.textContent = `${(file.size / 1024 / 1024).toFixed(2)} MB · Ready to process`;
  uploadZone.style.borderStyle = "solid";
});

["dragenter", "dragover"].forEach(eventName => uploadZone.addEventListener(eventName, e => {
  e.preventDefault(); uploadZone.classList.add("dragover");
}));
["dragleave", "drop"].forEach(eventName => uploadZone.addEventListener(eventName, e => {
  e.preventDefault(); uploadZone.classList.remove("dragover");
}));
uploadZone.addEventListener("drop", e => {
  const file = e.dataTransfer.files[0];
  if (file && file.name.toLowerCase().endsWith(".pdf")) {
    const dt = new DataTransfer(); dt.items.add(file); fileInput.files = dt.files;
    fileInput.dispatchEvent(new Event("change"));
  } else showNotice("Please drop a PDF file.", true);
});

uploadForm.addEventListener("submit", async e => {
  e.preventDefault();
  const file = fileInput.files[0];
  if (!file) return showNotice("Please choose an EVS PDF first.", true);
  hideNotice();
  generateBtn.disabled = true;
  generateBtn.querySelector("span").textContent = "Reading PDF and generating questions…";
  showNotice("Processing your PDF, retrieving relevant passages, and asking the AI to generate questions. The first run can take a little longer while the embedding model downloads.");
  try {
    const formData = new FormData(uploadForm);
    const response = await apiFetch("/api/generate", { method: "POST", body: formData });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Quiz generation failed.");
    activeQuiz = data;
    quizFinished = false;
    renderQuiz(data);
    startQuizTimer(data.questions.length);
    showNotice(`Quiz ready. Processed ${data.chunks_processed} text chunks and retrieved ${data.chunks_retrieved} relevant chunks from ${data.source_name}.`);
    quizSection.classList.remove("hidden");
    resultsSection.classList.add("hidden");
    quizSection.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    showNotice(err.message || "Something went wrong. Check the server terminal for details.", true);
  } finally {
    generateBtn.disabled = false;
    generateBtn.querySelector("span").textContent = "Generate my quiz";
  }
});

function renderQuiz(data) {
  document.querySelector("#share-card").classList.toggle("hidden", !data.qr_code);
  if (data.qr_code) document.querySelector("#quiz-qr").src = data.qr_code;
  document.querySelector("#quiz-meta").textContent = `${data.question_count} questions · ${data.difficulty} · ${data.topic}`;
  questionList.innerHTML = "";
  data.questions.forEach((q, index) => {
    const card = document.createElement("article");
    card.className = "question-card";
    const options = q.options.map((option, optionIndex) => `
      <label class="option"><input type="radio" name="q-${index}" value="${optionIndex}" required><span><b>${String.fromCharCode(65 + optionIndex)}.</b> ${escapeHtml(option)}</span></label>
    `).join("");
    card.innerHTML = `
      <div class="q-meta"><span>QUESTION ${String(index + 1).padStart(2, "0")}</span><span class="q-topic">${escapeHtml(q.topic || data.topic)}</span></div>
      <h3>${escapeHtml(q.question)}</h3>
      <div class="option-list">${options}</div>`;
    questionList.appendChild(card);
  });
  updateProgress();
  questionList.querySelectorAll("input").forEach(input => input.addEventListener("change", updateProgress));
}
function updateProgress() {
  if (!activeQuiz) return;
  const total = activeQuiz.questions.length;
  const answered = questionList.querySelectorAll("input:checked").length;
  progressFill.style.width = `${answered / total * 100}%`;
  progressLabel.textContent = `${answered} of ${total} answered`;
}
quizForm.addEventListener("submit", async e => {
  e.preventDefault();
  await submitQuiz(false);
});

async function submitQuiz(isTimeout) {
  if (!activeQuiz || quizFinished) return;
  const answers = activeQuiz.questions.map((_, i) => {
    const checked = document.querySelector(`input[name="q-${i}"]:checked`);
    return checked ? Number(checked.value) : -1;
  });
  if (!isTimeout && answers.some(x => x < 0)) {
    showNotice("Please answer every question before submitting.", true);
    const firstMissing = answers.findIndex(x => x < 0);
    questionList.children[firstMissing].scrollIntoView({ behavior: "smooth", block: "center" });
    return;
  }
  quizFinished = true;
  stopQuizTimer();
  const submitButton = quizForm.querySelector("button[type=submit]");
  submitButton.disabled = true;
  if (isTimeout) showNotice("Time is up! Your quiz is being submitted with unanswered questions marked incorrect.");
  try {
    const response = await apiFetch("/api/submit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: activeQuiz.session_id, answers })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Could not submit quiz.");
    renderResults(data);
    resultsSection.classList.remove("hidden");
    resultsSection.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    quizFinished = false;
    showNotice(err.message, true);
  } finally {
    submitButton.disabled = false;
  }
}

function startQuizTimer(questionCount) {
  stopQuizTimer();
  // 45 seconds per question: 5 questions = 3:45, 10 = 7:30, 15 = 11:15.
  timeRemaining = Math.max(1, Number(questionCount) || 1) * 45;
  updateTimerDisplay();
  const timerPill = document.querySelector("#timer-pill");
  timerPill.classList.remove("warning", "expired");
  timerInterval = window.setInterval(() => {
    if (quizFinished) { stopQuizTimer(); return; }
    timeRemaining -= 1;
    updateTimerDisplay();
    if (timeRemaining <= 60) timerPill.classList.add("warning");
    if (timeRemaining <= 0) {
      stopQuizTimer();
      timerPill.classList.remove("warning");
      timerPill.classList.add("expired");
      document.querySelector("#timer-label").textContent = "Time is up";
      submitQuiz(true);
    }
  }, 1000);
}
function updateTimerDisplay() {
  const safeSeconds = Math.max(0, timeRemaining);
  const minutes = Math.floor(safeSeconds / 60);
  const seconds = safeSeconds % 60;
  const label = document.querySelector("#timer-label");
  if (label) label.textContent = `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")} remaining`;
}
function stopQuizTimer() {
  if (timerInterval !== null) window.clearInterval(timerInterval);
  timerInterval = null;
}
function renderResults(data) {
  const message = data.percentage >= 80 ? "Excellent work!" : data.percentage >= 60 ? "Good progress!" : "Keep practising!";
  document.querySelector("#score-card").innerHTML = `
    <div class="score-circle">${data.percentage}%</div>
    <div class="score-copy"><h3>${message}</h3><p>Total questions: <b>${data.total}</b> · Correct: <b>${data.correct}</b> · Incorrect: <b>${data.incorrect}</b> · Score: <b>${data.percentage}%</b>. Review the explanations below to strengthen your understanding.</p></div>`;
  const stats = document.querySelector("#topic-stats");
  stats.innerHTML = data.topic_stats.map(s => `
    <div class="stat-row"><div class="stat-top"><span>${escapeHtml(s.topic)}</span><span>${s.correct}/${s.total} · ${s.accuracy}%</span></div>
    <div class="stat-track"><span style="width:${s.accuracy}%"></span></div></div>`).join("");
  const weak = document.querySelector("#weak-topics");
  weak.innerHTML = data.weak_topics.length
    ? data.weak_topics.map(t => `<div class="weak-item"><b>${escapeHtml(t.topic)}</b><span>${t.accuracy}% accuracy — revisit this topic and try another quiz.</span></div>`).join("")
    : `<div class="weak-item"><b>Great job — no missed answers!</b><span>Try a harder quiz to keep improving.</span></div>`;
  document.querySelector("#answer-review").innerHTML = data.review.map((r, i) => `
    <div class="review-item"><h4>${i + 1}. ${escapeHtml(r.question)}</h4>
    <p class="${r.correct ? "correct" : "wrong"}">${r.correct ? "✓ Correct" : `✕ Your answer: ${r.selected_index >= 0 ? escapeHtml(r.options[r.selected_index]) : "Not answered"}`}</p>
    <p><b>Correct answer:</b> ${escapeHtml(r.options[r.answer_index])}</p>
    <p><b>Why:</b> ${escapeHtml(r.explanation)}</p>
    ${r.evidence ? `<p><b>Source evidence:</b> ${escapeHtml(r.evidence)}</p>` : ""}</div>`).join("");
}
document.querySelector("#new-quiz-btn").addEventListener("click", () => {
  resultsSection.classList.add("hidden");
  quizSection.classList.add("hidden");
  uploadForm.reset();
  fileTitle.textContent = "Drop your EVS PDF here";
  fileSubtitle.textContent = "or click to browse your files";
  uploadZone.style.borderStyle = "dashed";
  activeQuiz = null;
  quizFinished = false;
  stopQuizTimer();
  document.querySelector("#timer-label").textContent = "08:00 remaining";
  document.querySelector("#timer-pill").classList.remove("warning", "expired");
  hideNotice();
  window.scrollTo({ top: 0, behavior: "smooth" });
});
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
  })[char]);
}

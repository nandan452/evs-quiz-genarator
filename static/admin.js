const ADMIN_API = (window.ECOQUIZ_API_URL || "").replace(/\/$/, "");
const ADMIN_TOKEN_KEY = "ecoquiz_admin_auth_token";
const loginPanel = document.querySelector("#admin-login-panel");
const dashboard = document.querySelector("#admin-dashboard");
const loginNotice = document.querySelector("#admin-login-notice");
const dashboardNotice = document.querySelector("#admin-dashboard-notice");
const logoutButton = document.querySelector("#admin-logout");
const rowsBody = document.querySelector("#admin-attempt-rows");
const searchInput = document.querySelector("#admin-search");
let attempts = [];

function adminToken() { return localStorage.getItem(ADMIN_TOKEN_KEY); }
function showNotice(element, message, error = false) {
  element.textContent = message;
  element.classList.remove("hidden", "error");
  if (error) element.classList.add("error");
}
function hideNotice(element) { element.classList.add("hidden"); }
function showDashboard(isLoggedIn) {
  loginPanel.classList.toggle("hidden", isLoggedIn);
  dashboard.classList.toggle("hidden", !isLoggedIn);
  logoutButton.classList.toggle("hidden", !isLoggedIn);
}
async function adminFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (adminToken()) headers.set("Authorization", `Bearer ${adminToken()}`);
  return fetch(`${ADMIN_API}${path}`, { ...options, headers });
}
async function loadPerformance() {
  hideNotice(dashboardNotice);
  rowsBody.innerHTML = '<tr><td colspan="6" class="admin-empty">Loading performance data…</td></tr>';
  try {
    const response = await adminFetch("/api/admin/performance?limit=500");
    const data = await response.json();
    if (response.status === 401 || response.status === 403) throw Object.assign(new Error(data.detail || "Please sign in again."), { auth: true });
    if (!response.ok) throw new Error(data.detail || "Could not load student performance.");
    attempts = Array.isArray(data.attempts) ? data.attempts : [];
    document.querySelector("#admin-student-count").textContent = data.summary.students ?? 0;
    document.querySelector("#admin-attempt-count").textContent = data.summary.attempts ?? 0;
    document.querySelector("#admin-average-score").textContent = `${data.summary.average_percentage ?? 0}%`;
    renderAttempts();
  } catch (error) {
    if (error.auth) {
      localStorage.removeItem(ADMIN_TOKEN_KEY);
      showDashboard(false);
      showNotice(loginNotice, error.message, true);
      return;
    }
    rowsBody.innerHTML = '<tr><td colspan="6" class="admin-empty">Performance data could not be loaded.</td></tr>';
    showNotice(dashboardNotice, error.message, true);
  }
}
function renderAttempts() {
  const query = searchInput.value.trim().toLowerCase();
  const filtered = attempts.filter(row => [row.student_name, row.student_email, row.topic, row.source_name]
    .some(value => String(value || "").toLowerCase().includes(query)));
  document.querySelector("#admin-row-count").textContent = `Showing ${filtered.length} of ${attempts.length} recent attempts`;
  rowsBody.replaceChildren();
  if (!filtered.length) {
    const tr = document.createElement("tr");
    const td = document.createElement("td"); td.colSpan = 6; td.className = "admin-empty";
    td.textContent = attempts.length ? "No attempts match your search." : "No completed quiz attempts have been saved yet.";
    tr.append(td); rowsBody.append(tr); return;
  }
  for (const row of filtered) {
    const tr = document.createElement("tr");
    const student = document.createElement("td");
    const name = document.createElement("strong"); name.textContent = row.student_name || "Student";
    const email = document.createElement("small"); email.textContent = row.student_email || "";
    student.append(name, email);
    const quiz = document.createElement("td");
    const topic = document.createElement("strong"); topic.textContent = row.topic || "Environmental Science";
    const source = document.createElement("small"); source.textContent = row.source_name || "PDF quiz";
    quiz.append(topic, source);
    const difficulty = document.createElement("td"); difficulty.textContent = row.difficulty || "—";
    const score = document.createElement("td");
    const scoreText = document.createElement("strong"); scoreText.textContent = `${row.score}/${row.total} (${row.percentage}%)`;
    score.append(scoreText);
    const incorrect = document.createElement("td"); incorrect.textContent = row.incorrect ?? "—";
    const completed = document.createElement("td"); completed.textContent = formatDate(row.created_at);
    tr.append(student, quiz, difficulty, score, incorrect, completed); rowsBody.append(tr);
  }
}
function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}
function csvCell(value) {
  let text = String(value ?? "");
  if (/^[\s]*[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replaceAll('"', '""')}"`;
}
function exportCsv() {
  const headers = ["Student", "Email", "Topic", "Source PDF", "Difficulty", "Correct", "Total", "Incorrect", "Percentage", "Completed at"];
  const lines = [headers, ...attempts.map(row => [row.student_name, row.student_email, row.topic, row.source_name, row.difficulty, row.score, row.total, row.incorrect, `${row.percentage}%`, row.created_at])]
    .map(line => line.map(csvCell).join(","));
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([`\uFEFF${lines.join("\r\n")}`], { type: "text/csv;charset=utf-8" }));
  link.download = "ecoquiz-student-performance.csv"; link.click(); URL.revokeObjectURL(link.href);
}

document.querySelector("#admin-login-form").addEventListener("submit", async event => {
  event.preventDefault(); hideNotice(loginNotice);
  const button = document.querySelector("#admin-login-submit"); button.disabled = true;
  try {
    const response = await fetch(`${ADMIN_API}/api/admin/login`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: document.querySelector("#admin-email").value, password: document.querySelector("#admin-password").value })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Admin sign in failed.");
    localStorage.setItem(ADMIN_TOKEN_KEY, data.token);
    document.querySelector("#admin-password").value = "";
    showDashboard(true); await loadPerformance();
  } catch (error) { showNotice(loginNotice, error.message, true); }
  finally { button.disabled = false; }
});
logoutButton.addEventListener("click", () => { localStorage.removeItem(ADMIN_TOKEN_KEY); attempts = []; showDashboard(false); });
document.querySelector("#admin-refresh").addEventListener("click", loadPerformance);
document.querySelector("#admin-export").addEventListener("click", exportCsv);
searchInput.addEventListener("input", renderAttempts);

if (adminToken()) { showDashboard(true); loadPerformance(); }
else showDashboard(false);

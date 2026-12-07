const fs = require("node:fs");
const path = require("node:path");

const output = path.join(__dirname, "dist");
fs.rmSync(output, { recursive: true, force: true });
fs.mkdirSync(output, { recursive: true });
for (const entry of fs.readdirSync(path.join(__dirname, "static"), { withFileTypes: true })) {
  if (entry.isFile()) fs.copyFileSync(path.join(__dirname, "static", entry.name), path.join(output, entry.name));
}
const indexPath = path.join(output, "index.html");
const indexHtml = fs.readFileSync(indexPath, "utf8")
  .replace('href="/static/style.css"', 'href="/style.css"')
  .replace('src="/static/app.js"', 'src="/app.js"');
fs.writeFileSync(indexPath, indexHtml);
const apiUrl = process.env.ECOQUIZ_API_URL || "";
if (apiUrl && !/^https:\/\//i.test(apiUrl)) throw new Error("ECOQUIZ_API_URL must use HTTPS in production.");
fs.writeFileSync(path.join(output, "config.js"), `window.ECOQUIZ_API_URL = ${JSON.stringify(apiUrl.replace(/\/$/, ""))};\n`);

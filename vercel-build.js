const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");

const output = path.join(__dirname, "dist");
fs.rmSync(output, { recursive: true, force: true });
fs.mkdirSync(output, { recursive: true });
for (const entry of fs.readdirSync(path.join(__dirname, "static"), { withFileTypes: true })) {
  if (entry.isFile()) fs.copyFileSync(path.join(__dirname, "static", entry.name), path.join(output, entry.name));
}
const indexPath = path.join(output, "index.html");
const cssPath = path.join(output, "style.css");
const cssHash = crypto.createHash("sha256").update(fs.readFileSync(cssPath)).digest("hex").slice(0, 12);
for (const entry of fs.readdirSync(output, { withFileTypes: true })) {
  if (!entry.isFile() || !entry.name.endsWith(".html")) continue;
  const htmlPath = path.join(output, entry.name);
  const html = fs.readFileSync(htmlPath, "utf8")
    .replace(/href="\/static\/style\.css"/g, `href="/style.css?v=${cssHash}"`)
    .replace(/src="\/static\/([^\"]+)"/g, 'src="/$1"');
  fs.writeFileSync(htmlPath, html);
}
const apiUrl = process.env.ECOQUIZ_API_URL || "";
if (apiUrl && !/^https:\/\//i.test(apiUrl)) throw new Error("ECOQUIZ_API_URL must use HTTPS in production.");
fs.writeFileSync(path.join(output, "config.js"), `window.ECOQUIZ_API_URL = ${JSON.stringify(apiUrl.replace(/\/$/, ""))};\n`);

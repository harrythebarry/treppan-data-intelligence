// Look at the app's pages in a headless Chrome as one person: a screenshot, the page's text, and every console
// error, page error and failed request.
//
//   PATH=/opt/homebrew/bin:$PATH node harness/scripts/look.mjs <person> <output folder> /data/ /data/boards ...
//
// Needs the engine, devbrain and the web app running. BASE (default http://localhost:5195), W (width, default 1440;
// use 390 for a phone) and THEME (light or dark) are environment variables. Write screenshots to a temporary folder,
// not the repo.
import { existsSync, mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const here = fileURLToPath(new URL("../../web/package.json", import.meta.url));
const brain = fileURLToPath(new URL("../../../frontend/package.json", import.meta.url));
const local = fileURLToPath(new URL("../../web/node_modules/@playwright/test", import.meta.url));
const { chromium } = createRequire(existsSync(local) ? here : brain)("@playwright/test");
const [,, person, out, ...paths] = process.argv;
if (!person || !out || !paths.length) { console.error("look.mjs <person> <output folder> <path> ..."); process.exit(2); }
mkdirSync(out, { recursive: true });
const base = process.env.BASE || "http://localhost:5195";
const browser = await chromium.launch({ channel: "chrome", headless: true });
const ctx = await browser.newContext({ viewport: { width: Number(process.env.W || 1440), height: 900 }, colorScheme: process.env.SCHEME || "light" });
const page = await ctx.newPage();
if (process.env.THEME) await page.addInitScript(t => { try { localStorage.setItem("di-theme", t); } catch {} }, process.env.THEME);
const problems = [];
page.on("console", m => { if (m.type() === "error") problems.push("console: " + m.text().slice(0, 220)); });
page.on("pageerror", e => problems.push("pageerror: " + String(e).slice(0, 220)));
page.on("response", r => { if (r.status() >= 400) problems.push(`${r.status()} ${new URL(r.url()).pathname}`); });
const signed = await ctx.request.post(base + "/brain/dev/sign-in", { data: { person } });
console.log("sign-in", person, signed.status());
for (const path of paths) {
  problems.length = 0;
  await page.goto(base + path, { waitUntil: "load", timeout: 45000 }).then(() => page.waitForLoadState("networkidle", { timeout: 6000 }).catch(() => {})).catch(e => problems.push("goto: " + String(e).slice(0, 120)));
  await page.waitForTimeout(1500);
  const name = `${out}/${person}-${process.env.W || ""}${process.env.THEME || ""}${path.replace(/[^a-z0-9]+/gi, "_")}.png`;
  await page.screenshot({ path: name, fullPage: true });
  const text = (await page.locator("main, #root").first().innerText().catch(() => "")).replace(/\s+/g, " ").slice(0, 260);
  console.log(`\n== ${path}\n${text}\n${[...new Set(problems)].slice(0, 8).map(p => "  ! " + p).join("\n")}`);
}
await browser.close();

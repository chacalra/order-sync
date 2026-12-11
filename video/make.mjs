// Makes demo.mp4 by using the real program, like a person would.
//
//   docker compose down -v && docker compose up --build -d
//   cd video && pnpm install && node make.mjs
//
// With a real Google Sheet: fill in GOOGLE_SHEET_ID in .env (and the key file),
// empty the sheet, share it as "anyone with the link can view", and run
//   SHEET_URL="https://docs.google.com/spreadsheets/d/..." node make.mjs
import { execSync, spawn } from "node:child_process";
import { once } from "node:events";
import { chromium } from "playwright-core";

const FPS = 30, STORE = "http://localhost:8102", STATUS = "http://localhost:8101", STAGE = `${STORE}/stage`;
const SHEET = process.env.SHEET_URL || `${STORE}/sheet`, REAL_SHEET = Boolean(process.env.SHEET_URL);
const here = new URL("./", import.meta.url);

// The stage shows two local pages, on different ports, in frames.
const browser = await chromium.launch({ args: ["--disable-features=LocalNetworkAccessChecks"] });
const context = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1.5, locale: "en-US" });
const page = await context.newPage();
const sheetPage = await (await browser.newContext({ viewport: { width: 1058, height: 506 }, deviceScaleFactor: 2, locale: "en-US" })).newPage();
await page.route(STAGE, (r) => r.fulfill({ path: new URL("stage.html", here).pathname, contentType: "text/html" }));

const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", FPS, "-c:v", "mjpeg", "-i", "-",
  // A silent sound track: some players and sites refuse a video without one.
  "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest", "-c:a", "aac", "-b:a", "64k",
  "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
  new URL("demo.mp4", here).pathname].map(String), { stdio: ["pipe", "inherit", "inherit"] });
const finished = once(ff, "exit");

// --- What a person does

const sleep = (s) => new Promise((r) => setTimeout(r, s * 1000));
const ease = (x) => (x < 0.5 ? 4 * x ** 3 : 1 - (2 - 2 * x) ** 3 / 2);
let mouse = { x: 900, y: 500 };

async function hold(seconds) { // the same picture for a while
  const jpeg = await page.screenshot({ type: "jpeg", quality: 95 });
  for (let i = 0; i < Math.max(1, Math.round(seconds * FPS)); i++) if (!ff.stdin.write(jpeg)) await once(ff.stdin, "drain");
}
async function during(seconds, step) { // a movement: step(0) ... step(1)
  const n = Math.round(seconds * FPS);
  for (let i = 1; i <= n; i++) { await step(i / n); await hold(0); }
}
const cursor = (scale = 1) => page.evaluate(([x, y, s]) => { document.querySelector("#cursor").style.transform = `translate(${x - 4}px, ${y - 3}px) scale(${s})`; }, [mouse.x, mouse.y, scale]);
async function moveTo(target, seconds = 0.8) {
  const box = await target.boundingBox(), from = { ...mouse }, to = { x: box.x + box.width * 0.55, y: box.y + box.height * 0.55 };
  await during(seconds, async (p) => {
    mouse = { x: from.x + (to.x - from.x) * ease(p), y: from.y + (to.y - from.y) * ease(p) };
    await page.mouse.move(mouse.x, mouse.y);
    await cursor();
  });
}
async function click(target, seconds) {
  await moveTo(target, seconds);
  await cursor(0.8); await hold(0.12);
  await page.mouse.down(); await page.mouse.up(); await sleep(0.7);
  await cursor(); await hold(0.1);
}
async function type(text) { for (const c of text) { await page.keyboard.type(c); await hold(0.055); } }
async function caption(text) {
  const set = (t, o) => page.evaluate(([t, o]) => { const e = document.querySelector("#caption"); e.textContent = t; e.style.opacity = o; }, [t, o]);
  await during(0.25, (p) => set(text, p));
}
const tab = (name) => page.locator(`.tab[data-pane=${name}]`);
const pane = (name) => page.frameLocator(`iframe#${name}`);
async function reload(name, url) {
  await page.evaluate(([n, u]) => new Promise((done) => { const f = document.querySelector("#" + n); f.onload = done; f.src = u; }), [name, url]);
  await sleep(0.2);
}
async function photographSheet() {
  const data = (await sheetPage.screenshot()).toString("base64");
  await page.evaluate((d) => { const i = document.querySelector("#sheet"); i.src = "data:image/png;base64," + d; return i.decode(); }, data);
}

// --- What happens behind the scenes

const control = (name) => fetch(`${STORE}/controls/${name}`, { method: "POST", redirect: "manual" });
async function sheetDown(down) {
  if (!REAL_SHEET) return control("power");
  // Our program stops finding Google, and only our program.
  execSync(`docker compose exec -T -u root connector sh -c '${down
    ? 'cp /etc/hosts /tmp/hosts; echo "127.0.0.1 sheets.googleapis.com" >> /etc/hosts' : "cat /tmp/hosts > /etc/hosts"}'`, { cwd: new URL("..", here).pathname });
}
async function delivered(total) { // waits until that many are in the sheet
  for (let i = 0; i < 240; i++, await sleep(0.5)) {
    const n = (await (await fetch(STATUS)).text()).match(/<b>(\d+)<\/b>Delivered/);
    if (n && Number(n[1]) >= total) break;
    if (i === 239) throw new Error(`only ${n?.[1]} of ${total} orders arrived`);
  }
  if (REAL_SHEET) { await sleep(3); await sheetPage.reload(); await sleep(5); }
  else await sleep(1.5); // the page refreshes itself
}

// --- The film

const BEFORE = 5; // orders that are already there when the demo starts
await delivered(BEFORE);
await sheetPage.goto(SHEET);
await page.goto(STAGE);
await reload("store", STORE); await reload("status", STATUS); await photographSheet();
await cursor();

await page.evaluate(() => { document.querySelector("#caption").textContent = "Store orders, straight into your sales sheet"; });
await hold(3);
const shop = page.frames().find((f) => f.url().startsWith(STORE) && f.parentFrame());
const scroll = await shop.evaluate(() => document.querySelector("#shop").getBoundingClientRect().top - 24);
await during(1.3, (p) => shop.evaluate((y) => scrollTo({ top: y, behavior: "instant" }), scroll * ease(p)));
await caption("A customer buys something");
await click(pane("store").locator("#teapot button"), 1);
await hold(0.5);
await click(pane("store").locator("[name=name]"), 0.8); await type("Nora Quinn");
await click(pane("store").locator("[name=email]"), 0.4); await type("nora@mail.example");
await click(pane("store").locator("#buy"), 0.6);
await hold(1.6);

await delivered(BEFORE + 1); await photographSheet();
await caption("Seconds later, it's in your sheet");
await click(tab("sheet"));
await hold(3.2);

await sheetDown(true); await sleep(2);
if (!REAL_SHEET) await photographSheet();
await caption("And if the sheet stops responding?");
await hold(2.6);

await reload("status", STATUS);
await click(tab("status"));
await caption("New orders wait in line");
await hold(0.6);
for (let i = 0; i < 3; i++) { await control("order"); await sleep(1.2); await reload("status", STATUS); await hold(i === 2 ? 2.6 : 1.3); }

await sheetDown(false); await delivered(BEFORE + 4); await reload("status", STATUS);
await caption("It's back: all three arrive, once each");
await hold(2.2);
await photographSheet();
await click(tab("sheet"));
await hold(4);

await page.evaluate(() => { document.querySelector("#end").style.display = "flex"; });
await during(0.4, (p) => page.evaluate((o) => { document.querySelector("#end").style.opacity = o; }, p));
await hold(6);

ff.stdin.end();
const [code] = await finished;
if (code) process.exitCode = code;
await browser.close();

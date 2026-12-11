// Uses the running demo like a person would and takes pictures of its pages.
//   docker compose down -v && docker compose up --build -d && node video/record.mjs
import { mkdirSync, writeFileSync } from "node:fs";
import { chromium } from "playwright-core";

const DEMO = "http://localhost:8102", STATUS = "http://localhost:8101/";
const here = new URL("./", import.meta.url);
mkdirSync(new URL("shots/", here), { recursive: true });

const browser = await chromium.launch();
const context = await browser.newContext({ deviceScaleFactor: 2, locale: "en-US", timezoneId: "UTC", viewport: { width: 560, height: 252 } });
const open = async (url) => { const p = await context.newPage(); await p.goto(url); return p; };
const pages = { store: await open(`${DEMO}/store`), status: await open(STATUS), sheet: await open(`${DEMO}/sheet`) };
await pages.sheet.setViewportSize({ width: 560, height: 312 });

const shots = {}; // name -> picture, and where the rows and buttons are in it
async function shoot(page, name, scroll = 0) {
  const p = pages[page];
  await p.reload();
  await p.mouse.move(1, 1);
  await p.evaluate((y) => scrollTo(0, y), scroll);
  await p.screenshot({ path: new URL(`shots/${name}.png`, here).pathname });
  shots[name] = await p.evaluate(() => {
    const box = (e) => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; };
    return {
      rows: [...document.querySelectorAll("td:first-child")].map((e) => [e.textContent, box(e.parentElement)]),
      buttons: Object.fromEntries([...document.querySelectorAll("button[id]")].map((e) => [e.id, box(e)])),
    };
  });
}
const click = async (page, id) => { await pages[page].click(`#${id}`); await pages[page].waitForLoadState(); };
const rows = () => pages.sheet.evaluate(async () => ((await (await fetch("/sheet")).text()).match(/<td>#/g) || []).length);
const until = async (n) => { for (let i = 0; i < 1200 && (await rows()) < n; i++) await new Promise((r) => setTimeout(r, 50)); if ((await rows()) < n) throw new Error("the order did not arrive"); };

await click("store", "order"); await until(1);
await shoot("store", "store-0"); await shoot("sheet", "sheet-1"); 

await click("store", "order"); await until(2);
await shoot("sheet", "sheet-2"); await shoot("status", "status-2");

await click("sheet", "power");
await shoot("sheet", "sheet-off");
for (const n of [1, 2, 3]) {
  await click("store", "order");
  await new Promise((r) => setTimeout(r, 1200));
  await shoot("status", `status-wait-${n}`);
}

await click("sheet", "power");
await until(5);
await shoot("sheet", "sheet-5"); await shoot("status", "status-5");

await shoot("store", "store-repeat-0", 172);
await click("store", "repeat");
await new Promise((r) => setTimeout(r, 2000));
await shoot("store", "store-repeat-1", 172);
if ((await rows()) !== 5) throw new Error("there should be five orders");

writeFileSync(new URL("shots.json", here), JSON.stringify(shots, null, 1));
await browser.close();

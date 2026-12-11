// Renders index.html to demo.mp4 (1920×1080).
//   node render.mjs                 the whole video
//   node render.mjs 3 12.4 45       just those seconds, as images in frames/
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdirSync, readFileSync } from "node:fs";
import { chromium } from "playwright-core";

const FPS = 30;
const here = new URL("./", import.meta.url);
const stills = process.argv.slice(2).map(Number);

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1.5 });
await page.goto(new URL("index.html", here).href);
await page.evaluate(() => document.fonts.ready);
const seconds = await page.evaluate((d) => window.ready(d), JSON.parse(readFileSync(new URL("shots.json", here))));

if (stills.length) {
  mkdirSync(new URL("frames/", here), { recursive: true });
  for (const t of stills) {
    await page.evaluate((x) => draw(x), t);
    await page.screenshot({ path: new URL(`frames/${t}.png`, here).pathname });
  }
} else {
  const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", FPS, "-c:v", "mjpeg", "-i", "-",
    // A silent sound track: some players and sites refuse a video without one.
    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest", "-c:a", "aac", "-b:a", "64k",
    "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
    new URL("demo.mp4", here).pathname].map(String), { stdio: ["pipe", "inherit", "inherit"] });
  const exit = once(ff, "exit");
  for (let i = 0; i < seconds * FPS; i++) {
    await page.evaluate((x) => draw(x), i / FPS);
    const jpeg = await page.screenshot({ type: "jpeg", quality: 95 });
    if (!ff.stdin.write(jpeg)) await once(ff.stdin, "drain");
  }
  ff.stdin.end();
  const [code] = await exit;
  if (code) process.exitCode = code;
}
await browser.close();

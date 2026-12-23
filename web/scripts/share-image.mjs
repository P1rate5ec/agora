// Builds public/share/agora-1200x630.png, the picture a shared link shows, from the brand files only: the logo
// (infra/branding/logo/agora-mark-dusk.svg), JetBrains Mono and the Dusk colours (infra/branding/tokens.json). Flat, so the
// file stays small enough for every preview service. Words: the name and the landing page's own lead sentence
// (src/components/waitlist/wording.ts), nothing else.
//   NODE_PATH=<dir with playwright> AGORA_SMOKE_CHROMIUM=<chromium> node scripts/share-image.mjs
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const { chromium } = createRequire(import.meta.url)("playwright");
const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const brand = resolve(web, "../infra/branding");
const lead = /lead: "([^"]+)"/.exec(readFileSync(`${web}/src/components/waitlist/wording.ts`, "utf8"))[1];
const font = (w) => `@font-face{font-family:JBM;font-weight:${w};src:url(data:font/woff2;base64,${readFileSync(`${brand}/fonts/jetbrains-mono-latin-${w}-normal.woff2`).toString("base64")})}`;
const mark = readFileSync(`${brand}/logo/agora-mark-dusk.svg`, "utf8").replace(/<\?xml[^>]*>/, "");
const html = `<!doctype html><meta charset="utf-8"><style>${font(400)}${font(700)}
*{box-sizing:border-box;margin:0}
body{width:1200px;height:630px;background:#15111e;color:#ebe4f7;font-family:JBM;display:flex;align-items:center;gap:76px;padding:0 96px}
.m svg{display:block;height:300px;width:auto}
h1{font-size:128px;line-height:1;font-weight:700;letter-spacing:-.05em}
p{margin-top:34px;font-size:33px;line-height:1.42;color:#a99cc6;max-width:22em;text-wrap:balance}
</style><div class="m">${mark}</div><div><h1>Agora</h1><p>${lead}</p></div>`;
const browser = await chromium.launch({ executablePath: process.env.AGORA_SMOKE_CHROMIUM || undefined, args: ["--no-sandbox"] });
const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
await page.setContent(html);
await page.evaluate(() => document.fonts.ready);
await page.screenshot({ path: `${web}/public/share/agora-1200x630.png` });
await browser.close();

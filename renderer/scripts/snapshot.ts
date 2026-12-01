/**
 * Renders a TSX file to a PNG, e.g. to create sample or benchmark screenshots.
 * Usage: npm run snapshot -- <file.tsx> <width> <height> [out.png]
 */
import { readFileSync, writeFileSync } from "node:fs";
import { bundle } from "../src/bundle.js";
import { buildHtml } from "../src/html.js";
import { closeBrowser, screenshot } from "../src/screenshot.js";

const [file, width, height, out] = process.argv.slice(2);
if (!file || !width || !height) {
  console.error("Usage: npm run snapshot -- <file.tsx> <width> <height> [out.png]");
  process.exit(1);
}

const result = await bundle({ "App.tsx": readFileSync(file, "utf8") });
if (!result.ok) {
  console.error(result.errors);
  process.exit(1);
}
const shot = await screenshot(buildHtml(result.js), { width: Number(width), height: Number(height) });
await closeBrowser();
if (shot.consoleErrors.length) console.warn("Console errors:", shot.consoleErrors);

const target = out ?? file.replace(/\.(tsx|jsx)$/, ".png");
writeFileSync(target, shot.png);
console.log(`Wrote ${target} (${width}×${height}, ${shot.renderMs} ms)`);

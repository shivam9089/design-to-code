import { readFileSync, writeFileSync } from "node:fs";
import { diffImages } from "../src/diff.js";

// Usage: npm run diff -- original.png render.png [heatmap-out.png]
const [original, render, out] = process.argv.slice(2);
if (!original || !render) {
  console.error("Usage: npm run diff -- original.png render.png [heatmap-out.png]");
  process.exit(1);
}
const result = await diffImages(readFileSync(original), readFileSync(render));
if (out) writeFileSync(out, Buffer.from(result.heatmap_png_b64, "base64"));
const { heatmap_png_b64: _heatmap, ...summary } = result;
console.log(JSON.stringify(summary, null, 2));

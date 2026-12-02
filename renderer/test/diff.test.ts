import sharp from "sharp";
import { afterAll, describe, expect, it } from "vitest";
import { diffImages } from "../src/diff.js";
import { buildServer } from "../src/server.js";

/** A white canvas with optional solid rectangles. */
async function png(
  width: number,
  height: number,
  rects: Array<{ x: number; y: number; w: number; h: number; color: string }> = [],
): Promise<Buffer> {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">
    <rect width="100%" height="100%" fill="#fff"/>
    ${rects.map((r) => `<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="${r.color}"/>`).join("")}
  </svg>`;
  return sharp(Buffer.from(svg)).png().toBuffer();
}

describe("diffImages", () => {
  it("scores identical images as a perfect match", async () => {
    const img = await png(640, 400, [{ x: 40, y: 40, w: 200, h: 100, color: "#1e293b" }]);
    const result = await diffImages(img, img);
    expect(result.pixel_score).toBe(1);
    expect(result.ssim).toBeCloseTo(1, 4);
    expect(result.regions).toEqual([]);
    expect(result.size_mismatch).toBeNull();
  });

  it("finds the region that differs", async () => {
    const original = await png(640, 400, [{ x: 40, y: 40, w: 120, h: 80, color: "#1e293b" }]);
    const render = await png(640, 400, [{ x: 440, y: 260, w: 120, h: 80, color: "#1e293b" }]);
    const result = await diffImages(original, render);

    expect(result.pixel_score).toBeLessThan(0.96);
    expect(result.ssim).toBeLessThan(0.95);
    expect(result.regions.length).toBeGreaterThanOrEqual(2);
    const covers = (x: number, y: number) =>
      result.regions.some((r) => x >= r.x && x < r.x + r.width && y >= r.y && y < r.y + r.height);
    expect(covers(100, 80)).toBe(true); // box missing from the render
    expect(covers(500, 300)).toBe(true); // box added in the render
    expect(covers(320, 380)).toBe(false); // untouched area
  });

  it("fits a render of another size to the original and reports it", async () => {
    const original = await png(400, 300);
    const render = await png(800, 700); // 2x width; after scaling it is taller, so cropped
    const result = await diffImages(original, render);
    expect(result.width).toBe(400);
    expect(result.height).toBe(300);
    expect(result.size_mismatch).toEqual({ original: [400, 300], render: [800, 700] });
    expect(result.pixel_score).toBe(1);
  });

  it("returns a heatmap the size of the original", async () => {
    const result = await diffImages(await png(320, 240), await png(320, 240));
    const meta = await sharp(Buffer.from(result.heatmap_png_b64, "base64")).metadata();
    expect([meta.width, meta.height]).toEqual([320, 240]);
  });
});

describe("POST /diff", () => {
  const app = buildServer();
  afterAll(() => app.close());

  it("returns scores and a heatmap", async () => {
    const img = (await png(320, 240)).toString("base64");
    const res = await app.inject({
      method: "POST",
      url: "/diff",
      payload: { original_png_b64: img, render_png_b64: img },
    });
    expect(res.statusCode).toBe(200);
    expect(res.json()).toMatchObject({ pixel_score: 1, regions: [] });
  });

  it("rejects images it cannot decode", async () => {
    const res = await app.inject({
      method: "POST",
      url: "/diff",
      payload: { original_png_b64: "bm90IGFuIGltYWdl", render_png_b64: "bm90IGFuIGltYWdl" },
    });
    expect(res.statusCode).toBe(422);
  });
});

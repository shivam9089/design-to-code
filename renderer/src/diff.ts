import pixelmatch from "pixelmatch";
import sharp from "sharp";

/**
 * Visual diff between the original screenshot and a render.
 *
 * - pixel_score: share of pixels that match (pixelmatch, anti-aliasing ignored).
 * - ssim: perceptual similarity (Gaussian SSIM on downscaled grayscale, which tolerates
 *   sub-pixel text differences that raw pixel matching punishes).
 * - regions: the worst areas, found on a grid and merged into boxes. The agent's critique
 *   and patch steps (Phase 3) focus on these.
 * - heatmap: the original, faded, with differing pixels in red (render darker) or blue
 *   (render lighter).
 */

export type DiffRegion = {
  x: number;
  y: number;
  width: number;
  height: number;
  pixel_mismatch: number; // 0..1, share of differing pixels in the region
  ssim: number; // 0..1, mean SSIM in the region
  severity: "high" | "medium" | "low";
};

export type DiffResult = {
  width: number;
  height: number;
  pixel_score: number;
  ssim: number;
  diff_pixels: number;
  heatmap_png_b64: string;
  regions: DiffRegion[];
  /** Set when the render had to be resized or cropped to match the original. */
  size_mismatch: { original: [number, number]; render: [number, number] } | null;
  timings: { diff_ms: number };
};

type Raw = { data: Buffer; width: number; height: number };

const DIFF_COLOR: [number, number, number] = [239, 68, 68]; // render darker than original
const DIFF_COLOR_ALT: [number, number, number] = [59, 130, 246]; // render lighter
const GRID_COLUMNS = 16;
const SSIM_MAX_WIDTH = 640;
const REGION_THRESHOLD = 0.1; // cell "badness" above which a cell is flagged
const MAX_REGIONS = 8;
const MAX_SPAN = 3; // a region spans at most 3x3 grid cells (~240 px at 1280 wide)

async function decode(png: Buffer): Promise<Raw> {
  const { data, info } = await sharp(png)
    .flatten({ background: "#ffffff" })
    .ensureAlpha()
    .raw()
    .toBuffer({ resolveWithObject: true });
  return { data, width: info.width, height: info.height };
}

/** Scales the render to the original's width, then crops or pads (white) to its height. */
async function fitTo(png: Buffer, width: number, height: number): Promise<Raw> {
  let img = sharp(png).flatten({ background: "#ffffff" });
  const meta = await sharp(png).metadata();
  let h = meta.height ?? height;
  if (meta.width !== width) {
    const resized = await img.resize({ width }).png().toBuffer({ resolveWithObject: true });
    img = sharp(resized.data);
    h = resized.info.height;
  }
  if (h > height) img = img.extract({ left: 0, top: 0, width, height });
  else if (h < height)
    img = img.extend({ bottom: height - h, background: { r: 255, g: 255, b: 255 } });
  const { data, info } = await img
    .ensureAlpha()
    .raw()
    .toBuffer({ resolveWithObject: true });
  return { data, width: info.width, height: info.height };
}

async function grayscale(rgba: Raw, width: number): Promise<{ data: Float32Array; width: number; height: number }> {
  const { data, info } = await sharp(rgba.data, {
    raw: { width: rgba.width, height: rgba.height, channels: 4 },
  })
    .resize({ width })
    .grayscale()
    .raw()
    .toBuffer({ resolveWithObject: true });
  const out = new Float32Array(info.width * info.height);
  for (let i = 0; i < out.length; i++) out[i] = data[i * info.channels];
  return { data: out, width: info.width, height: info.height };
}

function gaussianKernel(sigma = 1.5, radius = 5): Float32Array {
  const k = new Float32Array(radius * 2 + 1);
  let sum = 0;
  for (let i = -radius; i <= radius; i++) {
    k[i + radius] = Math.exp(-(i * i) / (2 * sigma * sigma));
    sum += k[i + radius];
  }
  return k.map((v) => v / sum);
}

/** Separable Gaussian blur with clamped edges. */
function blur(src: Float32Array, w: number, h: number, k: Float32Array): Float32Array {
  const r = (k.length - 1) / 2;
  const tmp = new Float32Array(src.length);
  const out = new Float32Array(src.length);
  for (let y = 0; y < h; y++) {
    const row = y * w;
    for (let x = 0; x < w; x++) {
      let s = 0;
      for (let i = -r; i <= r; i++) s += src[row + Math.min(w - 1, Math.max(0, x + i))] * k[i + r];
      tmp[row + x] = s;
    }
  }
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let s = 0;
      for (let i = -r; i <= r; i++) s += tmp[Math.min(h - 1, Math.max(0, y + i)) * w + x] * k[i + r];
      out[y * w + x] = s;
    }
  }
  return out;
}

/** Per-pixel SSIM map (Wang et al. 2004, Gaussian window, 8-bit constants). */
export function ssimMap(a: Float32Array, b: Float32Array, w: number, h: number): Float32Array {
  const k = gaussianKernel();
  const C1 = (0.01 * 255) ** 2;
  const C2 = (0.03 * 255) ** 2;
  const n = a.length;
  const aa = new Float32Array(n);
  const bb = new Float32Array(n);
  const ab = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    aa[i] = a[i] * a[i];
    bb[i] = b[i] * b[i];
    ab[i] = a[i] * b[i];
  }
  const muA = blur(a, w, h, k);
  const muB = blur(b, w, h, k);
  const sAA = blur(aa, w, h, k);
  const sBB = blur(bb, w, h, k);
  const sAB = blur(ab, w, h, k);
  const map = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const ma = muA[i];
    const mb = muB[i];
    const va = sAA[i] - ma * ma;
    const vb = sBB[i] - mb * mb;
    const cov = sAB[i] - ma * mb;
    map[i] = ((2 * ma * mb + C1) * (2 * cov + C2)) / ((ma * ma + mb * mb + C1) * (va + vb + C2));
  }
  return map;
}

type Cell = { col: number; row: number; mismatch: number; ssim: number; badness: number };

function severity(badness: number): DiffRegion["severity"] {
  if (badness >= 0.35) return "high";
  if (badness >= 0.2) return "medium";
  return "low";
}

/**
 * Flags bad grid cells and groups touching ones into boxes, worst first. Each box is
 * seeded at the worst remaining cell and may span at most MAX_SPAN cells per axis, so a
 * page that differs everywhere still yields several focused regions instead of one.
 */
function findRegions(
  cells: Cell[][],
  cellSize: number,
  width: number,
  height: number,
): DiffRegion[] {
  const rows = cells.length;
  const cols = cells[0]?.length ?? 0;
  const taken = new Set<string>();
  const seeds = cells
    .flat()
    .filter((c) => c.badness >= REGION_THRESHOLD)
    .sort((a, b) => b.badness - a.badness);
  const regions: Array<DiffRegion & { impact: number }> = [];

  for (const seed of seeds) {
    if (taken.has(`${seed.row},${seed.col}`)) continue;
    const group: Cell[] = [];
    const stack = [seed];
    taken.add(`${seed.row},${seed.col}`);
    while (stack.length) {
      const cell = stack.pop()!;
      group.push(cell);
      for (const [dr, dc] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const nr = cell.row + dr;
        const nc = cell.col + dc;
        const key = `${nr},${nc}`;
        if (nr < 0 || nc < 0 || nr >= rows || nc >= cols || taken.has(key)) continue;
        if (Math.abs(nr - seed.row) >= MAX_SPAN || Math.abs(nc - seed.col) >= MAX_SPAN) continue;
        if (cells[nr][nc].badness < REGION_THRESHOLD) continue;
        taken.add(key);
        stack.push(cells[nr][nc]);
      }
    }
    const minC = Math.min(...group.map((g) => g.col));
    const maxC = Math.max(...group.map((g) => g.col));
    const minR = Math.min(...group.map((g) => g.row));
    const maxR = Math.max(...group.map((g) => g.row));
    const mean = (f: (g: Cell) => number) => group.reduce((s, g) => s + f(g), 0) / group.length;
    const x = minC * cellSize;
    const y = minR * cellSize;
    regions.push({
      x,
      y,
      width: Math.min(width, (maxC + 1) * cellSize) - x,
      height: Math.min(height, (maxR + 1) * cellSize) - y,
      pixel_mismatch: round(mean((g) => g.mismatch)),
      ssim: round(mean((g) => g.ssim)),
      severity: severity(mean((g) => g.badness)),
      impact: group.reduce((s, g) => s + g.badness, 0),
    });
  }
  return regions
    .sort((a, b) => b.impact - a.impact)
    .slice(0, MAX_REGIONS)
    .map(({ impact: _impact, ...region }) => region);
}

const round = (v: number, digits = 4) => Math.round(v * 10 ** digits) / 10 ** digits;

export async function diffImages(originalPng: Buffer, renderPng: Buffer): Promise<DiffResult> {
  const started = performance.now();
  const original = await decode(originalPng);
  const { width, height } = original;
  const renderMeta = await sharp(renderPng).metadata();
  const renderSize: [number, number] = [renderMeta.width ?? 0, renderMeta.height ?? 0];
  const render = await fitTo(renderPng, width, height);

  // Pixel diff + heatmap.
  const heat = Buffer.alloc(width * height * 4);
  const diffPixels = pixelmatch(original.data, render.data, heat, width, height, {
    threshold: 0.1,
    alpha: 0.15,
    diffColor: DIFF_COLOR,
    diffColorAlt: DIFF_COLOR_ALT,
    aaColor: [253, 224, 71],
  });

  // Perceptual similarity on downscaled grayscale.
  const ssimWidth = Math.min(SSIM_MAX_WIDTH, width);
  const ga = await grayscale(original, ssimWidth);
  const gb = await grayscale(render, ssimWidth);
  const map = ssimMap(ga.data, gb.data, ga.width, ga.height);
  const ssim = map.reduce((s, v) => s + v, 0) / map.length;

  // Grid cells: share of differing pixels and mean SSIM per cell.
  const cellSize = Math.ceil(width / GRID_COLUMNS);
  const cols = Math.ceil(width / cellSize);
  const rows = Math.ceil(height / cellSize);
  const scale = ga.width / width;
  const cells: Cell[][] = [];
  for (let r = 0; r < rows; r++) {
    const row: Cell[] = [];
    for (let c = 0; c < cols; c++) {
      const x0 = c * cellSize;
      const y0 = r * cellSize;
      const x1 = Math.min(width, x0 + cellSize);
      const y1 = Math.min(height, y0 + cellSize);
      let diff = 0;
      for (let y = y0; y < y1; y++) {
        for (let x = x0; x < x1; x++) {
          const i = (y * width + x) * 4;
          const isDiff =
            (heat[i] === DIFF_COLOR[0] && heat[i + 1] === DIFF_COLOR[1] && heat[i + 2] === DIFF_COLOR[2]) ||
            (heat[i] === DIFF_COLOR_ALT[0] && heat[i + 1] === DIFF_COLOR_ALT[1] && heat[i + 2] === DIFF_COLOR_ALT[2]);
          if (isDiff) diff++;
        }
      }
      const mismatch = diff / ((x1 - x0) * (y1 - y0));

      const sx0 = Math.floor(x0 * scale);
      const sy0 = Math.floor(y0 * scale);
      const sx1 = Math.max(sx0 + 1, Math.min(ga.width, Math.floor(x1 * scale)));
      const sy1 = Math.max(sy0 + 1, Math.min(ga.height, Math.floor(y1 * scale)));
      let sum = 0;
      for (let y = sy0; y < sy1; y++) for (let x = sx0; x < sx1; x++) sum += map[y * ga.width + x];
      const cellSsim = Math.max(0, Math.min(1, sum / ((sx1 - sx0) * (sy1 - sy0))));

      row.push({ col: c, row: r, mismatch, ssim: cellSsim, badness: 0.5 * mismatch + 0.5 * (1 - cellSsim) });
    }
    cells.push(row);
  }

  const heatmapPng = await sharp(heat, { raw: { width, height, channels: 4 } }).png().toBuffer();
  const sizeMatches = renderSize[0] === width && renderSize[1] === height;

  return {
    width,
    height,
    pixel_score: round(1 - diffPixels / (width * height)),
    ssim: round(Math.max(0, ssim)),
    diff_pixels: diffPixels,
    heatmap_png_b64: heatmapPng.toString("base64"),
    regions: findRegions(cells, cellSize, width, height),
    size_mismatch: sizeMatches ? null : { original: [width, height], render: renderSize },
    timings: { diff_ms: Math.round(performance.now() - started) },
  };
}

import { createRequire } from "node:module";
import { type Browser, type Page, chromium } from "playwright";

const require = createRequire(import.meta.url);
const AXE_SOURCE: string = require("axe-core").source;
const AXE_TIMEOUT_MS = 5_000;

/** One failed axe-core rule (WCAG 2 A/AA) and how many elements fail it. */
export type A11yViolation = { id: string; impact: string | null; help: string; nodes: number };
export type A11yResult = { violations: A11yViolation[]; error?: string };

export type Viewport = { width: number; height: number };
export type ScreenshotResult = {
  png: Buffer;
  consoleErrors: string[];
  renderMs: number;
  a11y: A11yResult | null;
};

const RENDER_TIMEOUT_MS = 15_000;
const MAX_CONCURRENT_PAGES = 2;

let browserPromise: Promise<Browser> | null = null;

async function getBrowser(): Promise<Browser> {
  if (browserPromise) {
    const browser = await browserPromise;
    if (browser.isConnected()) return browser;
  }
  browserPromise = chromium.launch();
  return browserPromise;
}

export async function closeBrowser(): Promise<void> {
  if (!browserPromise) return;
  const browser = await browserPromise;
  browserPromise = null;
  await browser.close();
}

// Minimal semaphore so heavy renders don't pile up.
let active = 0;
const waiting: Array<() => void> = [];
async function withSlot<T>(fn: () => Promise<T>): Promise<T> {
  if (active >= MAX_CONCURRENT_PAGES) await new Promise<void>((r) => waiting.push(r));
  active++;
  try {
    return await fn();
  } finally {
    active--;
    waiting.shift()?.();
  }
}

/** Runs axe-core (WCAG 2 A/AA rules) in the page. Failures are reported, never thrown. */
async function checkA11y(page: Page): Promise<A11yResult> {
  try {
    await page.addScriptTag({ content: AXE_SOURCE });
    const run = page.evaluate(async () => {
      // axe-core was injected by addScriptTag above.
      const axe = (window as any).axe;
      const res = await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa"] } });
      return res.violations.map((v: { id: string; impact?: string; help: string; nodes: unknown[] }) => ({
        id: v.id,
        impact: v.impact ?? null,
        help: v.help,
        nodes: v.nodes.length,
      }));
    });
    const timeout = new Promise<never>((_, reject) =>
      setTimeout(() => reject(new Error("axe-core timed out")), AXE_TIMEOUT_MS),
    );
    return { violations: await Promise.race([run, timeout]) };
  } catch (err) {
    return { violations: [], error: err instanceof Error ? err.message : String(err) };
  }
}

/**
 * Loads the HTML in an offline Chromium page at the given viewport and screenshots it.
 * With `a11y`, also runs axe-core after the screenshot (so it can't change the image).
 */
export async function screenshot(
  html: string,
  viewport: Viewport,
  opts: { a11y?: boolean } = {},
): Promise<ScreenshotResult> {
  return withSlot(async () => {
    const started = performance.now();
    const browser = await getBrowser();
    const context = await browser.newContext({ viewport, deviceScaleFactor: 1, offline: true });
    try {
      // Belt and braces: block any request the page tries to make.
      await context.route("**/*", (route) => route.abort());
      const page = await context.newPage();
      page.setDefaultTimeout(RENDER_TIMEOUT_MS);

      const consoleErrors: string[] = [];
      page.on("pageerror", (err) => consoleErrors.push(`Uncaught: ${err.message}`));
      page.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(msg.text());
      });

      await page.setContent(html, { waitUntil: "load" });
      // Let React commit and Tailwind generate styles, then wait for fonts.
      await page.evaluate(
        () =>
          new Promise<void>((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
          ),
      );
      await page.evaluate(() => document.fonts.ready.then(() => undefined));

      const rendered = await page.evaluate(
        () => (document.getElementById("root")?.childElementCount ?? 0) > 0,
      );
      if (!rendered && consoleErrors.length === 0) {
        consoleErrors.push("The App component rendered nothing.");
      }

      const png = await page.screenshot({ type: "png", fullPage: false });
      const renderMs = Math.round(performance.now() - started);
      const a11y = opts.a11y && rendered ? await checkA11y(page) : null;
      return { png, consoleErrors, renderMs, a11y };
    } finally {
      await context.close();
    }
  });
}

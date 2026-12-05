import Fastify, { type FastifyInstance } from "fastify";
import { type BuildError, bundle } from "./bundle.js";
import { type DiffResult, diffImages } from "./diff.js";
import { exportProject } from "./export.js";
import { MAX_THEME_CSS, buildHtml, checkThemeCss } from "./html.js";
import type { GeneratedFiles } from "./policy.js";
import { type A11yResult, closeBrowser, screenshot, type Viewport } from "./screenshot.js";

export const VERSION = "0.7.0";

type RenderBody = { files: GeneratedFiles; viewport: Viewport; theme_css?: string; a11y?: boolean };

export type RenderResponse = {
  ok: boolean;
  html: string | null;
  screenshot_png_b64: string | null;
  build_errors: BuildError[];
  console_errors: string[];
  timings: { bundle_ms: number; render_ms: number | null };
  /** axe-core results when the request asked for them (`a11y: true`) and the page rendered. */
  a11y: A11yResult | null;
};

type ExportBody = { files: GeneratedFiles; theme_css?: string; title?: string };

const exportSchema = {
  body: {
    type: "object",
    required: ["files"],
    additionalProperties: false,
    properties: {
      files: { type: "object", additionalProperties: { type: "string" } },
      theme_css: { type: "string", maxLength: MAX_THEME_CSS },
      title: { type: "string", maxLength: 120 },
    },
  },
} as const;

type DiffBody = { original_png_b64: string; render_png_b64: string };

const diffSchema = {
  body: {
    type: "object",
    required: ["original_png_b64", "render_png_b64"],
    additionalProperties: false,
    properties: {
      original_png_b64: { type: "string", minLength: 1 },
      render_png_b64: { type: "string", minLength: 1 },
    },
  },
} as const;

const renderSchema = {
  body: {
    type: "object",
    required: ["files", "viewport"],
    additionalProperties: false,
    properties: {
      files: { type: "object", additionalProperties: { type: "string" } },
      // Extra Tailwind CSS from a design system (@theme tokens, :root variables).
      theme_css: { type: "string", maxLength: MAX_THEME_CSS },
      // Run axe-core (WCAG 2 A/AA) on the rendered page.
      a11y: { type: "boolean" },
      viewport: {
        type: "object",
        required: ["width", "height"],
        additionalProperties: false,
        properties: {
          width: { type: "integer", minimum: 200, maximum: 3000 },
          height: { type: "integer", minimum: 200, maximum: 8000 },
        },
      },
    },
  },
} as const;

/**
 * Render service.
 * - GET  /health
 * - POST /render: bundle generated TSX → HTML (Tailwind inlined) → offline Chromium screenshot.
 *   Build and runtime errors come back as data (HTTP 200), so the agent can repair them.
 * - POST /diff: compare the original screenshot with a render (pixel score, SSIM, heatmap,
 *   worst regions).
 * - POST /export: the generated files as a standalone Vite + React + Tailwind project
 *   (only the vendored components and packages the code uses). Build errors → 422.
 */
export function buildServer(opts: { logger?: boolean } = {}): FastifyInstance {
  const app = Fastify({ logger: opts.logger ?? false, bodyLimit: 20 * 1024 * 1024 });

  app.get("/health", async () => ({
    status: "ok" as const,
    service: "renderer",
    version: VERSION,
    capabilities: ["render", "diff", "shadcn-ui", "lucide-react", "theme-css", "a11y", "export"],
  }));

  app.post<{ Body: RenderBody }>("/render", { schema: renderSchema }, async (req) => {
    const themeError = checkThemeCss(req.body.theme_css ?? "");
    if (themeError) {
      return {
        ok: false,
        html: null,
        screenshot_png_b64: null,
        build_errors: [{ message: themeError }],
        console_errors: [],
        timings: { bundle_ms: 0, render_ms: null },
        a11y: null,
      } satisfies RenderResponse;
    }
    const t0 = performance.now();
    const bundled = await bundle(req.body.files);
    const bundleMs = Math.round(performance.now() - t0);

    if (!bundled.ok) {
      return {
        ok: false,
        html: null,
        screenshot_png_b64: null,
        build_errors: bundled.errors,
        console_errors: [],
        timings: { bundle_ms: bundleMs, render_ms: null },
        a11y: null,
      } satisfies RenderResponse;
    }

    const html = buildHtml(bundled.js, req.body.theme_css);
    const shot = await screenshot(html, req.body.viewport, { a11y: req.body.a11y ?? false });
    return {
      ok: shot.consoleErrors.length === 0,
      html,
      screenshot_png_b64: shot.png.toString("base64"),
      build_errors: [],
      console_errors: shot.consoleErrors,
      timings: { bundle_ms: bundleMs, render_ms: shot.renderMs },
      a11y: shot.a11y,
    } satisfies RenderResponse;
  });

  app.post<{ Body: ExportBody }>("/export", { schema: exportSchema }, async (req, reply) => {
    const themeError = checkThemeCss(req.body.theme_css ?? "");
    if (themeError) return reply.code(422).send({ ok: false, errors: [{ message: themeError }] });
    const result = await exportProject(req.body.files, {
      themeCss: req.body.theme_css,
      title: req.body.title,
    });
    if (!result.ok) return reply.code(422).send(result);
    return result;
  });

  app.post<{ Body: DiffBody }>("/diff", { schema: diffSchema }, async (req, reply) => {
    const original = Buffer.from(req.body.original_png_b64, "base64");
    const render = Buffer.from(req.body.render_png_b64, "base64");
    try {
      return (await diffImages(original, render)) satisfies DiffResult;
    } catch (err) {
      req.log.warn({ err }, "diff failed");
      return reply.code(422).send({ error: "Could not decode one of the images." });
    }
  });

  app.addHook("onClose", async () => {
    await closeBrowser();
  });

  return app;
}

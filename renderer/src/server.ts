import Fastify, { type FastifyInstance } from "fastify";
import { type BuildError, bundle } from "./bundle.js";
import { buildHtml } from "./html.js";
import type { GeneratedFiles } from "./policy.js";
import { closeBrowser, screenshot, type Viewport } from "./screenshot.js";

export const VERSION = "0.2.0";

type RenderBody = { files: GeneratedFiles; viewport: Viewport };

export type RenderResponse = {
  ok: boolean;
  html: string | null;
  screenshot_png_b64: string | null;
  build_errors: BuildError[];
  console_errors: string[];
  timings: { bundle_ms: number; render_ms: number | null };
};

const renderSchema = {
  body: {
    type: "object",
    required: ["files", "viewport"],
    additionalProperties: false,
    properties: {
      files: { type: "object", additionalProperties: { type: "string" } },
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
 * Phase 2 adds POST /diff.
 */
export function buildServer(opts: { logger?: boolean } = {}): FastifyInstance {
  const app = Fastify({ logger: opts.logger ?? false, bodyLimit: 20 * 1024 * 1024 });

  app.get("/health", async () => ({
    status: "ok" as const,
    service: "renderer",
    version: VERSION,
    capabilities: ["render"],
  }));

  app.post<{ Body: RenderBody }>("/render", { schema: renderSchema }, async (req) => {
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
      } satisfies RenderResponse;
    }

    const html = buildHtml(bundled.js);
    const shot = await screenshot(html, req.body.viewport);
    return {
      ok: shot.consoleErrors.length === 0,
      html,
      screenshot_png_b64: shot.png.toString("base64"),
      build_errors: [],
      console_errors: shot.consoleErrors,
      timings: { bundle_ms: bundleMs, render_ms: shot.renderMs },
    } satisfies RenderResponse;
  });

  app.addHook("onClose", async () => {
    await closeBrowser();
  });

  return app;
}

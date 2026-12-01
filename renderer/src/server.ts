import Fastify, { type FastifyInstance } from "fastify";

export const VERSION = "0.1.0";

/**
 * Builds the render service. Phase 0 exposes only /health.
 * Phase 1 adds POST /render (esbuild + Tailwind + Playwright).
 * Phase 2 adds POST /diff (pixelmatch + SSIM).
 */
export function buildServer(opts: { logger?: boolean } = {}): FastifyInstance {
  const app = Fastify({ logger: opts.logger ?? false, bodyLimit: 20 * 1024 * 1024 });

  app.get("/health", async () => ({
    status: "ok" as const,
    service: "renderer",
    version: VERSION,
    capabilities: [] as string[], // later: "render", "diff"
  }));

  return app;
}

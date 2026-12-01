import { buildServer } from "./server.js";

const port = Number(process.env.RENDERER_PORT ?? 4001);
const host = process.env.RENDERER_HOST ?? "127.0.0.1";

const app = buildServer({ logger: true });

try {
  await app.listen({ port, host });
} catch (err) {
  app.log.error(err);
  process.exit(1);
}

for (const signal of ["SIGINT", "SIGTERM"] as const) {
  process.on(signal, () => {
    void app.close().then(() => process.exit(0));
  });
}

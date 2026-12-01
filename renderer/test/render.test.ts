import { afterAll, describe, expect, it } from "vitest";
import { buildServer, type RenderResponse } from "../src/server.js";

// Integration tests: real esbuild + Tailwind + Chromium (needs `npx playwright install chromium`).
describe("POST /render", () => {
  const app = buildServer();
  afterAll(() => app.close());

  const render = async (files: Record<string, string>, viewport = { width: 400, height: 300 }) => {
    const res = await app.inject({ method: "POST", url: "/render", payload: { files, viewport } });
    return { status: res.statusCode, body: res.json() as RenderResponse };
  };

  it("renders a Tailwind component to a PNG of the requested size", async () => {
    const { status, body } = await render({
      "App.tsx": `export default function App() {
        return <div className="flex h-screen items-center justify-center bg-red-500 text-white">Hi</div>
      }`,
    });

    expect(status).toBe(200);
    expect(body.ok).toBe(true);
    expect(body.console_errors).toEqual([]);
    const png = Buffer.from(body.screenshot_png_b64!, "base64");
    expect(png.subarray(1, 4).toString()).toBe("PNG");
    expect(png.readUInt32BE(16)).toBe(400); // IHDR width
    expect(png.readUInt32BE(20)).toBe(300); // IHDR height
    expect(body.html).toContain('<div id="root">');
  }, 30_000);

  it("returns build errors as data instead of failing", async () => {
    const { status, body } = await render({ "App.tsx": "export default function App() { return <div> }" });
    expect(status).toBe(200);
    expect(body.ok).toBe(false);
    expect(body.build_errors.length).toBeGreaterThan(0);
    expect(body.screenshot_png_b64).toBeNull();
  });

  it("captures runtime errors thrown by the component", async () => {
    const { body } = await render({
      "App.tsx": `export default function App(): JSX.Element { throw new Error("boom") }`,
    });
    expect(body.ok).toBe(false);
    expect(body.console_errors.join("\n")).toContain("boom");
  }, 30_000);

  it("rejects invalid viewports", async () => {
    const res = await app.inject({
      method: "POST",
      url: "/render",
      payload: { files: { "App.tsx": "" }, viewport: { width: 10, height: 10 } },
    });
    expect(res.statusCode).toBe(400);
  });
});

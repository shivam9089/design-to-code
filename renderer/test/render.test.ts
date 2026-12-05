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

  it("applies the shadcn theme to vendored components", async () => {
    const { body } = await render({
      "App.tsx": `import { Button } from "@/components/ui/button";
        export default function App() {
          return <div className="p-0"><Button className="h-[200px] w-[300px]">Go</Button></div>
        }`,
    });
    expect(body.ok).toBe(true);
    const sharp = (await import("sharp")).default;
    const { data, info } = await sharp(Buffer.from(body.screenshot_png_b64!, "base64"))
      .raw()
      .toBuffer({ resolveWithObject: true });
    // A pixel inside the button, away from its text: the theme's primary color (near-black).
    const i = (100 * info.width + 20) * info.channels;
    expect(Math.max(data[i]!, data[i + 1]!, data[i + 2]!)).toBeLessThan(60);
  }, 30_000);

  it("applies design-system theme CSS: new token classes and overridden shadcn variables", async () => {
    const res = await app.inject({
      method: "POST",
      url: "/render",
      payload: {
        viewport: { width: 400, height: 300 },
        theme_css: "@theme { --color-brand-600: #0f766e; }\n:root { --primary: #b91c1c; }",
        files: {
          "App.tsx": `import { Button } from "@/components/ui/button";
            export default function App() {
              return <div className="flex">
                <div className="h-[300px] w-[200px] bg-brand-600" />
                <Button className="h-[300px] w-[200px] rounded-none">Go</Button>
              </div>
            }`,
        },
      },
    });
    const body = res.json() as RenderResponse;
    expect(body.ok).toBe(true);
    const sharp = (await import("sharp")).default;
    const { data, info } = await sharp(Buffer.from(body.screenshot_png_b64!, "base64"))
      .raw()
      .toBuffer({ resolveWithObject: true });
    const px = (x: number, y: number) => {
      const i = (y * info.width + x) * info.channels;
      return [data[i], data[i + 1], data[i + 2]];
    };
    expect(px(100, 20)).toEqual([0x0f, 0x76, 0x6e]); // bg-brand-600 from @theme
    expect(px(220, 20)).toEqual([0xb9, 0x1c, 0x1c]); // Button uses the overridden --primary
  }, 30_000);

  it("rejects theme CSS that could load or inject anything", async () => {
    for (const theme_css of ["@import 'x.css';", ":root{--a:url(http://x)}", "</style><script>"]) {
      const res = await app.inject({
        method: "POST",
        url: "/render",
        payload: { files: { "App.tsx": "export default () => null" }, viewport: { width: 400, height: 300 }, theme_css },
      });
      const body = res.json() as RenderResponse;
      expect(body.ok).toBe(false);
      expect(body.build_errors[0]!.message).toMatch(/theme_css/);
    }
  });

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

  it("runs axe-core on request and reports violations without changing the result", async () => {
    const files = {
      "App.tsx": `export default function App() {
        return <main><img src="data:image/png;base64,iVBORw0KGgo=" /><button></button></main>
      }`,
    };
    const res = await app.inject({
      method: "POST",
      url: "/render",
      payload: { files, viewport: { width: 400, height: 300 }, a11y: true },
    });
    const body = res.json() as RenderResponse;
    expect(body.screenshot_png_b64).not.toBeNull();
    const ids = body.a11y!.violations.map((v) => v.id);
    expect(ids).toContain("image-alt");
    expect(ids).toContain("button-name");
    expect(body.a11y!.violations.every((v) => v.nodes >= 1)).toBe(true);

    const plain = await render(files);
    expect(plain.body.a11y).toBeNull(); // off unless asked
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

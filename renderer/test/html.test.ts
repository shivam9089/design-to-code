import { chromium } from "playwright";
import { describe, expect, it } from "vitest";
import { bundle } from "../src/bundle.js";
import { buildHtml } from "../src/html.js";

// Verifies that the inlined Tailwind build actually styles the generated markup, offline.
describe("buildHtml", () => {
  it("applies Tailwind utility classes (including arbitrary values) without network", async () => {
    const result = await bundle({
      "App.tsx": `export default function App() {
        return <div id="probe" className="bg-[#123456] p-[13px] text-[21px]">x</div>
      }`,
    });
    expect(result.ok).toBe(true);
    if (!result.ok) return;

    const browser = await chromium.launch();
    try {
      const context = await browser.newContext({ offline: true });
      const page = await context.newPage();
      await page.setContent(buildHtml(result.js), { waitUntil: "load" });
      await page.waitForFunction(
        () => getComputedStyle(document.getElementById("probe")!).paddingTop === "13px",
      );
      const style = await page.evaluate(() => {
        const s = getComputedStyle(document.getElementById("probe")!);
        return { bg: s.backgroundColor, font: s.fontSize };
      });
      expect(style).toEqual({ bg: "rgb(18, 52, 86)", font: "21px" });
    } finally {
      await browser.close();
    }
  }, 30_000);
});

import { afterAll, describe, expect, it } from "vitest";
import { packageOf } from "../src/export.js";
import { buildServer } from "../src/server.js";

const app = buildServer();
afterAll(() => app.close());

const APP = `
import { Button } from "@/components/ui/button";
import { Mail } from "lucide-react";
import { Pill } from "./ds/Pill";
export default function App() {
  return <main className="p-8"><Pill>New</Pill><Button><Mail /> Contact</Button></main>;
}
`;
const PILL = `export function Pill({ children }: { children: React.ReactNode }) {
  return <span className="rounded-full bg-brand-500 px-2">{children}</span>;
}`;

async function post(payload: object) {
  return app.inject({ method: "POST", url: "/export", payload });
}

describe("POST /export", () => {
  it("builds a standalone Vite project with only what the code uses", async () => {
    const res = await post({
      files: { "App.tsx": APP, "ds/Pill.tsx": PILL },
      theme_css: "@theme {\n  --color-brand-500: #10b981;\n}\n",
      title: "Acme Pricing <Page>",
    });
    expect(res.statusCode).toBe(200);
    const files = res.json().files as Record<string, string>;

    expect(files["src/App.tsx"]).toBe(APP);
    expect(files["src/ds/Pill.tsx"]).toBe(PILL);
    expect(files["src/components/ui/button.tsx"]).toContain("buttonVariants");
    expect(files["src/lib/utils.ts"]).toContain("cn");
    expect(files["src/components/ui/card.tsx"]).toBeUndefined(); // not imported

    const pkg = JSON.parse(files["package.json"]!);
    expect(pkg.name).toBe("acme-pricing-page");
    expect(Object.keys(pkg.dependencies)).toEqual(
      expect.arrayContaining(["react", "react-dom", "lucide-react", "class-variance-authority", "cn"]),
    );
    expect(pkg.dependencies).not.toHaveProperty("esbuild");
    expect(pkg.devDependencies).toHaveProperty("vite");

    expect(files["src/index.css"]).toMatch(/^@import "tailwindcss";/);
    expect(files["src/index.css"]).toContain("--color-brand-500: #10b981");
    expect(files["index.html"]).toContain("<title>Acme Pricing &#60;Page&#62;</title>");
    expect(files["vite.config.ts"]).toContain('"@"');
  });

  it("refuses code the renderer would refuse", async () => {
    const res = await post({ files: { "App.tsx": 'import fs from "node:fs"; export default () => <p>{String(fs)}</p>;' } });
    expect(res.statusCode).toBe(422);
    expect(res.json().errors[0].message).toContain("not allowed");
  });
});

describe("packageOf", () => {
  it("names the outermost package", () => {
    expect(packageOf("node_modules/radix-ui/dist/index.mjs")).toBe("radix-ui");
    expect(packageOf("node_modules/@radix-ui/react-slot/dist/index.mjs")).toBe("@radix-ui/react-slot");
    expect(packageOf("ui/components/ui/button.tsx")).toBeNull();
  });
});

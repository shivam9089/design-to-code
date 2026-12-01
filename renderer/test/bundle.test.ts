import { describe, expect, it } from "vitest";
import { bundle } from "../src/bundle.js";
import { normalizePath, validateFiles } from "../src/policy.js";

const APP = `export default function App() { return <div className="p-4">Hello</div> }`;

describe("policy", () => {
  it("normalizes safe paths and rejects traversal", () => {
    expect(normalizePath("./components/Header.tsx")).toBe("components/Header.tsx");
    expect(normalizePath("../etc/passwd")).toBeNull();
    expect(normalizePath("a//b.tsx")).toBeNull();
  });

  it("requires App.tsx and source extensions", () => {
    expect(validateFiles({ "Header.tsx": APP })).toContainEqual(
      expect.stringContaining('Missing entry file "App.tsx"'),
    );
    expect(validateFiles({ "App.tsx": APP, "styles.css": "" })).toContainEqual(
      expect.stringContaining("Unsupported file type"),
    );
    expect(validateFiles({ "App.tsx": APP })).toEqual([]);
  });
});

describe("bundle", () => {
  it("bundles a single-file app with React", async () => {
    const result = await bundle({ "App.tsx": APP });
    expect(result.ok).toBe(true);
    if (result.ok) expect(result.js).toContain("Hello");
  });

  it("resolves relative imports between generated files", async () => {
    const result = await bundle({
      "App.tsx": `import { Header } from "./components/Header"; export default function App() { return <Header /> }`,
      "components/Header.tsx": `export function Header() { return <h1>Title from header</h1> }`,
    });
    expect(result.ok).toBe(true);
    if (result.ok) expect(result.js).toContain("Title from header");
  });

  it("rejects imports outside the allow-list", async () => {
    const result = await bundle({
      "App.tsx": `import fs from "fs"; export default function App() { return <div>{String(fs)}</div> }`,
    });
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.errors[0]!.message).toContain('Import "fs" is not allowed');
  });

  it("reports syntax errors with file and line", async () => {
    const result = await bundle({
      "App.tsx": `export default function App() {\n  return <div>\n}`,
    });
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.errors[0]!.file).toBe("App.tsx");
      expect(result.errors[0]!.line).toBeGreaterThan(0);
    }
  });
});

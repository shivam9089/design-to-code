/**
 * Turns generated files into a standalone Vite + React + Tailwind v4 project (Phase 10 export).
 *
 * One esbuild pass (same resolution and import policy as rendering) records which vendored
 * shadcn/ui files and npm packages the code really uses, so the project carries only those.
 * The output is a map of path → text; the backend zips it, the UI can open it in StackBlitz.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { PKG_ROOT, UI_ROOT, bundleWithMeta, type BuildError } from "./bundle.js";
import { THEME_CSS } from "./html.js";
import type { GeneratedFiles } from "./policy.js";

export type ExportResult = { ok: true; files: Record<string, string> } | { ok: false; errors: BuildError[] };

// Tooling for the exported project (kept in step with the app's own frontend).
const DEV_DEPENDENCIES: Record<string, string> = {
  "@tailwindcss/vite": "^4.3.5",
  "@types/react": "^19.3.0",
  "@types/react-dom": "^19.3.0",
  "@vitejs/plugin-react": "^6.3.0",
  tailwindcss: "^4.3.5",
  typescript: "~7.0.2",
  vite: "^8.4.0",
};

let rendererDeps: Record<string, string> | null = null;
function dependencyVersions(): Record<string, string> {
  rendererDeps ??= (
    JSON.parse(readFileSync(path.join(PKG_ROOT, "package.json"), "utf8")) as {
      dependencies: Record<string, string>;
    }
  ).dependencies;
  return rendererDeps;
}

/** "node_modules/@scope/pkg/dist/x.js" → "@scope/pkg"; the outermost package only. */
export function packageOf(input: string): string | null {
  const m = /(?:^|\/)node_modules\/((?:@[^/]+\/)?[^/]+)/.exec(input);
  return m ? m[1]! : null;
}

function slug(title: string): string {
  return title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40) || "generated-ui";
}

export async function exportProject(
  rawFiles: GeneratedFiles,
  opts: { themeCss?: string; title?: string } = {},
): Promise<ExportResult> {
  const built = await bundleWithMeta(rawFiles);
  if (!built.ok) return built;

  const versions = dependencyVersions();
  const deps: Record<string, string> = {};
  const ui: Record<string, string> = {};
  for (const input of Object.keys(built.metafile.inputs)) {
    const abs = path.resolve(PKG_ROOT, input.replace(/^[a-z]+:/, ""));
    if (abs.startsWith(UI_ROOT + path.sep)) {
      ui[`src/${path.relative(UI_ROOT, abs).split(path.sep).join("/")}`] = readFileSync(abs, "utf8");
      continue;
    }
    const pkg = packageOf(input);
    if (pkg && versions[pkg]) deps[pkg] = versions[pkg]!;
  }
  for (const pkg of ["react", "react-dom"]) deps[pkg] = versions[pkg]!;

  const name = slug(opts.title ?? "generated-ui");
  const files: Record<string, string> = {
    "package.json":
      JSON.stringify(
        {
          name,
          private: true,
          version: "0.1.0",
          type: "module",
          scripts: { dev: "vite", build: "vite build", preview: "vite preview" },
          dependencies: sortKeys(deps),
          devDependencies: DEV_DEPENDENCIES,
        },
        null,
        2,
      ) + "\n",
    "vite.config.ts": VITE_CONFIG,
    "tsconfig.json": TSCONFIG,
    "index.html": indexHtml(opts.title ?? "Generated UI"),
    "src/main.tsx": MAIN_TSX,
    "src/index.css": `@import "tailwindcss";\n\n${THEME_CSS}\n${opts.themeCss ? `\n${opts.themeCss}` : ""}`,
    "README.md": readme(opts.title ?? "Generated UI"),
    ...ui,
  };
  for (const [file, content] of Object.entries(built.files)) files[`src/${file}`] = content;
  return { ok: true, files: sortKeys(files) };
}

function sortKeys<T>(o: Record<string, T>): Record<string, T> {
  return Object.fromEntries(Object.entries(o).sort(([a], [b]) => a.localeCompare(b)));
}

const VITE_CONFIG = `import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
});
`;

const TSCONFIG =
  JSON.stringify(
    {
      compilerOptions: {
        target: "ES2022",
        lib: ["ES2022", "DOM", "DOM.Iterable"],
        module: "ESNext",
        moduleResolution: "bundler",
        jsx: "react-jsx",
        strict: false,
        skipLibCheck: true,
        noEmit: true,
        baseUrl: ".",
        paths: { "@/*": ["src/*"] },
      },
      include: ["src"],
    },
    null,
    2,
  ) + "\n";

const MAIN_TSX = `import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
`;

const escapeHtml = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);

function indexHtml(title: string): string {
  return `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>${escapeHtml(title)}</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
`;
}

function readme(title: string): string {
  return `# ${title}

Generated by the Design-to-Code Agent from a screenshot: React + Tailwind CSS v4, with the
shadcn/ui components it uses in \`src/components/ui/\`.

\`\`\`
npm install
npm run dev
\`\`\`

- \`src/App.tsx\`: the generated page (plus any files it imports)
- \`src/index.css\`: Tailwind and the theme (shadcn variables, and design-system tokens if one was used)
- \`src/ds/\`: design-system components, when the run used one
`;
}

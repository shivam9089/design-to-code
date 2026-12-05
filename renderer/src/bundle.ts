import { existsSync, readdirSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as esbuild from "esbuild";
import {
  ALLOWED_PACKAGES,
  SOURCE_EXTENSIONS,
  type GeneratedFiles,
  UI_ALIAS_PREFIX,
  normalizeFiles,
  validateFiles,
} from "./policy.js";

/** Renderer package root: node_modules (react, react-dom) are resolved from here. */
export const PKG_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

/** Vendored shadcn/ui components and `cn` (see scripts/vendor-ui.ts). */
export const UI_ROOT = path.join(PKG_ROOT, "ui");

const VFS = "vfs";
const ENTRY_SOURCE = `
import { createRoot } from "react-dom/client";
import App from "./App";
createRoot(document.getElementById("root")!).render(<App />);
`;

export type BuildError = { message: string; file?: string; line?: number; column?: number };
export type BundleResult = { ok: true; js: string } | { ok: false; errors: BuildError[] };

/** Resolves a relative import ("./Header", "../ui/Button") inside the virtual file set. */
function resolveVirtual(files: GeneratedFiles, fromDir: string, spec: string): string | null {
  const base = path.posix.normalize(path.posix.join(fromDir, spec));
  if (base.startsWith("..")) return null;
  const candidates = [
    base,
    ...SOURCE_EXTENSIONS.map((ext) => base + ext),
    ...SOURCE_EXTENSIONS.map((ext) => `${base}/index${ext}`),
  ];
  return candidates.find((c) => c in files) ?? null;
}

/** Resolves "@/components/ui/button" or "@/lib/utils" to a vendored file, or null. */
export function resolveUiAlias(spec: string): string | null {
  if (!spec.startsWith(UI_ALIAS_PREFIX)) return null;
  const rel = spec.slice(UI_ALIAS_PREFIX.length);
  if (!/^(components\/ui\/[a-z0-9-]+|lib\/utils)$/.test(rel)) return null;
  for (const ext of [".tsx", ".ts"]) {
    const file = path.join(UI_ROOT, rel + ext);
    if (existsSync(file)) return file;
  }
  return null;
}

function loaderFor(file: string): esbuild.Loader {
  const ext = path.posix.extname(file).slice(1);
  return (ext === "js" ? "jsx" : ext) as esbuild.Loader;
}

let uiNames: string[] | null = null;
function availableUi(): string[] {
  uiNames ??= readdirSync(path.join(UI_ROOT, "components/ui"))
    .filter((f) => f.endsWith(".tsx"))
    .map((f) => f.slice(0, -4))
    .sort();
  return uiNames;
}

function virtualFilesPlugin(files: GeneratedFiles): esbuild.Plugin {
  return {
    name: "virtual-files",
    setup(build) {
      build.onResolve({ filter: /.*/ }, (args) => {
        if (args.kind === "entry-point") return undefined;

        // "@/components/ui/…" and "@/lib/utils", from generated code or the vendored files.
        if (args.path.startsWith(UI_ALIAS_PREFIX)) {
          const file = resolveUiAlias(args.path);
          if (file) return { path: file };
          return {
            errors: [
              {
                text: `Cannot find "${args.path}". Available UI components: ${availableUi().join(", ")}.`,
              },
            ],
          };
        }

        const fromGenerated = args.namespace === VFS;
        const fromEntry = !fromGenerated && args.importer.endsWith("__entry.tsx");
        // Imports made inside node_modules (react-dom → scheduler, "./cjs/…"): default resolution.
        if (!fromGenerated && !fromEntry) return undefined;

        if (args.path.startsWith(".")) {
          const fromDir = fromGenerated ? path.posix.dirname(args.importer) : "";
          const resolved = resolveVirtual(files, fromDir, args.path);
          if (!resolved) {
            return { errors: [{ text: `Cannot find module "${args.path}"` }] };
          }
          return { path: resolved, namespace: VFS };
        }

        // Bare package import: only allow-listed packages, resolved from the renderer's node_modules.
        if (ALLOWED_PACKAGES.has(args.path)) return undefined;

        return {
          errors: [
            {
              text: `Import "${args.path}" is not allowed. Only ${[...ALLOWED_PACKAGES].join(", ")}, @/components/ui/* and relative files can be imported.`,
            },
          ],
        };
      });

      build.onLoad({ filter: /.*/, namespace: VFS }, (args) => ({
        contents: files[args.path],
        loader: loaderFor(args.path),
        resolveDir: PKG_ROOT,
      }));
    },
  };
}

function toBuildErrors(messages: esbuild.Message[]): BuildError[] {
  return messages.map((m) => ({
    message: m.text,
    file: m.location?.file?.replace(/^vfs:/, ""),
    line: m.location?.line,
    column: m.location?.column,
  }));
}

type BuiltWithMeta = { ok: true; js: string; files: GeneratedFiles; metafile: esbuild.Metafile };

async function build(
  rawFiles: GeneratedFiles,
  metafile: boolean,
): Promise<BuiltWithMeta | { ok: false; errors: BuildError[] }> {
  const policyErrors = validateFiles(rawFiles);
  if (policyErrors.length > 0) {
    return { ok: false, errors: policyErrors.map((message) => ({ message })) };
  }
  const files = normalizeFiles(rawFiles);

  try {
    const result = await esbuild.build({
      stdin: {
        contents: ENTRY_SOURCE,
        loader: "tsx",
        resolveDir: PKG_ROOT,
        sourcefile: "__entry.tsx",
      },
      bundle: true,
      write: false,
      format: "iife",
      platform: "browser",
      target: "es2020",
      jsx: "automatic",
      minify: true,
      metafile,
      absWorkingDir: PKG_ROOT, // metafile paths are relative to this
      logLevel: "silent",
      define: { "process.env.NODE_ENV": '"production"' },
      plugins: [virtualFilesPlugin(files)],
    });
    return { ok: true, js: result.outputFiles[0]!.text, files, metafile: result.metafile ?? { inputs: {}, outputs: {} } };
  } catch (err) {
    const failure = err as esbuild.BuildFailure;
    if (Array.isArray(failure.errors)) return { ok: false, errors: toBuildErrors(failure.errors) };
    return { ok: false, errors: [{ message: String(err) }] };
  }
}

/** Bundles the generated files (+ React) into one browser IIFE. Never touches the filesystem. */
export async function bundle(rawFiles: GeneratedFiles): Promise<BundleResult> {
  const result = await build(rawFiles, false);
  return result.ok ? { ok: true, js: result.js } : result;
}

/** The same build, plus the files as normalized and esbuild's list of every input it used. */
export function bundleWithMeta(rawFiles: GeneratedFiles) {
  return build(rawFiles, true);
}

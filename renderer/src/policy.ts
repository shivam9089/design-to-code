/**
 * Sandbox policy for generated code. The render service only bundles files that pass these checks,
 * and only lets them import from the allow-listed packages (plus each other).
 */

export const ALLOWED_PACKAGES = new Set([
  "react",
  "react/jsx-runtime",
  "react/jsx-dev-runtime",
  "react-dom",
  "react-dom/client",
  "lucide-react",
]);

/** Vendored shadcn/ui components (`renderer/ui/`), imported as `@/components/ui/<name>`. */
export const UI_ALIAS_PREFIX = "@/";

export const SOURCE_EXTENSIONS = [".tsx", ".ts", ".jsx", ".js"] as const;
export const ENTRY_FILE = "App.tsx";
export const MAX_FILES = 30;
export const MAX_FILE_BYTES = 200_000;

export type GeneratedFiles = Record<string, string>;

/** Normalizes "./components/Header.tsx" → "components/Header.tsx". Returns null for unsafe paths. */
export function normalizePath(path: string): string | null {
  const cleaned = path.replace(/\\/g, "/").replace(/^(\.\/)+/, "").replace(/^\/+/, "");
  if (!cleaned || cleaned.split("/").some((seg) => seg === ".." || seg === "." || seg === "")) {
    return null;
  }
  return cleaned;
}

/** Returns a list of policy violations (empty when the file set is acceptable). */
export function validateFiles(files: GeneratedFiles): string[] {
  const errors: string[] = [];
  const paths = Object.keys(files);

  if (paths.length === 0) errors.push("No files provided.");
  if (paths.length > MAX_FILES) errors.push(`Too many files (${paths.length} > ${MAX_FILES}).`);

  const normalized = new Set<string>();
  for (const path of paths) {
    const clean = normalizePath(path);
    if (!clean) {
      errors.push(`Invalid file path: "${path}".`);
      continue;
    }
    if (!SOURCE_EXTENSIONS.some((ext) => clean.endsWith(ext))) {
      errors.push(`Unsupported file type: "${path}" (allowed: ${SOURCE_EXTENSIONS.join(", ")}).`);
    }
    if (Buffer.byteLength(files[path] ?? "", "utf8") > MAX_FILE_BYTES) {
      errors.push(`File too large: "${path}".`);
    }
    normalized.add(clean);
  }

  if (paths.length > 0 && !normalized.has(ENTRY_FILE)) {
    errors.push(`Missing entry file "${ENTRY_FILE}" (it must default-export the App component).`);
  }
  return errors;
}

export function normalizeFiles(files: GeneratedFiles): GeneratedFiles {
  const out: GeneratedFiles = {};
  for (const [path, content] of Object.entries(files)) {
    const clean = normalizePath(path);
    if (clean) out[clean] = content;
  }
  return out;
}

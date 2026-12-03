/**
 * Vendors a curated set of shadcn/ui components (MIT) into `renderer/ui/` and writes the RAG
 * knowledge base for them (`data/kb/shadcn/*.md`) plus the lucide icon index
 * (`data/kb/lucide/icons.json`, ISC). The docs are built from the same source the renderer
 * bundles, so what the agent retrieves always matches what renders.
 *
 *   npm run vendor-ui            # fetch from the shadcn registry and rewrite both folders
 *
 * Only components that render meaningfully in a static screenshot are included (no dialogs,
 * popovers or menus), and only ones whose npm deps are installed here (cn, radix-ui,
 * class-variance-authority, lucide-react).
 */
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const UI_DIR = path.join(ROOT, "ui");
const KB_DIR = path.resolve(ROOT, "../data/kb");
const REGISTRY = "https://ui.shadcn.com/r/styles/new-york-v4";
const STYLE_PREFIX = "@/registry/new-york-v4/";
const ALLOWED_NPM = new Set(["cn", "radix-ui", "class-variance-authority", "lucide-react", "react"]);
const MAX_EXAMPLES = 4;

/** What each component looks like on screen and when to reach for it. This text is what visual
 * queries ("rounded pill label", "on/off toggle") match against, so it describes appearance. */
const COMPONENTS: Record<string, string> = {
  accordion:
    "Vertically stacked list of collapsible sections, each with a clickable header row and a chevron that rotates when open. Used for FAQs and settings groups. Rows are separated by thin bottom borders.",
  alert:
    "Bordered callout box with an optional leading icon, a bold title line and a description below. Used for notices, warnings and error messages inside a page. Variants: default (neutral) and destructive (red text).",
  avatar:
    "Small circular user picture. Shows an image, or a fallback with initials on a muted gray circle. Often grouped in overlapping stacks.",
  badge:
    "Small rounded pill label with short text, such as a status, tag, count or 'New'/'Popular'. Variants: default (dark solid), secondary (light gray), destructive (red), outline (border only).",
  breadcrumb:
    "Horizontal trail of links showing the page hierarchy, separated by small chevrons or slashes, with the current page as plain text at the end.",
  button:
    "Clickable button with text and/or an icon. Variants: default (dark solid), secondary (light gray), outline (white with border), ghost (no background), destructive (red), link (underlined text). Sizes: xs, sm, default, lg, icon.",
  "button-group":
    "Several buttons joined edge to edge into one segmented control with shared borders, such as a toolbar or split button.",
  card:
    "White rounded container with a thin border and subtle shadow, holding a header (title and description), content and an optional footer with actions. Used for pricing tiers, feature boxes, forms, stats and dashboards.",
  checkbox:
    "Small square box that shows a check mark when selected, usually next to a label. Used in forms, settings, task lists and terms acceptance.",
  empty:
    "Empty-state block: centered icon or illustration, a title, a short description and optional action buttons, shown when a list or page has no content.",
  field:
    "Form field layout: a label, the control (input, select, checkbox…), helper description and error text, arranged vertically or horizontally. FieldGroup and FieldSet group several fields.",
  input:
    "Single-line text box with a thin border and rounded corners, often with placeholder text. Used for email, search, names and other form values.",
  "input-group":
    "Text input with attached addons inside the same border: a leading icon (search, mail), trailing text, a button or a keyboard hint.",
  item:
    "List row with optional media (icon, avatar, image) on the left, a title and description in the middle and actions on the right. Used for settings rows, notifications, file lists.",
  kbd: "Keyboard key hint, such as ⌘K or Ctrl, shown as small text in a light rounded box.",
  label: "Text label for a form control, small and medium weight, placed above or beside the input.",
  "native-select":
    "Closed dropdown select box showing the current value and a small chevron on the right, built on the native HTML select element.",
  pagination:
    "Row of page links with previous and next buttons, numbered pages, the current page outlined, and an ellipsis for skipped pages.",
  progress: "Thin horizontal bar showing completion: a muted track with a dark filled portion.",
  "radio-group":
    "Vertical or horizontal list of round radio buttons with labels; exactly one option is selected (filled dot).",
  select:
    "Dropdown trigger box showing the selected value or a placeholder with a chevron on the right. In a screenshot only the closed trigger is visible.",
  separator: "Thin horizontal or vertical divider line between content.",
  skeleton: "Gray pulsing placeholder blocks used while content loads (lines of text, avatars, cards).",
  slider:
    "Horizontal track with a filled range and a round thumb handle, used to pick a value or range (price, volume).",
  spinner: "Small rotating circular loading indicator, often inside a button or next to text.",
  switch:
    "On/off toggle switch: a pill-shaped track with a round knob that slides right when on (dark track) and left when off (light track). Used for settings and the monthly/yearly billing toggle.",
  table:
    "Data table with a header row, body rows separated by thin borders, optional caption and footer. Used for invoices, user lists, comparisons.",
  tabs:
    "Row of tab triggers in a muted rounded container, the active tab shown as a white raised pill; the content of the active tab is shown below. Also used as a segmented control.",
  textarea: "Multi-line text box with a border and rounded corners, for messages and comments.",
  toggle: "Two-state button that looks pressed (muted background) when on, often icon-only, such as bold/italic.",
  "toggle-group":
    "Set of toggle buttons in a row where one or several can be pressed, such as text alignment or a view switcher.",
};

type RegistryFile = { path: string; content: string; type: string };
type RegistryItem = {
  name: string;
  type: string;
  dependencies?: string[];
  registryDependencies?: string[];
  files?: RegistryFile[];
};

async function fetchItem(name: string): Promise<RegistryItem> {
  const res = await fetch(`${REGISTRY}/${name}.json`);
  if (!res.ok) throw new Error(`registry ${name}: HTTP ${res.status}`);
  return (await res.json()) as RegistryItem;
}

/** Rewrites registry import paths to the ones generated code uses. */
function rewriteImports(code: string): string {
  return code
    .replaceAll(`"${STYLE_PREFIX}ui/`, `"@/components/ui/`)
    .replaceAll(`"${STYLE_PREFIX}lib/utils"`, `"@/lib/utils"`)
    .replaceAll(`from "cn"`, `from "@/lib/utils"`);
}

const importSpecs = (code: string) =>
  [...code.matchAll(/(?:from|import)\s+["']([^"']+)["']/g)].map((m) => m[1]!);

function packageOf(spec: string): string {
  if (spec.startsWith("@/")) return spec;
  const parts = spec.split("/");
  return spec.startsWith("@") ? parts.slice(0, 2).join("/") : parts[0]!;
}

/** True when every import in an example is something generated code may import too. */
function usable(code: string, vendored: Set<string>): boolean {
  return importSpecs(code).every((spec) => {
    if (spec === "@/lib/utils") return true;
    if (spec.startsWith("@/components/ui/")) return vendored.has(spec.slice("@/components/ui/".length));
    return ["react", "lucide-react"].includes(packageOf(spec));
  });
}

/** Exported names and cva variant options, read from the component source. */
function apiSummary(source: string): string {
  const lines: string[] = [];
  const exportBlock = source.match(/export\s*\{([^}]+)\}/);
  if (exportBlock) {
    const names = exportBlock[1]!.split(",").map((s) => s.trim()).filter(Boolean);
    lines.push(`Exports: ${names.join(", ")}`);
  }
  const variants = source.match(/variants:\s*\{([\s\S]*?)\n\s{4}\},?\n\s{4}defaultVariants/);
  if (variants) {
    for (const group of variants[1]!.matchAll(/\n\s{6}([\w-]+):\s*\{([\s\S]*?)\n\s{6}\}/g)) {
      const keys = [...group[2]!.matchAll(/\n\s{8}"?([\w-]+)"?:/g)].map((m) => m[1]);
      lines.push(`${group[1]} prop: ${keys.join(" | ")}`);
    }
  }
  const defaults = source.match(/defaultVariants:\s*\{([^}]*)\}/);
  if (defaults) lines.push(`Defaults: ${defaults[1]!.replace(/\s+/g, " ").trim()}`);
  return lines.join("\n");
}

const title = (name: string) =>
  name
    .split("-")
    .map((w) => w[0]!.toUpperCase() + w.slice(1))
    .join(" ");

function componentDoc(name: string, source: string, examples: { name: string; code: string }[]) {
  const exportsLine = source.match(/export\s*\{([^}]+)\}/)?.[1]?.split(",").map((s) => s.trim()).filter(Boolean) ?? [];
  const importLine = `import { ${exportsLine.filter((e) => !/Variants$|Style$/.test(e)).join(", ")} } from "@/components/ui/${name}"`;
  const parts = [
    "---",
    "library: shadcn",
    `component: ${name}`,
    "---",
    `# ${title(name)}`,
    "",
    COMPONENTS[name]!,
    "",
    "## Usage",
    "",
    "```tsx",
    importLine,
    "```",
    "",
    apiSummary(source),
    "",
    "## Source",
    "",
    "Default classes matter for pixel accuracy: override them with `className` (merged with `cn`, so later classes win).",
    "",
    "```tsx",
    source.trim(),
    "```",
  ];
  for (const ex of examples) {
    parts.push("", `## Example: ${ex.name}`, "", "```tsx", ex.code.trim(), "```");
  }
  return parts.join("\n") + "\n";
}

function lucideExports(): Set<string> {
  // The ESM entry re-exports every icon by name; read the names without importing React.
  const typesPath = require.resolve("lucide-react").replace(/dist\/.*$/, "dist/lucide-react.d.ts");
  const dts = readFileSync(typesPath, "utf8");
  return new Set([...dts.matchAll(/declare const (\w+): LucideIcon/g)].map((m) => m[1]!));
}

async function main() {
  // Resolve the component set, including registry dependencies (field → label, separator…).
  const items = new Map<string, RegistryItem>();
  const queue = Object.keys(COMPONENTS);
  while (queue.length) {
    const name = queue.shift()!;
    if (items.has(name)) continue;
    const item = await fetchItem(name);
    const npm = (item.dependencies ?? []).filter((d) => !ALLOWED_NPM.has(packageOf(d)));
    if (npm.length) throw new Error(`${name} needs packages that are not installed: ${npm.join(", ")}`);
    items.set(name, item);
    for (const dep of item.registryDependencies ?? []) {
      const depName = dep.replace(/^.*\//, "").replace(/\.json$/, "");
      if (depName !== "utils" && !items.has(depName)) {
        if (!COMPONENTS[depName]) throw new Error(`${name} depends on ${depName}, which has no description`);
        queue.push(depName);
      }
    }
  }
  const vendored = new Set(items.keys());

  // ui/theme.css is hand-written (see its header), so only the generated folders are replaced.
  rmSync(path.join(UI_DIR, "components"), { recursive: true, force: true });
  rmSync(path.join(UI_DIR, "lib"), { recursive: true, force: true });
  mkdirSync(path.join(UI_DIR, "components/ui"), { recursive: true });
  mkdirSync(path.join(UI_DIR, "lib"), { recursive: true });
  writeFileSync(path.join(UI_DIR, "lib/utils.ts"), 'export { cn } from "cn"\n');

  const registry = (await (await fetch(`${REGISTRY}/registry.json`)).json()) as { items: RegistryItem[] };
  const exampleNames = registry.items.filter((i) => i.type === "registry:example").map((i) => i.name);

  const shadcnKb = path.join(KB_DIR, "shadcn");
  rmSync(shadcnKb, { recursive: true, force: true });
  mkdirSync(shadcnKb, { recursive: true });

  for (const [name, item] of [...items].sort()) {
    const source = rewriteImports(item.files![0]!.content);
    const bad = importSpecs(source).filter(
      (s) => !s.startsWith("@/") && !ALLOWED_NPM.has(packageOf(s)),
    );
    if (bad.length) throw new Error(`${name} imports ${bad.join(", ")}`);
    writeFileSync(path.join(UI_DIR, "components/ui", `${name}.tsx`), source);

    const examples: { name: string; code: string }[] = [];
    const candidates = exampleNames.filter((e) => e === `${name}-demo` || e.startsWith(`${name}-`));
    // The demo first, then the others in registry order; skip ones that belong to a longer
    // component name (button-group-* is not a button example).
    const longer = [...vendored].filter((v) => v !== name && v.startsWith(`${name}-`));
    for (const ex of candidates.sort((a, b) => Number(b.endsWith("-demo")) - Number(a.endsWith("-demo")))) {
      if (examples.length >= MAX_EXAMPLES) break;
      if (longer.some((l) => ex.startsWith(`${l}-`) || ex === l)) continue;
      const code = rewriteImports((await fetchItem(ex)).files?.[0]?.content ?? "");
      if (code && usable(code, vendored)) examples.push({ name: ex, code });
    }
    writeFileSync(path.join(shadcnKb, `${name}.md`), componentDoc(name, source, examples));
    console.log(`${name}: ${examples.length} examples`);
  }

  // Lucide icon index: export name + search tags, only for icons lucide-react actually exports.
  const tags = JSON.parse(
    readFileSync(path.join(path.dirname(require.resolve("lucide-static/package.json")), "tags.json"), "utf8"),
  ) as Record<string, string[]>;
  const exported = lucideExports();
  const icons = Object.entries(tags)
    .map(([kebab, t]) => ({ name: title(kebab).replaceAll(" ", ""), kebab, tags: t }))
    .filter((i) => exported.has(i.name));
  mkdirSync(path.join(KB_DIR, "lucide"), { recursive: true });
  writeFileSync(path.join(KB_DIR, "lucide/icons.json"), JSON.stringify(icons, null, 0) + "\n");
  console.log(`lucide: ${icons.length} icons (of ${Object.keys(tags).length} tagged)`);
}

await main();

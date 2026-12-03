import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

/** Tailwind v4 browser build, inlined so rendering needs no network access. */
const TAILWIND_BROWSER_JS = readFileSync(require.resolve("@tailwindcss/browser"), "utf8");

/** shadcn/ui theme (CSS variables, color mapping, variants) for the vendored components. */
const THEME_CSS = readFileSync(new URL("../ui/theme.css", import.meta.url), "utf8");

/** Prevents "</script>" inside inlined JS from closing the script tag early. */
function inlineScript(js: string): string {
  return js.replace(/<\/script/gi, "<\\/script");
}

/** A self-contained HTML document: Tailwind + bundled app, no external requests. Transitions and
 * animations are off so a screenshot never catches a color mid-fade. */
export function buildHtml(bundleJs: string): string {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:;" />
<script>${inlineScript(TAILWIND_BROWSER_JS)}</script>
<style type="text/tailwindcss">${THEME_CSS.replace(/<\/style/gi, "<\\/style")}</style>
<style>html,body{margin:0;padding:0}*,*::before,*::after{transition:none!important;animation:none!important;caret-color:transparent}</style>
</head>
<body>
<div id="root"></div>
<script>${inlineScript(bundleJs)}</script>
</body>
</html>`;
}

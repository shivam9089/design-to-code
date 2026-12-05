import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

/** Tailwind v4 browser build, inlined so rendering needs no network access. */
const TAILWIND_BROWSER_JS = readFileSync(require.resolve("@tailwindcss/browser"), "utf8");

/** shadcn/ui theme (CSS variables, color mapping, variants) for the vendored components. */
export const THEME_CSS = readFileSync(new URL("../ui/theme.css", import.meta.url), "utf8");

/** Prevents "</script>" inside inlined JS from closing the script tag early. */
function inlineScript(js: string): string {
  return js.replace(/<\/script/gi, "<\\/script");
}

export const MAX_THEME_CSS = 20_000;

/**
 * Checks design-system CSS before it is inlined after the base theme. The backend builds it from
 * validated tokens; this is a second line of defence: no markup, no imports, no URLs (the page's
 * CSP blocks network requests anyway). Returns an error message, or null when it is acceptable.
 */
export function checkThemeCss(css: string): string | null {
  if (css.length > MAX_THEME_CSS) return "theme_css is too long.";
  if (/[<>\\]/.test(css)) return "theme_css may not contain <, > or backslashes.";
  if (/@import|url\s*\(|expression\s*\(/i.test(css)) {
    return "theme_css may not use @import, url() or expression().";
  }
  return null;
}

/** A self-contained HTML document: Tailwind + bundled app, no external requests. Transitions and
 * animations are off so a screenshot never catches a color mid-fade. `themeCss` (a design
 * system's tokens) goes after the base theme, so it overrides its variables. */
export function buildHtml(bundleJs: string, themeCss = ""): string {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Generated UI</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:;" />
<script>${inlineScript(TAILWIND_BROWSER_JS)}</script>
<style type="text/tailwindcss">${THEME_CSS.replace(/<\/style/gi, "<\\/style")}
${themeCss}</style>
<style>html,body{margin:0;padding:0}*,*::before,*::after{transition:none!important;animation:none!important;caret-color:transparent}</style>
</head>
<body>
<div id="root"></div>
<script>${inlineScript(bundleJs)}</script>
</body>
</html>`;
}

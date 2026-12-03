# Design systems

Upload one in the app (Library → Add a design system) or install a sample from this folder
(`acme/`, one click in the Library). A run that uses a design system:

- renders with its **tokens** as Tailwind theme values, so the generated code can use
  `bg-brand-600`, `text-ink-900`, `rounded-card`, `shadow-card`;
- restyles the vendored **shadcn/ui** components through the `semantic` variables;
- gets its **components** mounted next to `App.tsx` as `./ds/<Name>` and described in the prompt;
- maps each color in the screenshot to the nearest token (CIEDE2000) and reports how much of the
  generated code uses tokens ("token use" in the Context tab).

## `tokens.json`

```json
{
  "name": "Acme",
  "color": {
    "brand": { "50": "#f0fdfa", "600": "#0d9488" },
    "accent": { "$type": "color", "$value": "#f59e0b" },
    "surface": "#ffffff"
  },
  "semantic": { "primary": "brand.600", "background": "{color.surface}", "radius": "0.75rem" },
  "font":   { "sans": "Inter, ui-sans-serif, system-ui, sans-serif" },
  "radius": { "card": "16px" },
  "text":   { "display": "44px" },
  "shadow": { "card": "0 1px 2px rgb(28 25 23 / 0.06)" }
}
```

| Key | Becomes | Values allowed |
|---|---|---|
| `color` (nested) | `--color-brand-600` → `bg-brand-600`, `text-…`, `border-…` | hex, `rgb()`, `hsl()`, `oklch()` |
| `semantic` | shadcn/ui variables (`--primary`, `--background`, `--border`, `--radius`, …) | a color token reference (`brand.600`, `{color.brand.600}`) or a color; `radius` takes a length |
| `font` | `--font-sans` → `font-sans` | family names, commas, quotes |
| `radius` | `--radius-card` → `rounded-card` | `px`, `rem`, `em` |
| `text` | `--text-display` → `text-display` | `px`, `rem`, `em` |
| `shadow` | `--shadow-card` → `shadow-card` | lengths, colors, commas (no `url()`) |

- Token names: lowercase letters, digits and dashes. A `DEFAULT` key names its parent group.
- Leaves may be plain strings or W3C design-token objects (`{"$value": …}`); `$type` and
  `$description` are ignored.
- Every value is validated because it ends up in CSS inside the render sandbox; the renderer also
  rejects `<`, `>`, backslashes, `@import` and `url()`.
- Web fonts are not loaded (the sandbox has no network access); the browser falls back along the
  font stack.

## Components (optional)

`.tsx` / `.ts` files, up to 25, 100 KB each. They may import `react`, `lucide-react`,
`@/components/ui/<name>`, `@/lib/utils` and each other (`./Pill`). Start each file with a
`/** … */` comment: it is what the agent reads to decide when to use the component, along with
the exported name and the `…Props` type.

They run only inside the render sandbox, under the same import policy as generated code.

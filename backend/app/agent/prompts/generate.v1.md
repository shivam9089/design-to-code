Write the React component that reproduces this screenshot.

Viewport: ${width}×${height} CSS pixels. The root element must fill exactly this area, for example `<div className="relative w-[${width}px] h-[${height}px] overflow-hidden …">`.

Design analysis from an earlier step. Where it disagrees with the image, trust the image:
<analysis>
${analysis_json}
</analysis>

Requirements:
- One file, `App.tsx`, with `export default function App()`. Helper components may live in the same file.
- TypeScript and React 19 function components.
- Styling: Tailwind CSS v4 utility classes only. No CSS files, `<style>` tags, or inline style objects unless there is no utility for it. Use arbitrary values for exact colors and sizes, such as `text-[#1f2937]`, `w-[312px]`, `gap-[18px]`.
- Imports: only from "react", and only if needed. No other packages.
- No network access: no external images, fonts or scripts. Draw icons and logos as inline SVG. Replace photos and illustrations with a placeholder block of the same size and dominant color.
- Fonts: use the system font stack (`font-sans`) unless the design is clearly serif or monospace.
- Static markup: no data fetching, timers or randomness.
- Reproduce every visible text string exactly.

Output only the code, in a single ```tsx fenced block, with nothing before or after it.

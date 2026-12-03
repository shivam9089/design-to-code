Write the React component that reproduces this screenshot.

Viewport: ${width}×${height} CSS pixels. The root element must fill exactly this area, for example `<div className="relative w-[${width}px] h-[${height}px] overflow-hidden …">`.

Design analysis from an earlier step. Where it disagrees with the image, trust the image:
<analysis>
${analysis_json}
</analysis>

${clarifications}

${tokens}

${examples}

${context}

Requirements:
- One file, `App.tsx`, with `export default function App()`. Helper components may live in the same file.
- TypeScript and React 19 function components.
${styling_rule}
${imports_rule}
- No network access: no external images, fonts or scripts. Replace photos and illustrations with a placeholder block of the same size and dominant color.
- Fonts: use the system font stack (`font-sans`) unless the design is clearly serif or monospace.
- Static markup: no data fetching, timers or randomness.
- Reproduce every visible text string exactly.

Output only the code, in a single ```tsx fenced block, with nothing before or after it.

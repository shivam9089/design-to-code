Compare two screenshots of the same ${width}×${height} viewport:
- Image 1: the ORIGINAL design (the target).
- Image 2: the RENDER of the current generated code.

A pixel diff flagged these areas as the most different (x, y, width, height as fractions of the screenshot; SSIM 1 = identical):
<diff_regions>
${regions}
</diff_regions>
Use them as hints. Also look for problems the pixel diff can't see, such as wrong text, wrong font weight, or a missing element.

Return:
- `similarity`: from 0 to 1, how close the render looks to the original to a careful human reviewer. 1 = indistinguishable; 0.9 = only small spacing or color differences; 0.7 = the same layout with clearly visible differences; 0.5 or less = major layout problems or missing sections.
- `summary`: one or two sentences.
- `issues`: at most ${max_issues}, most important first (judge by how visible the difference is and how much area it affects). For each issue:
  - `region`: where it is in the ORIGINAL, as fractions (x, y, width, height).
  - `observed` and `expected`: what the render shows versus the original, with measurements where you can estimate them (px, colors as hex).
  - `fix`: a concrete Tailwind or markup change, e.g. "set the card grid to max-w-[1040px] mx-auto" or "use bg-[#f8fafc] on the page root".

Only report real differences. If the render matches, return an empty `issues` list.

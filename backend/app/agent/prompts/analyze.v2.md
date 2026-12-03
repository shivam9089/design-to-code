Analyze this UI screenshot so that a developer could rebuild it accurately without seeing it.

The page will be rebuilt at a viewport of ${width}×${height} CSS pixels. Give every size (font sizes, line heights, spacing, widths) in CSS pixels at that viewport, even though the image you see may be scaled. Bounding boxes are fractions (0–1) of the full image.

Cover:
- the page type and overall layout: containers, max widths, columns, alignment
- every visual section from top to bottom: its purpose, layout, components, all visible text, and its bounding box. Name components by what they are and look like, such as "pricing card", "monthly/yearly toggle switch", "outline button", "status badge", "email input"; these names are used to look up matching UI components
- the color palette as hex values, with where each color is used, plus the page background
- typography: sizes, weights, line heights, and the likely font family category
- spacing rhythm, border radii, borders and shadows
- every distinct icon, described by what it depicts rather than its meaning, such as "check mark", "magnifying glass", "arrow pointing right", "shopping cart"; leave the list empty if there are none
- anything ambiguous, such as unclear icons, cropped content, or elements whose role is uncertain

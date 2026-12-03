"""Turns the knowledge base in `data/kb/` into chunks.

- `shadcn/<component>.md`: front matter (library, component), an intro, then `## ` sections
  (Usage, Source, Example: …). One chunk per section. Every chunk starts with the component's
  title and description, so it can be matched and understood on its own.
- `lucide/icons.json`: one chunk per icon (export name + search tags).
"""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Chunk:
    id: str  # stable: "shadcn/button#usage", "lucide/shopping-cart"
    library: str  # "shadcn" | "lucide"
    component: str  # "button" | icon export name, e.g. "ShoppingCart"
    section: str  # "usage" | "source" | "example" | "icon"
    title: str
    content: str

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(f"{self.title}\n{self.content}".encode()).hexdigest()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _front_matter(text: str) -> tuple[dict[str, str], str]:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}, text
    meta = dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)
    return {k.strip(): v.strip() for k, v in meta.items()}, text[m.end() :]


def markdown_chunks(path: Path) -> list[Chunk]:
    meta, body = _front_matter(path.read_text(encoding="utf-8"))
    library = meta.get("library", path.parent.name)
    component = meta.get("component", path.stem)

    parts = re.split(r"^## +(.+)$", body, flags=re.M)
    intro = parts[0].strip()
    heading = re.search(r"^# +(.+)$", intro, re.M)
    name = heading.group(1).strip() if heading else component
    description = re.sub(r"^# +.+$", "", intro, flags=re.M).strip()

    chunks: list[Chunk] = []
    for title, content in zip(parts[1::2], parts[2::2], strict=True):
        section_title = title.strip()
        kind = section_title.split(":", 1)[0].strip().lower()
        section = kind if kind in ("usage", "source", "example") else _slug(kind)
        chunks.append(
            Chunk(
                id=f"{library}/{component}#{_slug(section_title)}",
                library=library,
                component=component,
                section=section,
                title=f"{name} ({library}): {section_title}",
                content=f"{description}\n\n{content.strip()}",
            )
        )
    return chunks


def icon_chunks(path: Path) -> list[Chunk]:
    icons = json.loads(path.read_text(encoding="utf-8"))
    return [
        Chunk(
            id=f"lucide/{icon['kebab']}",
            library="lucide",
            component=icon["name"],
            section="icon",
            title=f"{icon['name']} icon ({icon['kebab'].replace('-', ' ')})",
            content=f"lucide-react icon `{icon['name']}`. Looks like / used for: "
            + ", ".join(icon["tags"]),
        )
        for icon in icons
    ]


def load_kb(kb_dir: Path, libraries: set[str] | None = None) -> list[Chunk]:
    chunks: list[Chunk] = []
    for md in sorted(kb_dir.glob("*/*.md")):
        if md.name.lower() == "readme.md":
            continue
        if libraries is None or md.parent.name in libraries:
            chunks.extend(markdown_chunks(md))
    icons = kb_dir / "lucide" / "icons.json"
    if icons.exists() and (libraries is None or "lucide" in libraries):
        chunks.extend(icon_chunks(icons))
    ids = [c.id for c in chunks]
    if len(ids) != len(set(ids)):
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        raise ValueError(f"Duplicate chunk ids in the knowledge base: {dupes[:5]}")
    return chunks

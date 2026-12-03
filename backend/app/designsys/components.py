"""A design system's own React components: upload checks, and chunks for retrieval.

Uploaded files are mounted next to the generated code as `ds/<File>.tsx`, so generated code
imports them with `import { PlanCard } from "./ds/PlanCard"`. They run only inside the render
sandbox, under the same import policy as generated code; the checks here just fail early with
a clear message.
"""

import re

from app.designsys.tokens import DesignTokens
from app.rag.chunking import Chunk

MOUNT_DIR = "ds"
MAX_FILES = 25
MAX_FILE_BYTES = 100_000
FILE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,60}\.(tsx|ts)$")
IMPORT_RE = re.compile(
    r"""(?:import|export)\s[^'";]*?from\s+['"]([^'"]+)['"]|import\s+['"]([^'"]+)['"]"""
)
ALLOWED_IMPORT_RE = re.compile(
    r"^(react|react/jsx-runtime|lucide-react|@/lib/utils|@/components/ui/[a-z0-9-]+|\./[A-Za-z0-9_-]+)$"
)
EXPORT_RE = re.compile(
    r"export\s+(?:default\s+)?(?:function|const|class|let)\s+([A-Z][A-Za-z0-9_]*)"
)
EXPORT_LIST_RE = re.compile(r"export\s*\{([^}]*)\}")
DOC_RE = re.compile(r"/\*\*(.*?)\*/", re.S)
PROPS_RE = re.compile(r"((?:export\s+)?(?:interface|type)\s+\w*Props\b[^{=]*[{=][^}]*\}?)", re.S)


class ComponentError(ValueError):
    pass


def library_id(ds_id: str) -> str:
    return f"ds:{ds_id}"


def check_files(files: dict[str, str]) -> None:
    if len(files) > MAX_FILES:
        raise ComponentError(f"Too many component files ({len(files)} > {MAX_FILES}).")
    for name, source in files.items():
        if not FILE_RE.match(name):
            raise ComponentError(
                f"'{name}': component files must be .tsx or .ts with a simple name (Button.tsx)."
            )
        if len(source.encode()) > MAX_FILE_BYTES:
            raise ComponentError(f"'{name}' is larger than {MAX_FILE_BYTES // 1000} KB.")
        for m in IMPORT_RE.finditer(source):
            spec = m.group(1) or m.group(2)
            if not ALLOWED_IMPORT_RE.match(spec):
                raise ComponentError(
                    f"'{name}' imports '{spec}'. Design-system components may import react, "
                    "lucide-react, @/components/ui/<name>, @/lib/utils and each other (./Name)."
                )
        if not exports(source):
            raise ComponentError(f"'{name}' has no exported component (export function Name…).")


def exports(source: str) -> list[str]:
    names = EXPORT_RE.findall(source)
    for group in EXPORT_LIST_RE.findall(source):
        for part in group.split(","):
            name = part.split(" as ")[-1].strip()
            if re.match(r"^[A-Z]\w*$", name):
                names.append(name)
    return list(dict.fromkeys(names))


def mounted(files: dict[str, str]) -> dict[str, str]:
    """File map entries to add to the generated files when rendering."""
    return {f"{MOUNT_DIR}/{name}": source for name, source in files.items()}


def _stem(name: str) -> str:
    return name.rsplit(".", 1)[0]


def description(source: str) -> str:
    """The leading /** … */ doc comment, as plain text ("" when there is none)."""
    doc = DOC_RE.search(source)
    if not doc:
        return ""
    return " ".join(re.sub(r"^\s*\*\s?", "", doc.group(1), flags=re.M).split())


def words(stem: str) -> str:
    """ "StatCard" → "Stat Card", so keyword search matches "card"."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", stem).replace("-", " ").replace("_", " ")


def usage(name: str, source: str) -> str:
    stem = _stem(name)
    names = exports(source)
    doc = DOC_RE.search(source)
    description = re.sub(r"^\s*\*\s?", "", doc.group(1), flags=re.M).strip() if doc else ""
    props = PROPS_RE.search(source)
    lines = [
        f'```tsx\nimport {{ {", ".join(names)} }} from "./{MOUNT_DIR}/{stem}"\n```',
    ]
    if description:
        lines.append(description)
    if props:
        lines.append(f"Props:\n```ts\n{props.group(1).strip()}\n```")
    return "\n\n".join(lines)


def chunks(ds_id: str, tokens: DesignTokens, files: dict[str, str]) -> list[Chunk]:
    lib = library_id(ds_id)
    out: list[Chunk] = []
    for name, source in sorted(files.items()):
        stem = _stem(name)
        names = ", ".join(exports(source))
        about = description(source)
        title = f"{stem} ({words(stem)}, {tokens.name} design-system component: {names})"
        if about:
            title += f": {about[:200]}"
        out.append(
            Chunk(
                id=f"{lib}/{stem}#usage",
                library=lib,
                component=stem,
                section="usage",
                title=title,
                content=usage(name, source),
            )
        )
        out.append(
            Chunk(
                id=f"{lib}/{stem}#source",
                library=lib,
                component=stem,
                section="source",
                title=title,
                content=f"Source of ./{MOUNT_DIR}/{stem}:\n```tsx\n{source.strip()}\n```",
            )
        )
    # One record per token group, so a test search ("brand color", "heading font") finds them.
    for group in ("color", "font", "radius", "text", "shadow"):
        items = getattr(tokens, group)
        if items:
            out.append(
                Chunk(
                    id=f"{lib}/tokens#{group}",
                    library=lib,
                    component=f"tokens-{group}",
                    section="tokens",
                    title=f"{tokens.name} {group} tokens",
                    content="\n".join(f"{group}-{n}: {v}" for n, v in items.items()),
                )
            )
    return out

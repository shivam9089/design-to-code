"""The `retrieve` step: turns the layout analysis into search queries and assembles the
retrieved docs into prompt context (PLAN.md §8.2).

- One query per distinct component the analysis lists ("billing toggle", "plan card") →
  shadcn/ui docs. A component is used when it is the best hit for a query and the reranker
  considers it relevant.
- One query per described icon ("check mark") → lucide-react icon names.
- Context: for each chosen component its usage (import + props) and source (default classes,
  which matter for pixel accuracy), then the best-matching example while the budget lasts.
- With a design system selected, its own components (library `ds:<id>`) are searched in the
  same query and preferred over shadcn/ui when they score nearly as well (DS_PREFERENCE).
"""

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.agent.schemas import LayoutAnalysis
from app.designsys.components import usage as ds_usage
from app.rag.search import Hit, HybridSearch, Mode
from app.rag.store import ChunkStore

MAX_COMPONENT_QUERIES = 10
MAX_ICON_QUERIES = 12
HITS_PER_QUERY = 3
ICONS_PER_QUERY = 3
# ms-marco cross-encoder logits for short visual phrases vs component docs: good matches score
# from about -5 ("Enterprise Card" → card) to +6, unrelated ones -6 to -11 ("Main Headline").
# The scale is not well calibrated for this task, so the cut is permissive: a near miss costs
# some prompt tokens, a dropped component costs accuracy. Tuned on the probes in PROGRESS.md.
MIN_RERANK_SCORE = -5.0
# A design-system component wins over a better-scoring shadcn/ui one within this many logits:
# the user's own component already carries their styling.
DS_PREFERENCE = 2.0

if TYPE_CHECKING:
    from app.designsys.service import DesignSystem


@dataclass
class Query:
    text: str
    kind: str  # "component" | "icon"


def build_queries(analysis: LayoutAnalysis) -> list[Query]:
    seen: set[str] = set()
    components: list[Query] = []
    for section in analysis.sections:
        for name in section.components:
            key = name.strip().lower()
            if key and key not in seen:
                seen.add(key)
                components.append(Query(name.strip(), "component"))
    icons: list[Query] = []
    for icon in analysis.icons:
        key = icon.strip().lower()
        if key and key not in seen:
            seen.add(key)
            icons.append(Query(icon.strip(), "icon"))
    return components[:MAX_COMPONENT_QUERIES] + icons[:MAX_ICON_QUERIES]


def _body(hit_content: str) -> str:
    """Chunk content without the component description that every chunk repeats."""
    parts = hit_content.split("\n\n", 1)
    return parts[1] if len(parts) == 2 else hit_content


class RagService:
    def __init__(
        self, store: ChunkStore, search: HybridSearch, *, budget_chars: int, mode: Mode = "rerank"
    ):
        self.store = store
        self.search = search
        self.budget_chars = budget_chars
        self.mode = mode
        self._catalog: list[str] | None = None

    async def chunk_count(self) -> int:
        return await self.store.count()

    async def catalog(self) -> list[str]:
        """Every vendored component name (from the usage chunks)."""
        if self._catalog is None:
            self._catalog = await self.store.components("shadcn")
        return self._catalog

    async def retrieve(
        self, analysis: LayoutAnalysis, design_system: "DesignSystem | None" = None
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        queries = build_queries(analysis)
        ds_lib = design_system.library if design_system else None
        results: list[dict[str, Any]] = []
        # (library, component) → {score, queries, example}
        chosen: dict[tuple[str, str], dict[str, Any]] = {}
        icons: list[dict[str, Any]] = []

        for q in queries:
            if q.kind == "component":
                libs = ["shadcn", ds_lib] if ds_lib else ["shadcn"]
                k = HITS_PER_QUERY + (2 if ds_lib else 0)
            else:
                libs, k = ["lucide"], ICONS_PER_QUERY
            hits = await self.search.search(q.text, k=k, libraries=libs, mode=self.mode)
            hits = [h for h in hits if h.section != "tokens"]
            results.append({"query": q.text, "kind": q.kind, "hits": [_hit_info(h) for h in hits]})
            relevant = [h for h in hits if self.mode != "rerank" or h.score >= MIN_RERANK_SCORE]
            if not relevant:
                continue
            if q.kind == "icon":
                icons.append({"query": q.text, "names": [h.component for h in relevant]})
                continue
            top = relevant[0]
            ds_hit = next((h for h in relevant if h.library == ds_lib), None) if ds_lib else None
            if ds_hit and (self.mode != "rerank" or ds_hit.score >= top.score - DS_PREFERENCE):
                top = ds_hit
            entry = chosen.setdefault(
                (top.library, top.component), {"score": top.score, "queries": [], "example": None}
            )
            entry["score"] = max(entry["score"], top.score)
            entry["queries"].append(q.text)
            example = next(
                (
                    h
                    for h in relevant
                    if h.component == top.component
                    and h.library == top.library
                    and h.section == "example"
                ),
                None,
            )
            if example and not entry["example"]:
                entry["example"] = example.id

        components = sorted(chosen.items(), key=lambda kv: -kv[1]["score"])
        context = await self._assemble(components, icons, design_system)
        return {
            "mode": self.mode,
            "queries": results,
            "components": [
                {
                    "name": name,
                    "library": "ds" if lib.startswith("ds:") else lib,
                    "score": round(e["score"], 3),
                    "queries": e["queries"],
                }
                for (lib, name), e in components
            ],
            "icons": icons,
            "context": context,
            "chars": len(context),
            "ms": int((time.perf_counter() - t0) * 1000),
        }

    async def _assemble(
        self,
        components: list[tuple[tuple[str, str], dict[str, Any]]],
        icons: list[dict[str, Any]],
        design_system: "DesignSystem | None" = None,
    ) -> str:
        keys = [key for key, _ in components]
        ids = [f"{lib}/{n}#{s}" for lib, n in keys for s in ("usage", "source")]
        ids += [e["example"] for _, e in components if e["example"]]
        rows = await self.store.get(ids)

        catalog = await self.catalog()
        head = [
            "## UI library in the sandbox",
            "These shadcn/ui components are installed (neutral theme) and can be imported from "
            "`@/components/ui/<name>`: " + ", ".join(catalog) + ".",
            "`cn` (class merging) comes from `@/lib/utils`. Icons come from `lucide-react`.",
        ]
        if design_system and design_system.files:
            # Every design-system component's usage goes in, not only retrieved ones: the
            # library is small (≤ 25 files), and matching short phrases ("metric card") to it
            # is unreliable with the local models (PROGRESS.md, Phase 5). The generating model
            # sees the screenshot and picks; retrieval adds the full source of strong matches.
            head += [
                "",
                f'## Design-system components ("{design_system.name}")',
                "Mounted next to App.tsx and styled with the design system's tokens. Use them "
                "where they match the design:",
            ]
            for name, src in sorted(design_system.files.items()):
                head += ["", f"### {name.rsplit('.', 1)[0]}", ds_usage(name, src)]
        if icons:
            head += ["", "## Icons matching the design (lucide-react)"]
            head += [f'- "{i["query"]}": {", ".join(i["names"])}' for i in icons]

        # Fill in priority order (usage for all, then sources, then examples) within budget.
        # The catalog and icon lines always go in; they are short and the most useful part.
        section_header = "\n## Retrieved component docs"
        headers = {
            (lib, name): (
                f"\n### {name} ({'design-system component, ' if lib.startswith('ds:') else ''}"
                f"matches {', '.join(repr(q) for q in e['queries'])})\n"
            )
            for (lib, name), e in components
        }
        blocks: dict[tuple[str, str], list[str]] = {key: [] for key in keys}
        used = len("\n".join(head)) + len(section_header) + 160
        plan = [(key, f"{key[0]}/{key[1]}#usage") for key in keys if not key[0].startswith("ds:")]
        plan += [(key, f"{key[0]}/{key[1]}#source") for key in keys]
        plan += [(key, e["example"]) for key, e in components if e["example"]]
        for key, cid in plan:
            row = rows.get(cid)
            if row is None:
                continue
            # shadcn chunks repeat the component description; design-system chunks do not.
            plain = cid.endswith("#usage") or row.library.startswith("ds:")
            text = row.content if plain else _body(row.content)
            cost = len(text) + 2 + (0 if blocks[key] else len(headers[key]) + 1)
            if used + cost > self.budget_chars:
                continue
            blocks[key].append(text)
            used += cost

        body: list[str] = []
        if any(blocks.values()):
            body.append(section_header)
            body.append(
                "Retrieved automatically from the component names in the analysis, so some may "
                "be near misses: use a component only where it fits the design."
            )
            for key in keys:
                if blocks[key]:
                    body.append(headers[key])
                    body.append("\n\n".join(blocks[key]))
        return "\n".join(head + body).strip()


def _hit_info(h: Hit) -> dict[str, Any]:
    return {
        "id": h.id,
        "component": h.component,
        "section": h.section,
        "score": round(h.score, 4),
        "ranks": h.ranks,
    }

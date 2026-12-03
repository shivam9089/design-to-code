"""The `retrieve` step: turns the layout analysis into search queries and assembles the
retrieved docs into prompt context (PLAN.md §8.2).

- One query per distinct component the analysis lists ("billing toggle", "plan card") →
  shadcn/ui docs. A component is used when it is the best hit for a query and the reranker
  considers it relevant.
- One query per described icon ("check mark") → lucide-react icon names.
- Context: for each chosen component its usage (import + props) and source (default classes,
  which matter for pixel accuracy), then the best-matching example while the budget lasts.
"""

import time
from dataclasses import dataclass
from typing import Any

from app.agent.schemas import LayoutAnalysis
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

    async def retrieve(self, analysis: LayoutAnalysis) -> dict[str, Any]:
        t0 = time.perf_counter()
        queries = build_queries(analysis)
        results: list[dict[str, Any]] = []
        chosen: dict[str, dict[str, Any]] = {}  # component → {score, queries, example}
        icons: list[dict[str, Any]] = []

        for q in queries:
            libs = ["shadcn"] if q.kind == "component" else ["lucide"]
            k = HITS_PER_QUERY if q.kind == "component" else ICONS_PER_QUERY
            hits = await self.search.search(q.text, k=k, libraries=libs, mode=self.mode)
            results.append({"query": q.text, "kind": q.kind, "hits": [_hit_info(h) for h in hits]})
            relevant = [h for h in hits if self.mode != "rerank" or h.score >= MIN_RERANK_SCORE]
            if not relevant:
                continue
            if q.kind == "icon":
                icons.append({"query": q.text, "names": [h.component for h in relevant]})
                continue
            top = relevant[0]
            entry = chosen.setdefault(
                top.component, {"score": top.score, "queries": [], "example": None}
            )
            entry["score"] = max(entry["score"], top.score)
            entry["queries"].append(q.text)
            example = next(
                (h for h in relevant if h.component == top.component and h.section == "example"),
                None,
            )
            if example and not entry["example"]:
                entry["example"] = example.id

        components = sorted(chosen.items(), key=lambda kv: -kv[1]["score"])
        context = await self._assemble(components, icons)
        return {
            "mode": self.mode,
            "queries": results,
            "components": [
                {"name": name, "score": round(e["score"], 3), "queries": e["queries"]}
                for name, e in components
            ],
            "icons": icons,
            "context": context,
            "chars": len(context),
            "ms": int((time.perf_counter() - t0) * 1000),
        }

    async def _assemble(
        self, components: list[tuple[str, dict[str, Any]]], icons: list[dict[str, Any]]
    ) -> str:
        names = [n for n, _ in components]
        ids = [f"shadcn/{n}#{s}" for n in names for s in ("usage", "source")]
        ids += [e["example"] for _, e in components if e["example"]]
        rows = await self.store.get(ids)

        catalog = await self.catalog()
        head = [
            "## UI library in the sandbox",
            "These shadcn/ui components are installed (neutral theme) and can be imported from "
            "`@/components/ui/<name>`: " + ", ".join(catalog) + ".",
            "`cn` (class merging) comes from `@/lib/utils`. Icons come from `lucide-react`.",
        ]
        if icons:
            head += ["", "## Icons matching the design (lucide-react)"]
            head += [f'- "{i["query"]}": {", ".join(i["names"])}' for i in icons]

        # Fill in priority order (usage for all, then sources, then examples) within budget.
        # The catalog and icon lines always go in; they are short and the most useful part.
        section_header = "\n## Retrieved component docs"
        headers = {
            name: f"\n### {name} (matches {', '.join(repr(q) for q in e['queries'])})\n"
            for name, e in components
        }
        blocks: dict[str, list[str]] = {n: [] for n in names}
        used = len("\n".join(head)) + len(section_header) + 160
        plan = [(n, f"shadcn/{n}#usage") for n in names]
        plan += [(n, f"shadcn/{n}#source") for n in names]
        plan += [(n, e["example"]) for n, e in components if e["example"]]
        for name, cid in plan:
            row = rows.get(cid)
            if row is None:
                continue
            text = row.content if cid.endswith("#usage") else _body(row.content)
            cost = len(text) + 2 + (0 if blocks[name] else len(headers[name]) + 1)
            if used + cost > self.budget_chars:
                continue
            blocks[name].append(text)
            used += cost

        body: list[str] = []
        if any(blocks.values()):
            body.append(section_header)
            body.append(
                "Retrieved automatically from the component names in the analysis, so some may "
                "be near misses: use a component only where it fits the design."
            )
            for name, _ in components:
                if blocks[name]:
                    body.append(headers[name])
                    body.append("\n\n".join(blocks[name]))
        return "\n".join(head + body).strip()


def _hit_info(h: Hit) -> dict[str, Any]:
    return {
        "id": h.id,
        "component": h.component,
        "section": h.section,
        "score": round(h.score, 4),
        "ranks": h.ranks,
    }

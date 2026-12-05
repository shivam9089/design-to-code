"""The agent loop as a LangGraph graph (PLAN.md §6).

    analyze → clarify → extract_tokens → retrieve → generate → render ─┬─ error → repair (≤ 2)
                                                                        └─ evaluate → decide ─┐
        ┌───────────────────────────────────────────── patch → render … ◄── (more to fix) ───┤
        └── refine (user feedback on a region) ◄── review ◄── finalize ◄── (stop) ────────────┘

- clarify / review (interactive runs, PLAN.md §6.5): LangGraph interrupts. clarify asks the
  analysis's high-impact questions before generating; review waits at the end for approve
  (saved as an example), done, or refine (a region + feedback → a region-scoped patch, then
  back to review). The run pauses with its state in the checkpointer; the API resumes it.

- extract_tokens: measures the screenshot's colors and, with a design system, maps them to its
  tokens (app/designsys, no LLM). The tokens' theme CSS and components go to every render.
- retrieve: RAG over the component docs, icon index and the design system's components
  (app/rag), plus similar saved runs as few-shot examples. Without a knowledge base the agent
  uses plain Tailwind.

- evaluate: pixel diff + SSIM (render service) and an LLM visual critique → combined score.
- decide: keeps the best iteration, reverts a patch that made things worse, and stops on the
  target score, max iterations, stagnation, time or cost.
- patch: search/replace edits for the top untried issues of the best iteration.

The state holds only plain data, so any LangGraph checkpointer (memory, Postgres) can save it.
Images and renders live in the run folder (RunStore), keyed by iteration.
"""

import asyncio
import base64
import operator
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agent import prompts
from app.agent.code import extract_code
from app.agent.context import DeltaBuffer, RunContext
from app.agent.edits import apply_edits
from app.agent.schemas import CodeEdits, Critique, LayoutAnalysis
from app.agent.scoring import combined_score
from app.designsys.adherence import color_usage
from app.designsys.palette import as_dicts, map_colors, measure_palette, tokens_context
from app.images import crop_region, llm_copy
from app.llm.base import Effort, LLMImage, LLMRateLimitError, LLMUnavailableError
from app.rag.examples import examples_context, save_run
from app.runs.store import iteration_path

EFFORT: dict[str, Effort] = {
    "analyze": "high",
    "generate": "high",
    "critique": "medium",
    "patch": "high",
    "repair": "medium",
}
MAX_REPAIRS = 2  # per iteration (default; LoopLimits.max_repairs)
MIN_GAIN = 0.01  # a smaller improvement counts as stagnation
STAGNATION_LIMIT = 2  # stop after this many iterations in a row without real progress
MAX_CRITIQUE_ISSUES = 6
ISSUES_PER_PATCH = 3
GENERATE_RETRIES = 2  # restarts of a generation stream that failed mid-way (provider busy)
GENERATE_RETRY_DELAY_SECONDS = 30.0
DIFF_ISSUES = 2  # diff regions turned into issues when the critique finds none
COST_STOP_FRACTION = 0.85  # don't start another iteration past this share of the budget
RENDER_ASSETS = ("render.png", "render.html", "diff.png", "score.json")
# Prompt versions: v2 adds icon descriptions (analyze) and the retrieved context (generate,
# patch); v3 adds measured colors / design-system tokens and similar past examples. Older
# versions stay for ablations (v1 = plain-Tailwind baseline).
# v4 (generate, patch) and v3 (analyze) add the user's clarifications and the questions.
PROMPT_VERSION = {"analyze": 3, "generate": 4, "patch": 4}
MAX_QUESTIONS = 3

# Import rules for generated code, with and without the UI library (prompt fragments).
IMPORTS_WITH_UI = prompts.load("imports_ui").template.strip()
IMPORTS_PLAIN = prompts.load("imports_plain").template.strip()
PATCH_IMPORTS_WITH_UI = (
    "You may add imports from the same sources as before: react, @/components/ui/<name>, "
    "@/lib/utils and lucide-react."
)
PATCH_IMPORTS_PLAIN = "Do not add imports."
STYLING_PLAIN = prompts.load("styling_plain").template.strip()
STYLING_DS = prompts.load("styling_ds").template.strip()

Outcome = Literal["scored", "broken", "no_change"]


class AgentState(TypedDict, total=False):
    analysis: dict[str, Any]
    files: dict[str, str]
    iteration: int  # 0 = first generation, then one per patch
    repairs: int  # repair attempts in the current iteration
    render_ok: bool
    has_screenshot: bool
    render_errors: list[str]
    build_failed: bool
    a11y: dict[str, Any] | None  # axe-core result of the latest render
    outcome: Outcome | None
    last: dict[str, Any] | None  # latest score: {iteration, score, ssim, pixel_score, issues}
    best: dict[str, Any] | None  # {iteration, score, files, issues}
    targeted: list[str]  # issue titles the latest patch tried to fix
    tried: Annotated[list[str], operator.add]  # issue titles whose patch didn't help
    stale: int
    history: Annotated[list[dict[str, Any]], operator.add]  # one entry per iteration
    tokens: dict[str, Any] | None  # measured palette, token mapping, prompt context
    retrieved: dict[str, Any] | None  # RAG result (queries, hits, context); None = no RAG
    ui_library: bool  # generated code may import shadcn/ui + lucide (the knowledge base is on)
    clarifications: list[dict[str, Any]]  # [{question, answer, default_used}]
    user_issue: dict[str, Any] | None  # a refinement request from review, as an issue
    review: str | None  # last review action: approve | done | refine
    next: Literal["patch", "finalize"]
    stop_reason: str | None


def _pct(v: float) -> str:
    return f"{round(v * 100)}%"


def _issue_lines(issues: list[dict[str, Any]]) -> str:
    lines = []
    for i, issue in enumerate(issues, 1):
        r = issue["region"]
        lines.append(
            f"{i}. [{issue['severity']}] {issue['title']} "
            f"(region x={r['x']:.2f} y={r['y']:.2f} w={r['width']:.2f} h={r['height']:.2f})\n"
            f"   Render: {issue['observed']}\n"
            f"   Original: {issue['expected']}\n"
            f"   Suggested fix: {issue['fix']}"
        )
    return "\n".join(lines)


def remaining_issues(state: AgentState) -> list[dict[str, Any]]:
    best = state.get("best")
    if not best:
        return []
    tried = set(state.get("tried", []))
    return [i for i in best["issues"] if i["title"] not in tried]


def _clarifications(state: AgentState) -> str:
    items = state.get("clarifications") or []
    if not items:
        return ""
    lines = "\n".join(f"- {c['question']} → {c['answer']}" for c in items)
    return f"The user answered these questions about the design. Follow the answers:\n{lines}"


def user_issue(region: dict[str, float], feedback: str) -> dict[str, Any]:
    """A review refinement in the shape of a critique issue, so `patch` handles both."""
    return {
        "title": f"Your feedback: {feedback[:80]}",
        "category": "other",
        "severity": "high",
        "region": region,
        "observed": "the current render of this region (image 2; close-up in image 4)",
        "expected": f"what the user asked for: {feedback} (close-up of the original in image 3)",
        "fix": feedback,
    }


def _diff_issues(regions: list[Any], w: int, h: int) -> list[dict[str, Any]]:
    """Issues for the worst diff regions, used when the critique reports none."""
    out = []
    for r in regions:
        if r.severity == "low" or len(out) >= DIFF_ISSUES:
            continue
        x, y = r.x / w, r.y / h
        out.append(
            {
                "title": f"Region at x={x:.2f} y={y:.2f} differs ({_pct(r.pixel_mismatch)} pixels)",
                "category": "layout",
                "severity": r.severity,
                "region": {"x": x, "y": y, "width": r.width / w, "height": r.height / h},
                "observed": f"The render differs here (SSIM {r.ssim:.2f}).",
                "expected": "The same content, position, size and colors as the original here.",
                "fix": "Compare this region in both images; correct spacing, sizes, colors or "
                "text so it matches the original.",
                "source": "diff",
            }
        )
    return out


def _docs(retrieved: dict[str, Any] | None, intro: str) -> str:
    if not retrieved or not retrieved.get("context"):
        return ""
    return f"{intro}\n<docs>\n{retrieved['context']}\n</docs>"


def build_graph(ctx: RunContext):  # noqa: C901 - nodes are small closures over the run context
    original = LLMImage(media_type="image/png", data=ctx.llm_image)
    store, run_id = ctx.store, ctx.run_id
    ds = ctx.design_system
    ds_tokens = ds.tokens if ds else None
    # Ablations (app/evals) may pin older prompt versions or another effort per step.
    versions = {**PROMPT_VERSION, **ctx.prompt_versions}
    effort = {**EFFORT, **ctx.effort}
    max_repairs = ctx.limits.max_repairs

    def save_iteration_file(n: int, name: str, data: bytes) -> None:
        store.save_bytes(run_id, iteration_path(n, name), data)
        store.save_bytes(run_id, name, data)  # top level shows the latest render while running

    def emit_files(files: dict[str, str], iteration: int) -> None:
        for path, content in files.items():
            ctx.emit("file_updated", {"path": path, "content": content, "iteration": iteration})

    # --- nodes --------------------------------------------------------------------------

    async def analyze(state: AgentState) -> AgentState:
        async with ctx.step("analyze", "Analyzing the screenshot") as info:
            analysis, call = await ctx.provider.generate_structured(
                step="analyze",
                system=prompts.system_prompt(),
                prompt=prompts.render(
                    "analyze",
                    versions["analyze"],
                    width=ctx.viewport.width,
                    height=ctx.viewport.height,
                ),
                schema=LayoutAnalysis,
                images=[original],
                effort=effort["analyze"],
            )
            ctx.record_call(call)
            store.save_json(run_id, "analysis.json", analysis.model_dump())
            ctx.emit("analysis", {"analysis": analysis.model_dump()})
            info["summary"] = (
                f"{len(analysis.sections)} sections, {len(analysis.colors)} colors · "
                f"{analysis.page_type}"
            )
        return {"analysis": analysis.model_dump()}

    async def clarify(state: AgentState) -> AgentState:
        if not ctx.interactive:
            return {}
        analysis = LayoutAnalysis.model_validate(state["analysis"])
        questions = [q for q in analysis.questions if q.impact == "high" and len(q.options) >= 2][
            :MAX_QUESTIONS
        ]
        if not questions:
            return {"clarifications": []}
        # Pauses the run here; on resume, interrupt() returns the user's answer and the node
        # runs again from the top (so nothing above this line has side effects).
        answer = interrupt({"kind": "clarify", "questions": [q.model_dump() for q in questions]})
        answers = (answer or {}).get("answers") or []
        clarifications = []
        for i, q in enumerate(questions):
            given = answers[i].strip() if i < len(answers) and answers[i] else ""
            clarifications.append(
                {
                    "question": q.question,
                    "answer": (given or q.default)[:300],
                    "default_used": not given,
                }
            )
        async with ctx.step("clarify", "Your answers") as info:
            store.save_json(run_id, "clarifications.json", clarifications)
            defaults = sum(c["default_used"] for c in clarifications)
            info["summary"] = f"{len(clarifications)} answer(s)" + (
                f", {defaults} default" if defaults else ""
            )
        return {"clarifications": clarifications}

    async def extract_tokens(state: AgentState) -> AgentState:
        label = f'Mapping colors to "{ds.name}" tokens' if ds else "Measuring colors"
        async with ctx.step("extract_tokens", label) as info:
            reference = store.load_bytes(run_id, "reference.png")
            if reference is None:
                raise RuntimeError("The reference image is missing.")
            palette = measure_palette(reference)
            analysis = LayoutAnalysis.model_validate(state["analysis"])
            mapping = map_colors([c.model_dump() for c in analysis.colors], palette, ds_tokens)
            tokens = {
                "palette": as_dicts(palette),
                "mapping": as_dicts(mapping),
                "design_system": {"id": ds.id, "name": ds.name} if ds else None,
                "context": tokens_context(palette, mapping, ds_tokens),
            }
            store.save_json(run_id, "tokens.json", tokens)
            ctx.emit("tokens", tokens)
            if ds:
                matched = sum(m.match != "none" for m in mapping)
                info["summary"] = f"{matched} of {len(mapping)} colors map to tokens"
            else:
                info["summary"] = f"{len(palette)} colors measured"
        return {"tokens": tokens}

    async def retrieve(state: AgentState) -> AgentState:
        async with ctx.step("retrieve", "Retrieving component docs and examples") as info:
            analysis = LayoutAnalysis.model_validate(state["analysis"])
            examples = []
            if ctx.examples is not None and ctx.max_examples > 0:
                reference = store.load_bytes(run_id, "reference.png")
                if reference is not None:
                    capped = ctx.max_example_image_similarity is not None
                    examples = await ctx.examples.similar(
                        reference,
                        analysis,
                        k=ctx.max_examples + (2 if capped else 0),
                        exclude_run_id=run_id,
                    )
                    if capped:
                        # Benchmarks: a saved run of the same screenshot would leak the answer.
                        examples = [
                            e
                            for e in examples
                            if e.image_similarity < ctx.max_example_image_similarity
                        ]
                    examples = examples[: ctx.max_examples]
            if ctx.rag is None and not examples:
                info["summary"] = "skipped: no knowledge base (plain Tailwind)"
                ctx.emit("retrieved", {"retrieved": None})
                return {"retrieved": None, "ui_library": False}
            if ctx.rag is not None:
                retrieved = await ctx.rag.retrieve(analysis, ds)
            else:
                retrieved = {
                    "mode": None,
                    "queries": [],
                    "components": [],
                    "icons": [],
                    "context": "",
                    "chars": 0,
                    "ms": 0,
                }
            retrieved["examples"] = [e.info() for e in examples]
            retrieved["examples_context"] = examples_context(examples)
            store.save_json(run_id, "retrieved.json", retrieved)
            ctx.emit("retrieved", {"retrieved": retrieved})
            names = [c["name"] for c in retrieved["components"]]
            n_icons = sum(len(i["names"]) for i in retrieved["icons"])
            parts = [f"{len(names)} component(s), {n_icons} icon(s)"]
            if examples:
                parts.append(f"{len(examples)} example(s)")
            parts.append(f"{retrieved['chars'] // 1000}k chars")
            if names:
                parts.append(", ".join(names[:4]))
            info["summary"] = " · ".join(parts)
        return {"retrieved": retrieved, "ui_library": ctx.rag is not None}

    async def generate(state: AgentState) -> AgentState:
        ctx.emit("iteration_started", {"iteration": 0, "kind": "generate"})
        async with ctx.step("generate", "Generating React + Tailwind code", 0) as info:
            prompt = prompts.render(
                "generate",
                versions["generate"],
                width=ctx.viewport.width,
                height=ctx.viewport.height,
                analysis_json=LayoutAnalysis.model_validate(state["analysis"]).model_dump_json(
                    indent=2
                ),
                clarifications=_clarifications(state),
                tokens=(state.get("tokens") or {}).get("context", ""),
                examples=(state.get("retrieved") or {}).get("examples_context", ""),
                context=_docs(
                    state.get("retrieved"),
                    "Reference docs retrieved for this design. Use them for correct imports, "
                    "component APIs and default classes:",
                ),
                imports_rule=IMPORTS_WITH_UI if state.get("ui_library") else IMPORTS_PLAIN,
                styling_rule=STYLING_DS if ds else STYLING_PLAIN,
            )
            for attempt in range(GENERATE_RETRIES + 1):
                buffer = DeltaBuffer(ctx)
                try:
                    text, call = await ctx.provider.stream_text(
                        step="generate",
                        system=prompts.system_prompt(),
                        prompt=prompt,
                        images=[original],
                        effort=effort["generate"],
                        on_text=buffer.add,
                    )
                    break
                except (LLMUnavailableError, LLMRateLimitError):
                    # The provider gives up on a stream that failed mid-way (its text was
                    # already shown). Start over: the UI drops the partial code first.
                    if attempt == GENERATE_RETRIES:
                        raise
                    ctx.emit("code_delta", {"text": "", "reset": True})
                    await asyncio.sleep(GENERATE_RETRY_DELAY_SECONDS * (attempt + 1))
            buffer.flush()
            ctx.record_call(call)
            files = {"App.tsx": extract_code(text)}
            emit_files(files, 0)
            info["summary"] = f"{files['App.tsx'].count(chr(10))} lines"
        return {"files": files, "iteration": 0, "repairs": 0, "stale": 0, "outcome": None}

    async def render(state: AgentState) -> AgentState:
        n = state["iteration"]
        async with ctx.step("render", "Rendering in the sandbox", n) as info:
            files = state["files"]
            store.save_json(run_id, iteration_path(n, "files.json"), files)
            store.save_files(run_id, files)
            result = await ctx.renderer.render(
                {**files, **ds.mounted_files} if ds else files,
                ctx.viewport,
                theme_css=ds.theme_css if ds else None,
                a11y=True,
            )
            if result.screenshot_png_b64:
                save_iteration_file(n, "render.png", base64.b64decode(result.screenshot_png_b64))
            if result.html:
                save_iteration_file(n, "render.html", result.html.encode("utf-8"))
            ctx.emit(
                "render_done",
                {
                    "iteration": n,
                    "ok": result.ok,
                    "has_screenshot": result.screenshot_png_b64 is not None,
                    "build_errors": [e.model_dump() for e in result.build_errors],
                    "console_errors": result.console_errors,
                    "timings": result.timings,
                    "a11y": result.a11y.model_dump() if result.a11y else None,
                },
            )
            errors = [
                f"{e.file or 'App.tsx'}:{e.line or '?'}:{e.column or '?'} {e.message}"
                for e in result.build_errors
            ] + result.console_errors
            info["summary"] = "rendered" if result.ok else f"{len(errors)} error(s)"
        return {
            "render_ok": result.ok,
            "has_screenshot": result.screenshot_png_b64 is not None,
            "render_errors": errors,
            "build_failed": bool(result.build_errors),
            "a11y": result.a11y.model_dump() if result.a11y else None,
            "outcome": "broken",  # replaced by evaluate when there is a screenshot to score
        }

    async def repair(state: AgentState) -> AgentState:
        n, attempt = state["iteration"], state.get("repairs", 0) + 1
        async with ctx.step("repair", f"Fixing errors (attempt {attempt})", n) as info:
            code = state["files"]["App.tsx"]
            edits, call = await ctx.provider.generate_structured(
                step="repair",
                system=prompts.system_prompt(),
                prompt=prompts.render(
                    "repair",
                    failure="build" if state.get("build_failed") else "run without errors",
                    errors="\n".join(state.get("render_errors", []))[:4000],
                    code=code,
                ),
                schema=CodeEdits,
                effort=effort["repair"],
            )
            ctx.record_call(call)
            result = apply_edits(code, edits.edits)
            if not result.applied:
                info["summary"] = "no edit could be applied"
                return {"repairs": max_repairs}  # give up on this iteration
            files = {**state["files"], "App.tsx": result.code}
            emit_files(files, n)
            info["summary"] = f"{len(result.applied)} edit(s)"
        return {"files": files, "repairs": attempt}

    async def evaluate(state: AgentState) -> AgentState:
        n = state["iteration"]
        async with ctx.step("evaluate", "Comparing with the original", n) as info:
            reference = store.load_bytes(run_id, "reference.png")
            render_png = store.load_bytes(run_id, iteration_path(n, "render.png"))
            if reference is None or render_png is None:
                raise RuntimeError("The reference image or the render is missing.")
            diff = await ctx.renderer.diff(reference, render_png)
            save_iteration_file(n, "diff.png", base64.b64decode(diff.heatmap_png_b64))

            w, h = diff.width, diff.height
            regions = "\n".join(
                f"- x={r.x / w:.2f} y={r.y / h:.2f} w={r.width / w:.2f} h={r.height / h:.2f} "
                f"({r.severity}, {_pct(r.pixel_mismatch)} pixels differ, SSIM {r.ssim:.2f})"
                for r in diff.regions
            )
            critique, call = await ctx.provider.generate_structured(
                step="critique",
                system=prompts.system_prompt(),
                prompt=prompts.render(
                    "critique",
                    width=ctx.viewport.width,
                    height=ctx.viewport.height,
                    regions=regions or "(none)",
                    max_issues=MAX_CRITIQUE_ISSUES,
                ),
                schema=Critique,
                images=[original, LLMImage(media_type="image/png", data=llm_copy(render_png))],
                effort=effort["critique"],
            )
            ctx.record_call(call)
            similarity = max(0.0, min(1.0, critique.similarity))
            score = combined_score(
                ssim=diff.ssim, pixel_score=diff.pixel_score, critique=similarity
            )
            issues = [i.model_dump() for i in critique.issues[:MAX_CRITIQUE_ISSUES]]
            if not issues and score.score < ctx.limits.target_score:
                # A lenient critique leaves the loop nothing to fix; the pixel diff still knows
                # where the render differs (found by the benchmark, PROGRESS.md Phase 7).
                issues = _diff_issues(diff.regions, w, h)
            usage = color_usage(state["files"].get("App.tsx", ""), ds_tokens) if ds else None
            details = {
                **score.model_dump(),
                "iteration": n,
                "summary": critique.summary,
                "issues": issues,
                "regions": [r.model_dump() for r in diff.regions],
                "size_mismatch": diff.size_mismatch,
                "render_errors": state.get("render_errors", []),
                "token_usage": usage,
                "a11y": state.get("a11y"),
            }
            store.save_json(run_id, iteration_path(n, "score.json"), details)
            store.save_json(run_id, "score.json", details)
            ctx.emit("scored", details)
            info["summary"] = (
                f"score {_pct(score.score)} · SSIM {score.ssim:.2f} · critique {_pct(similarity)}"
            )
            if usage and usage["adherence"] is not None:
                info["summary"] += f" · tokens {_pct(usage['adherence'])}"
        return {
            "outcome": "scored",
            "last": {
                "iteration": n,
                "score": score.score,
                "ssim": score.ssim,
                "pixel_score": score.pixel_score,
                "critique_score": similarity,
                "issues": issues,
                "render_ok": bool(state.get("render_ok")),
            },
        }

    def decide_refinement(state: AgentState) -> AgentState:
        """After a user refinement the user's request wins over the score: the new version is
        kept if it renders, even when it matches the screenshot less closely."""
        n = state["iteration"]
        best = state.get("best")
        last = state.get("last") if state.get("outcome") == "scored" else None
        update: AgentState = {}
        if last is not None:
            best = {
                "iteration": n,
                "score": last["score"],
                "files": state["files"],
                "issues": last["issues"],
                "render_ok": last["render_ok"],
            }
            decision, stop = "refined", "Applied your refinement."
        else:
            if state.get("outcome") == "no_change":
                decision = "no_change"
                stop = "No edit could be applied for your feedback; the version is unchanged."
            else:
                decision = "broken"
                stop = "Your refinement did not render, so the previous version is kept."
            if best is not None and state.get("files") != best["files"]:
                update["files"] = best["files"]
                emit_files(best["files"], best["iteration"])
        entry = {
            "iteration": n,
            "decision": decision,
            "score": last["score"] if last else None,
            "best_iteration": best["iteration"] if best else None,
            "best_score": best["score"] if best else None,
            "reverted": decision != "refined",
            "next": "finalize",
            "stop_reason": stop,
        }
        ctx.emit("iteration_finished", entry)
        return {
            **update,
            "best": best,
            "history": [entry],
            "next": "finalize",
            "stop_reason": stop,
            "user_issue": None,
        }

    async def decide(state: AgentState) -> AgentState:
        if state.get("user_issue"):
            return decide_refinement(state)
        n = state["iteration"]
        best = state.get("best")
        stale = state.get("stale", 0)
        outcome = state.get("outcome")
        last = state.get("last") if outcome == "scored" else None
        update: AgentState = {}

        if last is not None and (best is None or last["score"] > best["score"]):
            gain = last["score"] - (best["score"] if best else 0.0)
            stale = stale + 1 if best is not None and gain < MIN_GAIN else 0
            decision = "improved" if best is not None else "first"
            best = {
                "iteration": n,
                "score": last["score"],
                "files": state["files"],
                "issues": last["issues"],
                "render_ok": last["render_ok"],
            }
        else:
            decision = "regressed" if last is not None else (outcome or "broken")
            stale += 1
            update["tried"] = list(state.get("targeted", []))
            if best is not None and state.get("files") != best["files"]:
                update["files"] = best["files"]  # revert to the best snapshot
                emit_files(best["files"], best["iteration"])

        tried_after = state.get("tried", []) + update.get("tried", [])
        remaining = remaining_issues({"best": best, "tried": tried_after})
        limits = ctx.limits
        if best is None:
            stop = "The first version did not render."
        elif best["score"] >= limits.target_score:
            stop = f"Reached the target score ({_pct(limits.target_score)})."
        elif n + 1 >= limits.max_iterations:
            stop = f"Used all {limits.max_iterations} iterations."
        elif stale >= STAGNATION_LIMIT:
            stop = "No real improvement in the last two iterations."
        elif not remaining:
            stop = "No issues left to try."
        elif ctx.elapsed_s >= limits.max_seconds:
            stop = "Time budget used."
        elif ctx.total_cost_usd >= COST_STOP_FRACTION * limits.max_cost_usd:
            stop = "Cost budget nearly used."
        else:
            stop = None

        entry = {
            "iteration": n,
            "decision": decision,
            "score": last["score"] if last else None,
            "best_iteration": best["iteration"] if best else None,
            "best_score": best["score"] if best else None,
            "reverted": decision in ("regressed", "broken", "no_change") and best is not None,
            "next": "finalize" if stop else "patch",
            "stop_reason": stop,
        }
        ctx.emit("iteration_finished", entry)
        return {
            **update,
            "best": best,
            "stale": stale,
            "history": [entry],
            "next": "finalize" if stop else "patch",
            "stop_reason": stop,
        }

    async def patch(state: AgentState) -> AgentState:
        n = state["iteration"] + 1
        best = state["best"]
        assert best is not None
        requested = state.get("user_issue")
        issues = [requested] if requested else remaining_issues(state)[:ISSUES_PER_PATCH]
        titles = [i["title"] for i in issues]
        kind = "refine" if requested else "patch"
        ctx.emit("iteration_started", {"iteration": n, "kind": kind, "issues": titles})
        label = "Applying your feedback" if requested else f"Fixing {len(issues)} issue(s)"
        async with ctx.step("patch", label, n) as info:
            best_render = store.load_bytes(run_id, iteration_path(best["iteration"], "render.png"))
            images = [original]
            if best_render is not None:
                images.append(LLMImage(media_type="image/png", data=llm_copy(best_render)))
            if requested and best_render is not None:
                # Close-ups of the selected region: original, then the current render.
                reference = store.load_bytes(run_id, "reference.png")
                for png in (reference, best_render):
                    if png is not None:
                        images.append(
                            LLMImage(
                                media_type="image/png",
                                data=crop_region(png, requested["region"]),
                            )
                        )
            tried = [] if requested else state.get("tried", [])
            avoid = (
                "These earlier fixes did not help, so try a different approach for them or "
                "leave them alone:\n" + "\n".join(f"- {t}" for t in tried) + "\n"
                if tried
                else ""
            )
            code = state["files"]["App.tsx"]
            edits, call = await ctx.provider.generate_structured(
                step="patch",
                system=prompts.system_prompt(),
                prompt=prompts.render(
                    "patch",
                    versions["patch"],
                    width=ctx.viewport.width,
                    height=ctx.viewport.height,
                    issues=_issue_lines(issues),
                    avoid=avoid,
                    code=code,
                    imports_rule=(
                        PATCH_IMPORTS_WITH_UI if state.get("ui_library") else PATCH_IMPORTS_PLAIN
                    ),
                    tokens=(state.get("tokens") or {}).get("context", "") if ds else "",
                    clarifications=_clarifications(state),
                    context=_docs(
                        state.get("retrieved"), "\nReference docs for the UI library and icons:"
                    ),
                ),
                schema=CodeEdits,
                images=images,
                effort=effort["patch"],
            )
            ctx.record_call(call)
            result = apply_edits(code, edits.edits)
            ctx.emit(
                "patch_applied",
                {
                    "iteration": n,
                    "applied": [e.reason for e in result.applied],
                    "failed": [{"reason": e.reason, "why": why} for e, why in result.failed],
                },
            )
            info["summary"] = f"{len(result.applied)} of {len(edits.edits)} edit(s) applied"
            if not result.applied:
                return {"iteration": n, "repairs": 0, "targeted": titles, "outcome": "no_change"}
            files = {**state["files"], "App.tsx": result.code}
            emit_files(files, n)
        return {"files": files, "iteration": n, "repairs": 0, "targeted": titles, "outcome": None}

    async def finalize(state: AgentState) -> AgentState:
        best = state.get("best")
        async with ctx.step("finalize", "Keeping the best version") as info:
            if best is not None:
                store.save_files(run_id, best["files"])
                for name in RENDER_ASSETS:
                    data = store.load_bytes(run_id, iteration_path(best["iteration"], name))
                    if data is not None:
                        store.save_bytes(run_id, name, data)
                emit_files(best["files"], best["iteration"])
                info["summary"] = f"iteration {best['iteration']} · score {_pct(best['score'])}"
            else:
                info["summary"] = "nothing rendered"
            ctx.emit(
                "finalized",
                {
                    "best_iteration": best["iteration"] if best else None,
                    "score": best["score"] if best else None,
                    "iterations": state.get("iteration", 0) + 1,
                    "stop_reason": state.get("stop_reason"),
                },
            )
        return {}

    async def review(state: AgentState) -> AgentState:
        best = state.get("best")
        if not ctx.interactive or best is None:
            return {"review": None}
        decision = interrupt(
            {"kind": "review", "best_iteration": best["iteration"], "score": best["score"]}
        )
        action = (decision or {}).get("action", "done")
        if action == "refine":
            feedback = str(decision.get("feedback", "")).strip()
            ctx.emit("reviewed", {"action": "refine", "feedback": feedback})
            return {"review": "refine", "user_issue": user_issue(decision["region"], feedback)}
        saved, note = False, None
        if action == "approve" and ctx.examples is not None:
            async with ctx.step("review", "Saving as an example") as info:
                note = await save_run(
                    ctx.examples,
                    store,
                    run_id,
                    score=best["score"],
                    files=best["files"],
                    design_system_id=ds.id if ds else None,
                    provider=ctx.provider.name,
                    model=ctx.provider.model,
                )
                saved = True
                info["summary"] = note or "saved"
        ctx.emit("reviewed", {"action": action, "saved": saved, "note": note})
        return {"review": action}

    # --- routing --------------------------------------------------------------------------

    def after_render(state: AgentState) -> str:
        if not state.get("render_ok") and state.get("repairs", 0) < max_repairs:
            return "repair"
        return "evaluate" if state.get("has_screenshot") else "decide"

    def after_patch(state: AgentState) -> str:
        return "decide" if state.get("outcome") == "no_change" else "render"

    builder = StateGraph(AgentState)
    for name, node in [
        ("analyze", analyze),
        ("clarify", clarify),
        ("extract_tokens", extract_tokens),
        ("retrieve", retrieve),
        ("generate", generate),
        ("render", render),
        ("repair", repair),
        ("evaluate", evaluate),
        ("decide", decide),
        ("patch", patch),
        ("finalize", finalize),
        ("review", review),
    ]:
        builder.add_node(name, node)
    builder.add_edge(START, "analyze")
    builder.add_edge("analyze", "clarify")
    builder.add_edge("clarify", "extract_tokens")
    builder.add_edge("extract_tokens", "retrieve")
    builder.add_edge("retrieve", "generate")
    builder.add_edge("generate", "render")
    builder.add_conditional_edges("render", after_render, ["repair", "evaluate", "decide"])
    builder.add_edge("repair", "render")
    builder.add_edge("evaluate", "decide")
    builder.add_conditional_edges("decide", lambda s: s["next"], ["patch", "finalize"])
    builder.add_conditional_edges("patch", after_patch, ["render", "decide"])
    builder.add_edge("finalize", "review")
    builder.add_conditional_edges(
        "review", lambda s: "patch" if s.get("review") == "refine" else END, ["patch", END]
    )
    return builder.compile(checkpointer=ctx.checkpointer)

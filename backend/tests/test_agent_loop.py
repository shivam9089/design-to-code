"""The agent loop (app/agent/graph.py) with a scripted LLM and renderer."""

import json

import httpx
import pytest

from app.agent.schemas import CodeEdit, CodeEdits
from app.rag.service import Knowledge
from tests.fakes import FakeProvider, FakeRag, FakeRenderer, critique, tweak_edit
from tests.test_runs_api import build_app, settings, start_run, wait_for_tasks  # noqa: F401


async def run(
    settings,  # noqa: F811
    provider: FakeProvider,
    renderer: FakeRenderer,
    rag=None,
    design_systems=None,
    examples=None,
    form: dict | None = None,
):
    app = build_app(settings, provider, renderer)
    app.state.knowledge = Knowledge(rag=rag, design_systems=design_systems, examples=examples)
    run_id = (await start_run(app, **(form or {}))).json()["run_id"]
    await wait_for_tasks(app)
    events = app.state.bus.history(run_id)
    return app, run_id, events


def of(events, type_):
    return [e.data for e in events if e.type == type_]


def combined(ssim: float, pixel: float, crit: float) -> float:
    return round(0.4 * ssim + 0.2 * pixel + 0.4 * crit, 4)


async def test_score_improves_until_the_target(settings):  # noqa: F811
    renderer = FakeRenderer(scores=[(0.70, 0.85), (0.85, 0.92), (0.95, 0.97)])
    provider = FakeProvider(critiques=[0.7, 0.85, 0.95])
    app, run_id, events = await run(settings, provider, renderer)

    scores = [s["score"] for s in of(events, "scored")]
    assert scores == [
        combined(0.70, 0.85, 0.7),
        combined(0.85, 0.92, 0.85),
        combined(0.95, 0.97, 0.95),
    ]
    decisions = [f["decision"] for f in of(events, "iteration_finished")]
    assert decisions == ["first", "improved", "improved"]
    assert of(events, "iteration_finished")[-1]["stop_reason"].startswith("Reached the target")
    assert provider.calls == [
        "analyze",
        "generate",
        "critique",
        "patch",
        "critique",
        "patch",
        "critique",
    ]

    record = app.state.store.load_record(run_id)
    assert record.status == "succeeded"
    assert record.best_iteration == 2 and record.iterations == 3
    assert record.score == pytest.approx(scores[-1])
    # The final files are the best iteration's, with both patches applied.
    files = app.state.store.load_json(run_id, "files.json")
    assert "p1" in files["App.tsx"] and "p2" in files["App.tsx"]
    # Every iteration keeps its own render and heatmap.
    for n in range(3):
        assert app.state.store.asset_path(run_id, f"iterations/{n}/render.png")
        assert app.state.store.asset_path(run_id, f"iterations/{n}/diff.png")


async def test_patch_is_told_the_top_issues_of_the_best_iteration(settings):  # noqa: F811
    provider = FakeProvider(critiques=[0.7, 0.95])
    await run(settings, provider, FakeRenderer(scores=[(0.7, 0.8), (0.95, 0.99)]))
    prompt = provider.prompts["patch"][0]
    assert "Issue 1" in prompt and "Issue 3" in prompt
    assert "Suggested fix: use w-[320px]" in prompt
    assert "Pricing</div>" in prompt  # the current code is included


async def test_regression_reverts_to_the_best_version(settings):  # noqa: F811
    renderer = FakeRenderer(scores=[(0.8, 0.9), (0.5, 0.6), (0.9, 0.95)])
    provider = FakeProvider(critiques=[critique(0.8, n_issues=6), 0.5, 0.92])
    app, run_id, events = await run(settings, provider, renderer)

    finished = of(events, "iteration_finished")
    assert [f["decision"] for f in finished] == ["first", "regressed", "improved"]
    assert finished[1]["reverted"] and finished[1]["best_iteration"] == 0

    # Iteration 2 was patched from iteration 0's code, not from the regressed iteration 1.
    iter2 = app.state.store.load_json(run_id, "iterations/2/files.json")["App.tsx"]
    assert "p1" not in iter2 and "p2" in iter2
    # The second patch avoids the issues the failed patch targeted.
    assert "did not help" in provider.prompts["patch"][1]


async def test_stops_when_the_score_stagnates(settings):  # noqa: F811
    renderer = FakeRenderer(scores=[(0.8, 0.9), (0.801, 0.9), (0.802, 0.9), (0.803, 0.9)])
    many_issues = [critique(0.8, n_issues=9)]
    app, run_id, events = await run(settings, FakeProvider(critiques=many_issues), renderer)

    finished = of(events, "iteration_finished")
    assert len(finished) == 3
    assert finished[-1]["stop_reason"] == "No real improvement in the last two iterations."
    assert app.state.store.load_record(run_id).status == "succeeded"


async def test_stops_at_max_iterations(settings):  # noqa: F811
    settings.max_iterations = 2
    renderer = FakeRenderer(scores=[(0.5, 0.6), (0.7, 0.8), (0.8, 0.9)])
    app, run_id, events = await run(settings, FakeProvider(critiques=[0.5, 0.7, 0.8]), renderer)
    assert len(of(events, "scored")) == 2
    assert of(events, "finalized")[0]["stop_reason"] == "Used all 2 iterations."
    assert app.state.store.load_record(run_id).best_iteration == 1


async def test_build_error_is_repaired(settings):  # noqa: F811
    renderer = FakeRenderer(renders=["build", "ok"], scores=[(0.95, 0.98)])
    provider = FakeProvider(critiques=[0.95])
    app, run_id, events = await run(settings, provider, renderer)

    assert provider.calls[:3] == ["analyze", "generate", "repair"]
    assert "Unexpected token" in provider.prompts["repair"][0]
    assert "fails to build" in provider.prompts["repair"][0]
    assert app.state.store.load_record(run_id).status == "succeeded"


async def test_first_version_that_never_builds_fails_the_run(settings):  # noqa: F811
    renderer = FakeRenderer(renders=["build"])
    provider = FakeProvider()
    app, run_id, events = await run(settings, provider, renderer)

    assert provider.calls.count("repair") == 2
    record = app.state.store.load_record(run_id)
    assert record.status == "failed"
    assert record.error == "The first version did not render."
    assert events[-1].data["status"] == "failed"


async def test_broken_patch_is_reverted(settings):  # noqa: F811
    # Iteration 1's patch breaks the build and both repairs fail to apply.
    renderer = FakeRenderer(renders=["ok", "build", "build", "build", "ok"])
    bad_repair = CodeEdits(edits=[CodeEdit(find="not in the file", replace="x", reason="x")])
    provider = FakeProvider(critiques=[critique(0.7, n_issues=6), 0.9], repairs=[bad_repair])
    app, run_id, events = await run(settings, provider, renderer)

    finished = of(events, "iteration_finished")
    assert finished[1]["decision"] == "broken" and finished[1]["reverted"]
    # A repair with no applicable edit gives up at once; the next patch starts from iteration 0.
    assert provider.calls[3:6] == ["patch", "repair", "patch"]


async def test_patch_with_no_applicable_edit_counts_as_no_change(settings):  # noqa: F811
    bad = CodeEdits(edits=[CodeEdit(find="nowhere", replace="x", reason="x")])
    provider = FakeProvider(
        critiques=[critique(0.7, n_issues=6), 0.9], patches=[bad, tweak_edit(1)]
    )
    renderer = FakeRenderer(scores=[(0.7, 0.8), (0.95, 0.99)])
    app, run_id, events = await run(settings, provider, renderer)

    finished = of(events, "iteration_finished")
    assert finished[1]["decision"] == "no_change"
    assert of(events, "patch_applied")[0]["failed"][0]["why"] == "find text not found"
    assert len(renderer.requests) == 2  # no render for the iteration that changed nothing


async def test_failure_mid_loop_keeps_the_best_version(settings):  # noqa: F811
    from app.llm.base import LLMUnavailableError

    provider = FakeProvider(
        critiques=[0.7], errors={"patch": (2, LLMUnavailableError("Gemini is busy"))}
    )
    renderer = FakeRenderer(scores=[(0.7, 0.8), (0.8, 0.9)])
    app, run_id, events = await run(settings, provider, renderer)

    record = app.state.store.load_record(run_id)
    assert record.status == "completed_with_errors"
    assert record.best_iteration == 1
    assert of(events, "error")[0] == {
        "step": "patch",
        "kind": "unavailable",
        "message": "Gemini is busy",
    }
    files = app.state.store.load_json(run_id, "files.json")
    assert "p1" in files["App.tsx"]


async def test_iteration_assets_are_served(settings):  # noqa: F811
    app, run_id, _ = await run(
        settings, FakeProvider(critiques=[0.95]), FakeRenderer(scores=[(0.95, 0.99)])
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        base = f"/api/runs/{run_id}/assets"
        assert (await client.get(f"{base}/iterations/0/render.png")).status_code == 200
        html = await client.get(f"{base}/iterations/0/render.html")
        assert html.headers["content-type"].startswith("text/plain")
        assert (await client.get(f"{base}/iterations/0/files.json")).status_code == 404
        assert (await client.get(f"{base}/iterations/../run.json")).status_code == 404


async def test_score_json_lists_the_critique_issues(settings):  # noqa: F811
    app, run_id, _ = await run(
        settings, FakeProvider(critiques=[0.95]), FakeRenderer(scores=[(0.95, 0.99)])
    )
    score = json.loads((app.state.store.run_dir(run_id) / "score.json").read_text())
    assert score["critique_score"] == 0.95
    assert score["issues"][0]["title"] == "Issue 1"
    assert score["weights"] == {"ssim": 0.4, "pixel": 0.2, "critique": 0.4}


async def test_retrieved_docs_reach_the_generate_and_patch_prompts(settings):  # noqa: F811
    rag = FakeRag(context='### switch\nimport { Switch } from "@/components/ui/switch"')
    renderer = FakeRenderer(scores=[(0.70, 0.85), (0.95, 0.97)])
    provider = FakeProvider(critiques=[0.7, 0.95])
    app, run_id, events = await run(settings, provider, renderer, rag=rag)

    assert provider.calls[:2] == ["analyze", "generate"]
    assert rag.analyses[0].icons == ["check mark"]  # retrieve got the parsed analysis
    retrieved = of(events, "retrieved")[0]["retrieved"]
    assert retrieved["components"][0]["name"] == "button"
    assert app.state.store.load_json(run_id, "retrieved.json") == retrieved

    steps = [(e["step"], e.get("summary")) for e in of(events, "step_finished")]
    assert [s for s, _ in steps[:3]] == ["analyze", "extract_tokens", "retrieve"]
    assert steps[2][1].startswith("1 component(s), 1 icon(s)")

    generate_prompt = provider.prompts["generate"][0]
    assert "<docs>" in generate_prompt and '"@/components/ui/switch"' in generate_prompt
    assert '"@/components/ui/<name>"' in generate_prompt  # imports rule with the UI library
    patch_prompt = provider.prompts["patch"][0]
    assert '"@/components/ui/switch"' in patch_prompt
    assert "@/components/ui/<name>, @/lib/utils and lucide-react" in patch_prompt
    assert "every distinct icon" in provider.prompts["analyze"][0]  # analyze v2


async def test_without_a_knowledge_base_generation_uses_plain_tailwind(settings):  # noqa: F811
    provider = FakeProvider(critiques=[0.95])
    renderer = FakeRenderer(scores=[(0.95, 0.97)])
    _, _, events = await run(settings, provider, renderer, rag=None)

    assert of(events, "retrieved") == [{"retrieved": None}]
    retrieve = next(e for e in of(events, "step_finished") if e["step"] == "retrieve")
    assert retrieve["summary"].startswith("skipped")
    prompt = provider.prompts["generate"][0]
    assert "<docs>" not in prompt
    assert 'only from "react"' in prompt and "@/components/ui" not in prompt


async def test_diff_regions_become_issues_when_the_critique_finds_none(settings):  # noqa: F811
    # The critique calls the render near-perfect with no issues, but pixels still differ.
    provider = FakeProvider(critiques=[critique(0.99, n_issues=0), 0.95])
    app, run_id, events = await run(
        settings, provider, FakeRenderer(scores=[(0.6, 0.7), (0.95, 0.99)])
    )
    first = of(events, "scored")[0]
    assert [i["source"] for i in first["issues"]] == ["diff"]
    assert first["issues"][0]["severity"] == "high"
    assert "patch" in provider.calls  # the loop went on instead of "No issues left to try."
    assert "Region at x=0.00 y=0.00" in provider.prompts["patch"][0]


async def test_generation_restarts_when_the_provider_fails_mid_stream(settings, monkeypatch):  # noqa: F811
    from app.agent import graph
    from app.llm.base import LLMUnavailableError

    monkeypatch.setattr(graph, "GENERATE_RETRY_DELAY_SECONDS", 0)
    provider = FakeProvider(critiques=[0.95], errors={"generate": (1, LLMUnavailableError("busy"))})
    app, run_id, events = await run(settings, provider, FakeRenderer(scores=[(0.95, 0.99)]))
    assert provider.calls.count("generate") == 2
    assert {"text": "", "reset": True} in of(events, "code_delta")
    assert app.state.store.load_record(run_id).status == "succeeded"

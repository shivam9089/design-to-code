"""Human in the loop (PLAN.md §6.5): clarify questions, review (approve / done / refine a
region), the resume endpoints, and continuing runs after a server restart."""

import asyncio

import httpx

from app.agent.schemas import BBox, ClarifyQuestion
from app.rag.service import Knowledge
from app.runs.events import EventBus
from app.runs.launcher import recover_runs
from tests.fakes import FakeExamples, FakeProvider, FakeRenderer, sample_analysis
from tests.test_runs_api import build_app, settings, start_run, wait_for_tasks  # noqa: F401


def question(text: str, impact: str = "high") -> ClarifyQuestion:
    return ClarifyQuestion(
        question=text,
        options=["Toggle switch", "Tabs"],
        default="Toggle switch",
        impact=impact,
        region=BBox(x=0.4, y=0.1, width=0.2, height=0.05),
    )


def analysis_with(*questions: ClarifyQuestion):
    a = sample_analysis()
    a.questions = list(questions)
    return a


def client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def types(app, run_id) -> list[str]:
    return [e.type for e in app.state.bus.history(run_id)]


def data(app, run_id, type_) -> list[dict]:
    return [e.data for e in app.state.bus.history(run_id) if e.type == type_]


async def interactive_run(settings, provider, renderer=None, **knowledge):  # noqa: F811
    app = build_app(settings, provider, renderer or FakeRenderer(scores=[(0.95, 0.97)]))
    app.state.knowledge = Knowledge(**knowledge)
    res = await start_run(app, interactive="true")
    assert res.status_code == 201, res.text
    run_id = res.json()["run_id"]
    await wait_for_tasks(app)
    return app, run_id


async def test_clarify_pauses_and_the_answers_reach_the_prompt(settings):  # noqa: F811
    provider = FakeProvider(
        critiques=[0.95],
        analysis=analysis_with(question("Toggle or tabs?"), question("Minor detail?", "low")),
    )
    app, run_id = await interactive_run(settings, provider)

    record = app.state.store.load_record(run_id)
    assert record.status == "awaiting_user" and record.interactive
    assert record.pending["kind"] == "clarify"
    assert [q["question"] for q in record.pending["questions"]] == ["Toggle or tabs?"]  # high only
    assert provider.calls == ["analyze"]  # nothing generated before the answer
    assert types(app, run_id)[-1] == "awaiting_user"
    assert "run_finished" not in types(app, run_id)

    async with client(app) as c:
        res = await c.post(f"/api/runs/{run_id}/answer", json={"answers": ["Tabs"]})
        assert res.status_code == 200, res.text
        # A second answer while it runs is refused.
        assert (await c.post(f"/api/runs/{run_id}/answer", json={"answers": []})).status_code == 409
    await wait_for_tasks(app)

    assert "- Toggle or tabs? → Tabs" in provider.prompts["generate"][0]
    assert app.state.store.load_json(run_id, "clarifications.json") == [
        {"question": "Toggle or tabs?", "answer": "Tabs", "default_used": False}
    ]
    assert data(app, run_id, "resumed")[0] == {"kind": "clarify", "answers": ["Tabs"]}
    # Then it waits for the review.
    record = app.state.store.load_record(run_id)
    assert record.status == "awaiting_user" and record.pending["kind"] == "review"
    assert record.score is not None and record.best_iteration == 0


async def test_skipped_answers_use_the_defaults(settings):  # noqa: F811
    provider = FakeProvider(critiques=[0.95], analysis=analysis_with(question("Toggle or tabs?")))
    app, run_id = await interactive_run(settings, provider)
    async with client(app) as c:
        await c.post(f"/api/runs/{run_id}/answer", json={"answers": [None]})
    await wait_for_tasks(app)
    assert "- Toggle or tabs? → Toggle switch" in provider.prompts["generate"][0]


async def test_no_high_impact_question_means_no_pause_before_generating(settings):  # noqa: F811
    provider = FakeProvider(critiques=[0.95], analysis=analysis_with(question("Minor?", "low")))
    app, run_id = await interactive_run(settings, provider)
    assert "generate" in provider.calls
    assert app.state.store.load_record(run_id).pending["kind"] == "review"


async def test_approve_saves_the_run_as_an_example(settings):  # noqa: F811
    examples = FakeExamples()
    app, run_id = await interactive_run(settings, FakeProvider(critiques=[0.95]), examples=examples)
    async with client(app) as c:
        assert (await c.post(f"/api/runs/{run_id}/approve", json={"save": True})).status_code == 200
    await wait_for_tasks(app)

    record = app.state.store.load_record(run_id)
    assert record.status == "succeeded" and record.pending is None
    assert data(app, run_id, "reviewed")[-1] == {"action": "approve", "saved": True, "note": None}
    assert examples.saved[0]["run_id"] == run_id
    assert types(app, run_id)[-1] == "run_finished"


async def test_done_finishes_without_saving(settings):  # noqa: F811
    examples = FakeExamples()
    app, run_id = await interactive_run(settings, FakeProvider(critiques=[0.95]), examples=examples)
    async with client(app) as c:
        await c.post(f"/api/runs/{run_id}/approve", json={"save": False})
    await wait_for_tasks(app)
    assert app.state.store.load_record(run_id).status == "succeeded"
    assert examples.saved == []
    assert data(app, run_id, "reviewed")[-1]["action"] == "done"


async def test_refine_patches_the_region_and_keeps_the_users_version(settings):  # noqa: F811
    # The refinement scores lower than the first version, but the user asked for it.
    renderer = FakeRenderer(scores=[(0.95, 0.97), (0.80, 0.90)])
    provider = FakeProvider(critiques=[0.95, 0.80])
    app, run_id = await interactive_run(settings, provider, renderer)
    region = {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.1}
    async with client(app) as c:
        res = await c.post(
            f"/api/runs/{run_id}/refine",
            json={"region": region, "feedback": "Make the headline bolder"},
        )
        assert res.status_code == 200, res.text
    await wait_for_tasks(app)

    patch_prompt = provider.prompts["patch"][0]
    assert "Your feedback: Make the headline bolder" in patch_prompt
    assert "region x=0.10 y=0.20 w=0.30 h=0.10" in patch_prompt
    assert provider.images["patch"][0] == 4  # original, render, and both close-ups
    started = data(app, run_id, "iteration_started")[-1]
    assert started["kind"] == "refine" and started["iteration"] == 1
    finished = data(app, run_id, "iteration_finished")[-1]
    assert finished["decision"] == "refined" and finished["best_iteration"] == 1
    record = app.state.store.load_record(run_id)
    assert record.status == "awaiting_user" and record.pending["kind"] == "review"
    assert record.best_iteration == 1  # kept despite the lower score

    async with client(app) as c:
        await c.post(f"/api/runs/{run_id}/approve", json={"save": False})
    await wait_for_tasks(app)
    assert app.state.store.load_record(run_id).best_iteration == 1


async def test_resume_endpoints_check_what_the_run_waits_for(settings):  # noqa: F811
    app, run_id = await interactive_run(settings, FakeProvider(critiques=[0.95]))  # at review
    async with client(app) as c:
        res = await c.post(f"/api/runs/{run_id}/answer", json={"answers": []})
        assert res.status_code == 409 and "answers" in res.json()["detail"]
        assert (await c.post("/api/runs/" + "0" * 32 + "/approve", json={})).status_code == 404
        bad = await c.post(
            f"/api/runs/{run_id}/refine",
            json={"region": {"x": 2, "y": 0, "width": 0.1, "height": 0.1}, "feedback": "x"},
        )
        assert bad.status_code == 422
        empty = await c.post(
            f"/api/runs/{run_id}/refine",
            json={"region": {"x": 0, "y": 0, "width": 0.1, "height": 0.1}, "feedback": ""},
        )
        assert empty.status_code == 422

    # A non-interactive run never waits.
    plain = build_app(settings, FakeProvider(critiques=[0.95]), FakeRenderer(scores=[(0.95, 0.97)]))
    plain.state.knowledge = Knowledge()
    rid = (await start_run(plain)).json()["run_id"]
    await wait_for_tasks(plain)
    assert plain.state.store.load_record(rid).status == "succeeded"
    async with client(plain) as c:
        assert (await c.post(f"/api/runs/{rid}/approve", json={})).status_code == 409


async def test_events_continue_numbering_after_a_restart(settings):  # noqa: F811
    app, run_id = await interactive_run(settings, FakeProvider(critiques=[0.95]))
    before = app.state.bus.history(run_id)
    fresh = EventBus(app.state.store)  # a new process
    event = fresh.publish(run_id, "resumed", {"kind": "test"})
    assert event.seq == before[-1].seq + 1

    # A paused run's stream stays open after its history (it is still active).
    async def first_two():
        seen = []
        async for e in fresh.subscribe(run_id, after_seq=event.seq - 1):
            seen.append(e.type)
            if len(seen) == 2:
                return seen

    task = asyncio.create_task(first_two())
    await asyncio.sleep(0.01)
    assert not task.done()  # waiting for live events
    fresh.publish(run_id, "awaiting_user", {"kind": "review"})
    assert await asyncio.wait_for(task, 1) == ["resumed", "awaiting_user"]


async def test_restart_continues_a_run_from_its_checkpoint(settings):  # noqa: F811
    gate = asyncio.Event()
    provider = FakeProvider(critiques=[0.95], gate=gate)
    app = build_app(settings, provider, FakeRenderer(scores=[(0.95, 0.97)]))
    app.state.knowledge = Knowledge()
    run_id = (await start_run(app)).json()["run_id"]
    for _ in range(500):  # analyze etc. are checkpointed; generate blocks on the gate
        if "generate" in provider.calls:
            break
        await asyncio.sleep(0.01)
    assert "generate" in provider.calls
    for task in list(app.state.tasks):  # the server stops mid-run
        task.cancel()
    await asyncio.gather(*app.state.tasks, return_exceptions=True)
    assert app.state.store.load_record(run_id).status == "running"

    # New process: same run folder and (durable) checkpointer.
    provider2 = FakeProvider(critiques=[0.95])
    app2 = build_app(settings, provider2, FakeRenderer(scores=[(0.95, 0.97)]))
    app2.state.knowledge = Knowledge()
    app2.state.checkpointer = app.state.checkpointer
    app2.state.checkpointer_kind = "postgres"
    counts = await recover_runs(app2, settings, lambda _s: provider2)
    assert counts == {"continued": 1, "waiting": 0, "closed": 0, "skipped": 0}
    await wait_for_tasks(app2)

    assert provider2.calls[0] == "generate"  # analyze was not repeated
    record = app2.state.store.load_record(run_id)
    assert record.status == "succeeded"
    events = app2.state.bus.history(run_id)
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert "resumed" in [e.type for e in events]


async def test_restart_with_memory_checkpoints_closes_unfinished_runs(settings):  # noqa: F811
    app, run_id = await interactive_run(settings, FakeProvider(critiques=[0.95]))  # paused
    app2 = build_app(settings, FakeProvider(), FakeRenderer())
    app2.state.checkpointer_kind = "memory"
    counts = await recover_runs(app2, settings, lambda _s: FakeProvider())
    assert counts["closed"] == 1
    record = app2.state.store.load_record(run_id)
    assert record.status == "completed_with_errors"  # it had a scored version
    assert "in memory" in record.error
    assert app2.state.bus.history(run_id)[-1].type == "run_finished"


async def test_saving_an_unfinished_run_is_refused(settings):  # noqa: F811
    app, run_id = await interactive_run(
        settings, FakeProvider(critiques=[0.95]), examples=FakeExamples()
    )
    async with client(app) as c:
        res = await c.post(f"/api/runs/{run_id}/example")
    assert res.status_code == 409 and "not finished" in res.json()["detail"]


async def test_restart_leaves_benchmark_runs_to_the_eval_cli(settings):  # noqa: F811
    from app.runs.models import RunRecord

    app = build_app(settings, FakeProvider(), FakeRenderer())
    app.state.checkpointer_kind = "postgres"
    record = RunRecord(
        run_id="b" * 32,
        provider="fake",
        model="m",
        viewport={"width": 400, "height": 300},
        original_size=(400, 300),
        eval={"eval_id": "20261205-000000-x", "sample": "a", "variant": "full"},
    )
    app.state.store.create(record)
    counts = await recover_runs(app, settings, lambda _s: FakeProvider())
    assert counts == {"continued": 0, "waiting": 0, "closed": 0, "skipped": 1}
    assert app.state.store.load_record("b" * 32).status == "running"  # left to the eval CLI

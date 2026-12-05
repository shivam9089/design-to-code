"""Langfuse tracing (PLAN.md §14) with a fake Langfuse client: what a run's trace contains,
that content stays out unless enabled, and that tracing failures never break a run."""

import pytest

from app.observability import tracing
from app.rag.service import Knowledge
from tests.fakes import FakeProvider, FakeRenderer
from tests.test_runs_api import build_app, settings, start_run, wait_for_tasks  # noqa: F401


class FakeObservation:
    def __init__(self, client, parent, **kwargs):
        self.client, self.parent, self.kwargs = client, parent, kwargs
        self.children: list[FakeObservation] = []
        self.updates: dict = {}
        self.ended = False
        self.scores: dict[str, float] = {}

    def start_observation(self, **kwargs):
        child = FakeObservation(self.client, self, **kwargs)
        self.children.append(child)
        return child

    def update(self, **kwargs):
        self.updates.update(kwargs)
        return self

    def end(self, **_):
        self.ended = True
        return self

    def score_trace(self, *, name, value, **_):
        self.scores[name] = value

    def find(self, name):
        return [c for c in self.children if c.kwargs.get("name") == name]


class FakeLangfuse:
    def __init__(self, fail: bool = False):
        self.roots: list[FakeObservation] = []
        self.flushed = 0
        self.fail = fail

    def start_observation(self, **kwargs):
        if self.fail:
            raise RuntimeError("langfuse is down")
        root = FakeObservation(self, None, **kwargs)
        self.roots.append(root)
        return root

    def flush(self):
        self.flushed += 1


@pytest.fixture
def langfuse(monkeypatch):
    client = FakeLangfuse()
    monkeypatch.setattr(tracing, "get_client", lambda _settings: client)
    return client


async def run(settings, provider, renderer=None):  # noqa: F811
    app = build_app(settings, provider, renderer or FakeRenderer(scores=[(0.7, 0.8), (0.95, 0.99)]))
    app.state.knowledge = Knowledge()
    run_id = (await start_run(app)).json()["run_id"]
    await wait_for_tasks(app)
    return app, run_id


async def test_a_run_becomes_one_trace_with_steps_and_generations(settings, langfuse):  # noqa: F811
    app, run_id = await run(settings, FakeProvider(critiques=[0.7, 0.95]))

    (root,) = langfuse.roots
    assert root.kwargs["trace_context"] == {"trace_id": run_id}
    assert root.kwargs["name"] == "run" and root.kwargs["as_type"] == "agent"
    assert root.kwargs["input"]["provider"] == "fake" and root.ended
    steps = [c.kwargs["name"] for c in root.children]
    assert steps[:4] == ["analyze", "extract_tokens", "retrieve", "generate"]
    assert steps.count("evaluate") == 2 and "patch" in steps and steps[-1] == "finalize"
    assert all(c.ended for c in root.children)

    (gen,) = root.find("generate")[0].children
    assert gen.kwargs["as_type"] == "generation" and gen.kwargs["name"] == "llm:generate"
    assert gen.updates["usage_details"]["input"] == 1000
    assert gen.updates["cost_details"] == {"total": 0.01}
    assert gen.kwargs["input"] is None and gen.updates["output"] is None  # no content by default
    assert root.find("evaluate")[0].kwargs["as_type"] == "evaluator"

    record = app.state.store.load_record(run_id)
    assert root.updates["output"]["status"] == "succeeded"
    assert root.scores["similarity"] == pytest.approx(record.score)
    assert root.scores["first_similarity"] < root.scores["similarity"]
    assert langfuse.flushed == 1


async def test_prompts_are_traced_only_when_enabled(settings, langfuse):  # noqa: F811
    settings.langfuse_capture_content = True
    await run(settings, FakeProvider(critiques=[0.95]), FakeRenderer(scores=[(0.95, 0.99)]))
    gen = langfuse.roots[0].find("generate")[0].children[0]
    assert "Generate" in gen.kwargs["input"] or len(gen.kwargs["input"]) > 100
    assert "export default" in gen.updates["output"]


async def test_failed_steps_and_runs_are_marked_as_errors(settings, langfuse):  # noqa: F811
    from app.llm.base import LLMRefusalError

    provider = FakeProvider(errors={"generate": (1, LLMRefusalError("no"))})
    app, run_id = await run(settings, provider)
    root = langfuse.roots[0]
    generate = root.find("generate")[0]
    assert generate.updates["level"] == "ERROR" and generate.ended
    assert generate.children[0].updates["level"] == "ERROR"
    assert root.updates["level"] == "ERROR"
    assert app.state.store.load_record(run_id).status == "failed"


async def test_tracing_failures_never_break_a_run(settings, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tracing, "get_client", lambda _s: FakeLangfuse(fail=True))
    app, run_id = await run(
        settings, FakeProvider(critiques=[0.95]), FakeRenderer(scores=[(0.95, 0.99)])
    )
    assert app.state.store.load_record(run_id).status == "succeeded"


def test_tracing_is_off_without_keys(settings):  # noqa: F811
    assert not tracing.langfuse_configured(settings)
    assert tracing.tracer_for_run(settings, "a" * 32).enabled is False
    assert tracing.trace_url(settings, "a" * 32) is None

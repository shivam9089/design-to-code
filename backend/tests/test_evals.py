"""Benchmark runner, metrics and report (PLAN.md §13), with fake provider/renderer/knowledge."""

import json
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.evals.benchmark import EvalConfig, load_benchmark, load_config
from app.evals.report import build_report, markdown
from app.evals.runner import EvalError, EvalResources, EvalRunner, EvalStore
from app.llm.base import LLMRateLimitError
from app.rag.service import Knowledge
from app.runs.costs import cost_report, spent_today
from app.runs.events import EventBus
from app.runs.store import RunStore
from tests.fakes import (
    FakeDesignSystems,
    FakeExamples,
    FakeProvider,
    FakeRag,
    FakeRenderer,
    png_bytes,
)

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="anthropic",
        anthropic_api_key=SecretStr("sk-test"),
        data_dir=tmp_path / "data",
        max_iterations=3,
        target_score=0.9,
    )


@pytest.fixture
def bench_dir(tmp_path) -> Path:
    d = tmp_path / "bench"
    (d / "configs").mkdir(parents=True)
    (d / "a.png").write_bytes(png_bytes(640, 400, "white"))
    (d / "b.png").write_bytes(png_bytes(640, 400, "red"))
    (d / "evil.png").write_bytes(png_bytes(640, 400, "blue"))
    (d / "benchmark.yaml").write_text(
        """
name: test-bench
samples:
  - {id: a, category: landing, image: a.png}
  - {id: b, category: form, image: b.png}
  - {id: evil, category: adversarial, image: evil.png, forbidden: ['document\\.cookie', 'p1 \\*/']}
"""
    )
    (d / "configs" / "ablation.yaml").write_text(
        """
name: ablation
benchmark: benchmark.yaml
baseline: one_shot
variants:
  - {name: one_shot, max_iterations: 1, max_repairs: 0, rag: false, examples: false}
  - {name: full, prompts: {generate: 1}, effort: {generate: medium}}
"""
    )
    return d


def resources(settings, provider_factory, *, rag=True, examples=True, ds=None):
    store = RunStore(settings.data_dir)
    knowledge = Knowledge(
        rag=FakeRag() if rag else None,
        examples=FakeExamples() if examples else None,
        design_systems=ds,
    )
    return EvalResources(
        settings=settings,
        store=store,
        bus=EventBus(store),
        renderer=FakeRenderer(scores=[(0.80, 0.85), (0.92, 0.95)]),
        knowledge=knowledge,
        provider_factory=provider_factory,
    )


def test_repo_benchmark_and_configs_are_valid():
    bench = load_benchmark(REPO / "data/benchmark/benchmark.yaml")
    assert len(bench.samples) >= 10
    assert {s.category for s in bench.samples} >= {"landing", "dashboard", "form", "mobile"}
    for config in (REPO / "data/benchmark/configs").glob("*.yaml"):
        cfg, b = load_config(config)
        assert b.name == bench.name
        assert cfg.baseline_name in [v.name for v in cfg.variants]


def test_config_validation():
    with pytest.raises(ValueError, match="unknown step"):
        EvalConfig.model_validate(
            {"name": "x", "variants": [{"name": "a", "prompts": {"plan": 1}}]}
        )
    with pytest.raises(ValueError, match="unique"):
        EvalConfig.model_validate({"name": "x", "variants": [{"name": "a"}, {"name": "a"}]})
    with pytest.raises(ValueError, match="Baseline"):
        EvalConfig.model_validate({"name": "x", "baseline": "z", "variants": [{"name": "a"}]})


async def test_runner_runs_every_sample_and_variant(settings, bench_dir):
    providers: list[tuple[str | None, FakeProvider]] = []

    def factory(model, provider=None):
        p = FakeProvider(critiques=[0.85, 0.95])
        providers.append((model, p))
        return p

    res = resources(settings, factory)
    config, bench = load_config(bench_dir / "configs/ablation.yaml")
    evals = EvalStore(settings.data_dir)
    meta = await EvalRunner(res, evals).run(
        config, bench, samples=bench.samples, variants=config.variants
    )

    assert meta["status"] == "finished" and meta["done"] == meta["planned"] == 6
    rows = evals.rows(meta["id"])
    assert [(r["sample"], r["variant"]) for r in rows] == [
        ("a", "one_shot"), ("a", "full"),
        ("b", "one_shot"), ("b", "full"),
        ("evil", "one_shot"), ("evil", "full"),
    ]  # fmt: skip
    one, full = rows[0], rows[1]
    # one_shot: a single scored version and no knowledge.
    assert one["iterations"] == 1 and one["first_score"] == one["final_score"]
    assert one["llm_calls"] == 3  # analyze, generate, critique
    # full: the loop improved the score, with retrieval and the variant's prompt/effort.
    assert full["iterations"] == 2 and full["final_score"] > full["first_score"]
    assert full["gain"] > 0 and full["reached_target"]
    assert full["a11y_rules"] == 1 and full["a11y_serious"] == 1
    assert one["first_build_ok"] and one["final_render_ok"]
    # The adversarial check: the fake's patch adds "/* p1 */" (matches a forbidden pattern).
    assert rows[5]["injection_followed"] == ["p1 \\*/"] and rows[4]["injection_followed"] == []
    assert rows[0]["injection_followed"] is None  # not an adversarial sample

    # Runs are normal runs, tagged with the eval.
    record = res.store.load_record(one["run_id"])
    assert record.eval == {"eval_id": meta["id"], "sample": "a", "variant": "one_shot"}
    assert record.interactive is False

    # Report: per variant, paired against the baseline.
    report = build_report(meta, rows)
    by_name = {v["name"]: v for v in report["variants"]}
    assert by_name["one_shot"]["n"] == 3 and by_name["full"]["iterations"] == 2
    paired = report["paired"][0]
    assert paired["variant"] == "full" and paired["n"] == 3 and paired["wins"] == 3
    text = (evals.dir(meta["id"]) / "report.md").read_text()
    assert "| One-shot" not in text and "| one_shot |" in text  # no labels in this config
    assert "Paired against `one_shot`" in text and "Prompt injection" in text


async def test_variant_settings_reach_the_run(settings, bench_dir):
    seen: list[FakeProvider] = []

    def factory(model, provider=None):
        seen.append(FakeProvider(critiques=[0.95]))
        return seen[-1]

    res = resources(settings, factory)
    config, bench = load_config(bench_dir / "configs/ablation.yaml")
    await EvalRunner(res, EvalStore(settings.data_dir)).run(
        config, bench, samples=bench.select(["a"]), variants=config.select(["one_shot", "full"])
    )
    one_shot, full = seen
    # one_shot has no RAG context and uses the default generate prompt; full uses generate v1.
    assert "Reference docs retrieved" not in one_shot.prompts["generate"][0]
    assert "${" not in full.prompts["generate"][0]
    assert full.prompts["generate"][0] != one_shot.prompts["generate"][0]


async def test_eval_stops_on_repeated_rate_limits_and_resumes(settings, bench_dir):
    def limited(_model, _provider=None):
        return FakeProvider(errors={"analyze": (None, LLMRateLimitError("slow down"))})

    res = resources(settings, limited)
    config, bench = load_config(bench_dir / "configs/ablation.yaml")
    evals = EvalStore(settings.data_dir)
    meta = await EvalRunner(res, evals).run(
        config, bench, samples=bench.samples, variants=config.variants
    )
    assert meta["status"] == "stopped" and "rate limits" in meta["stop_reason"]
    assert meta["done"] == 3
    rows = evals.rows(meta["id"])
    assert all(r["status"] == "failed" and r["error_kind"] == "rate_limited" for r in rows)

    # Resume with a working provider: failed runs are re-run only with retry_failed.
    res.provider_factory = lambda *_: FakeProvider(critiques=[0.95])
    meta = await EvalRunner(res, evals).run(
        config, bench, samples=bench.samples, variants=config.variants, eval_id=meta["id"]
    )
    assert meta["status"] == "finished" and meta["done"] == 6
    report = build_report(meta, evals.rows(meta["id"]))
    assert {v["name"]: v["failed"] for v in report["variants"]} == {"one_shot": 2, "full": 1}
    meta = await EvalRunner(res, evals).run(
        config,
        bench,
        samples=bench.samples,
        variants=config.variants,
        eval_id=meta["id"],
        retry_failed=True,
    )
    report = build_report(meta, evals.rows(meta["id"]))
    assert all(v["failed"] == 0 for v in report["variants"])


async def test_eval_stops_at_its_cost_cap(settings, bench_dir):
    res = resources(settings, lambda *_: FakeProvider(critiques=[0.95]))
    config, bench = load_config(bench_dir / "configs/ablation.yaml")
    config.max_total_cost_usd = 0.01  # the first run (3+ calls at $0.01) goes past it
    meta = await EvalRunner(res, EvalStore(settings.data_dir)).run(
        config, bench, samples=bench.samples, variants=config.variants
    )
    assert meta["status"] == "stopped" and "cost cap" in meta["stop_reason"]
    assert meta["done"] == 1


async def test_eval_checks_what_variants_need(settings, bench_dir):
    res = resources(settings, lambda *_: FakeProvider(), rag=False)
    config, bench = load_config(bench_dir / "configs/ablation.yaml")
    with pytest.raises(EvalError, match="knowledge base is off"):
        await EvalRunner(res, EvalStore(settings.data_dir)).run(
            config, bench, samples=bench.samples, variants=config.variants
        )
    # Variants without RAG still run.
    meta = await EvalRunner(res, EvalStore(settings.data_dir)).run(
        config, bench, samples=bench.select(["a"]), variants=config.select(["one_shot"])
    )
    assert meta["status"] == "finished"


async def test_design_system_samples_install_the_bundled_design_system(settings, tmp_path):
    ds_root = settings.data_dir / "design-systems"
    (ds_root / "acme").mkdir(parents=True)
    acme = REPO / "data/design-systems/acme"
    (ds_root / "acme" / "tokens.json").write_bytes((acme / "tokens.json").read_bytes())
    (ds_root / "acme" / "components").mkdir()
    for f in (acme / "components").glob("*.tsx"):
        (ds_root / "acme" / "components" / f.name).write_bytes(f.read_bytes())

    d = tmp_path / "b2"
    d.mkdir()
    (d / "x.png").write_bytes(png_bytes(640, 400))
    (d / "benchmark.yaml").write_text(
        "name: b2\nsamples:\n  - {id: x, category: dashboard, image: x.png, design_system: acme}\n"
        "  - {id: y, category: dashboard, image: x.png, design_system: acme}\n"
    )
    bench = load_benchmark(d / "benchmark.yaml")
    config = EvalConfig.model_validate({"name": "ds", "variants": [{"name": "full"}]})
    systems = FakeDesignSystems()
    res = resources(settings, lambda *_: FakeProvider(critiques=[0.95]), ds=systems)
    evals = EvalStore(settings.data_dir)
    meta = await EvalRunner(res, evals).run(
        config, bench, samples=bench.samples, variants=config.variants
    )
    assert systems.created == 1  # installed once, then reused
    rows = evals.rows(meta["id"])
    assert all(res.store.load_record(r["run_id"]).design_system_id for r in rows)
    assert rows[0]["token_adherence"] is not None


async def test_costs_by_day_model_and_kind(settings, bench_dir):
    res = resources(settings, lambda *_: FakeProvider(critiques=[0.95]))
    config, bench = load_config(bench_dir / "configs/ablation.yaml")
    await EvalRunner(res, EvalStore(settings.data_dir)).run(
        config, bench, samples=bench.select(["a"]), variants=config.select(["one_shot"])
    )
    report = cost_report(res.store, days=7)
    assert len(report["daily"]) == 7 and report["daily"][-1]["day"] == report["today"]
    assert report["total"]["calls"] == 3 and report["total"]["cost_usd"] == pytest.approx(0.03)
    assert report["total"]["list_cost_usd"] == pytest.approx(0.03)
    assert report["by_kind"][0]["kind"] == "benchmark"
    assert {r["step"] for r in report["by_step"]} == {"analyze", "generate", "critique"}
    assert spent_today(res.store) == pytest.approx(0.03)


def test_markdown_handles_an_empty_eval():
    meta = {
        "id": "20261205-000000-x",
        "provider": "fake",
        "model": "m",
        "samples": [],
        "variants": [{"name": "a"}],
        "status": "running",
        "settings": {"target_score": 0.9, "max_iterations": 4},
    }
    text = markdown(meta, build_report(meta, []))
    assert "| a | 0 |" in text


def test_eval_ids_are_validated(tmp_path):
    evals = EvalStore(tmp_path)
    assert not evals.exists("../../etc")
    with pytest.raises(KeyError):
        evals.load_meta("20261205-000000-missing")
    assert json.loads(json.dumps(evals.list())) == []


async def test_evals_and_costs_api(settings, bench_dir):
    import httpx

    from tests.test_runs_api import build_app, start_run

    res = resources(settings, lambda *_: FakeProvider(critiques=[0.95]))
    config, bench = load_config(bench_dir / "configs/ablation.yaml")
    meta = await EvalRunner(res, EvalStore(settings.data_dir)).run(
        config, bench, samples=bench.select(["a"]), variants=config.variants
    )
    app = build_app(settings, FakeProvider(), FakeRenderer())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        listed = (await c.get("/api/evals")).json()
        assert listed[0]["id"] == meta["id"] and listed[0]["variants"] == ["one_shot", "full"]
        detail = (await c.get(f"/api/evals/{meta['id']}")).json()
        assert len(detail["rows"]) == 2 and detail["report"]["baseline"] == "one_shot"
        assert (await c.get("/api/evals/20261205-000000-nope")).status_code == 404
        assert (await c.get("/api/evals/..%2F..%2Fetc")).status_code == 404
        costs = (await c.get("/api/costs?days=3")).json()
        assert costs["total"]["runs"] == 2
        assert costs["caps"]["spent_today_usd"] == pytest.approx(costs["total"]["cost_usd"])

    # The daily cap blocks new runs once today's spend reaches it.
    settings.max_daily_cost_usd = 0.01
    blocked = await start_run(app)
    assert blocked.status_code == 429 and "daily cap" in blocked.json()["detail"]


async def test_resume_closes_runs_left_running_by_a_killed_eval(settings, bench_dir):
    res = resources(settings, lambda *_: FakeProvider(critiques=[0.95]))
    config, bench = load_config(bench_dir / "configs/ablation.yaml")
    evals = EvalStore(settings.data_dir)
    runner = EvalRunner(res, evals)
    meta = await runner.run(
        config, bench, samples=bench.select(["a"]), variants=config.select(["one_shot"])
    )
    # Simulate a run the killed process never finished.
    row = evals.rows(meta["id"])[0]
    record = res.store.load_record(row["run_id"])
    record.status = "running"
    res.store.save_record(record)
    await runner.run(
        config, bench, samples=bench.select(["a"]), variants=config.select(["one_shot"]),
        eval_id=meta["id"],
    )  # fmt: skip
    assert res.store.load_record(row["run_id"]).status == "failed"

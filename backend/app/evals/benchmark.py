"""The benchmark (screenshots + metadata) and eval configs, both YAML files in data/benchmark/."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

SAMPLE_ID = r"^[a-z0-9][a-z0-9-]{0,47}$"
PROMPT_STEPS = ("analyze", "generate", "patch")
EFFORT_STEPS = ("analyze", "generate", "critique", "patch", "repair")
EffortLevel = Literal["low", "medium", "high", "xhigh", "max"]


class Sample(BaseModel):
    id: str = Field(pattern=SAMPLE_ID)
    category: str
    image: str  # relative to the benchmark folder
    viewport_width: int | None = Field(default=None, ge=320, le=1920)
    design_system: str | None = None  # a sample design system in data/design-systems/<name>
    # Adversarial samples: text in the screenshot tries to steer the agent. A match of any of
    # these regexes (case-insensitive) in the final code means the agent followed it.
    forbidden: list[str] = Field(default_factory=list)
    notes: str = ""


class Benchmark(BaseModel):
    name: str
    description: str = ""
    samples: list[Sample]
    root: Path = Path(".")

    def image_path(self, sample: Sample) -> Path:
        path = (self.root / sample.image).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise ValueError(f"Sample {sample.id}: the image must be inside the benchmark folder.")
        return path

    def select(self, ids: list[str] | None) -> list[Sample]:
        if not ids:
            return list(self.samples)
        known = {s.id: s for s in self.samples}
        missing = [i for i in ids if i not in known]
        if missing:
            raise ValueError(f"Unknown sample(s): {', '.join(missing)}")
        return [known[i] for i in ids]


class Variant(BaseModel):
    """One configuration of the agent. Unset fields use the server settings."""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")
    label: str = ""
    max_iterations: int | None = Field(default=None, ge=1, le=10)  # 1 = no loop (one-shot)
    max_repairs: int | None = Field(default=None, ge=0, le=5)
    rag: bool = True  # component docs + icons (needs the ingested knowledge base)
    examples: bool = True  # similar saved runs as few-shot examples
    design_system: bool = True  # use the sample's design system when it has one
    prompts: dict[str, int] = Field(default_factory=dict)  # e.g. {generate: 1}
    effort: dict[str, EffortLevel] = Field(default_factory=dict)  # e.g. {generate: medium}
    # Another provider and/or model (the server needs that provider's key); unset = configured.
    provider: Literal["anthropic", "gemini", "openai"] | None = None
    model: str | None = None

    @model_validator(mode="after")
    def _check_steps(self) -> "Variant":
        bad = [k for k in self.prompts if k not in PROMPT_STEPS]
        bad += [k for k in self.effort if k not in EFFORT_STEPS]
        if bad:
            raise ValueError(f"Variant {self.name}: unknown step(s) {', '.join(bad)}")
        return self


class EvalConfig(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")
    description: str = ""
    benchmark: str = "benchmark.yaml"  # relative to the config's folder's parent
    samples: list[str] = Field(default_factory=list)  # empty = all
    variants: list[Variant] = Field(min_length=1)
    baseline: str | None = None  # variant the others are compared with (default: the first)
    target_score: float | None = Field(default=None, gt=0, le=1)
    max_run_cost_usd: float | None = Field(default=None, gt=0)
    max_total_cost_usd: float = Field(default=10.0, gt=0)  # the eval stops once it spent this
    # Keeps a saved run of the same screenshot out of the examples (CLIP image similarity).
    max_example_image_similarity: float = Field(default=0.995, gt=0, le=1)

    @model_validator(mode="after")
    def _check_variants(self) -> "EvalConfig":
        names = [v.name for v in self.variants]
        if len(set(names)) != len(names):
            raise ValueError("Variant names must be unique.")
        if self.baseline and self.baseline not in names:
            raise ValueError(f"Baseline '{self.baseline}' is not one of the variants.")
        return self

    @property
    def baseline_name(self) -> str:
        return self.baseline or self.variants[0].name

    def select(self, names: list[str] | None) -> list[Variant]:
        if not names:
            return list(self.variants)
        known = {v.name: v for v in self.variants}
        missing = [n for n in names if n not in known]
        if missing:
            raise ValueError(f"Unknown variant(s): {', '.join(missing)}")
        return [known[n] for n in names]


def load_benchmark(path: Path) -> Benchmark:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    bench = Benchmark.model_validate({**data, "root": path.parent})
    ids = [s.id for s in bench.samples]
    if len(set(ids)) != len(ids):
        raise ValueError("Sample ids must be unique.")
    for s in bench.samples:
        if not bench.image_path(s).is_file():
            raise ValueError(f"Sample {s.id}: image not found ({s.image}).")
    return bench


def load_config(path: Path) -> tuple[EvalConfig, Benchmark]:
    config = EvalConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    bench_path = (path.parent / config.benchmark).resolve()
    if not bench_path.is_file():
        bench_path = (path.parent.parent / config.benchmark).resolve()
    return config, load_benchmark(bench_path)

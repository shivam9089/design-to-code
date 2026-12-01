"""Versioned prompt templates (`<name>.v<N>.md`). Variables use `${name}` (string.Template)."""

from functools import cache
from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).parent


@cache
def load(name: str, version: int = 1) -> Template:
    return Template((PROMPTS_DIR / f"{name}.v{version}.md").read_text(encoding="utf-8"))


def render(name: str, version: int = 1, **values: object) -> str:
    # substitute() raises KeyError on a missing variable, which catches template typos early.
    return load(name, version).substitute(**{k: str(v) for k, v in values.items()})


def system_prompt() -> str:
    return load("system").template.strip()

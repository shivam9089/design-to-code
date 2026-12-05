"""Shared FastAPI dependencies. Tests override these to inject fakes."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from fastapi import Request

from app.llm.base import LLMProvider
from app.llm.registry import get_provider
from app.renderer_client import RendererClient
from app.runs.events import EventBus
from app.runs.store import RunStore

if TYPE_CHECKING:
    from app.rag.service import Knowledge

# get_provider(settings, *, api_key=None, model=None, provider=None) — the keyword arguments
# carry a visitor's key (BYOK).
ProviderFactory = Callable[..., LLMProvider]


def get_store(request: Request) -> RunStore:
    return request.app.state.store


def get_bus(request: Request) -> EventBus:
    return request.app.state.bus


def get_renderer(request: Request) -> RendererClient:
    return request.app.state.renderer


def get_provider_factory() -> ProviderFactory:
    return get_provider


def get_knowledge(request: Request) -> "Knowledge":
    from app.rag.service import Knowledge

    return getattr(request.app.state, "knowledge", None) or Knowledge()

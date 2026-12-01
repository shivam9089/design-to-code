"""Shared FastAPI dependencies. Tests override these to inject fakes."""

from collections.abc import Callable

from fastapi import Request

from app.core.config import Settings
from app.llm.base import LLMProvider
from app.llm.registry import get_provider
from app.renderer_client import RendererClient
from app.runs.events import EventBus
from app.runs.store import RunStore

ProviderFactory = Callable[[Settings], LLMProvider]


def get_store(request: Request) -> RunStore:
    return request.app.state.store


def get_bus(request: Request) -> EventBus:
    return request.app.state.bus


def get_renderer(request: Request) -> RendererClient:
    return request.app.state.renderer


def get_provider_factory() -> ProviderFactory:
    return get_provider

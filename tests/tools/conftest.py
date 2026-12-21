"""
MCP tool test fixtures

Runs the real FastMCP server in-memory against a TimelineService backed by
in-memory SQLite, an ephemeral Chroma collection and a deterministic fake
embedder, with the authenticated user patched so tests can switch it.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from uuid import UUID

import pytest
from fastmcp import Client

from tests.adapters.conftest import chroma_adapter, sqlite_adapter  # noqa: F401
from tests.services.conftest import embedder  # noqa: F401
from timelines_mcp import dependencies
from timelines_mcp.domain.repository import TimelineRepository
from timelines_mcp.server import mcp
from timelines_mcp.services.timeline_service import TimelineService
from timelines_mcp.tools import _common

USER_A = UUID("00000000-0000-0000-0000-00000000000a")
USER_B = UUID("00000000-0000-0000-0000-00000000000b")


class UserSwitch:
    """Mutable current user for tests."""

    def __init__(self) -> None:
        self.user_id = USER_A

    @property
    def id(self) -> UUID:
        return self.user_id

    @id.setter
    def id(self, value: UUID) -> None:
        self.user_id = value


@pytest.fixture
async def service(
    sqlite_adapter,  # noqa: F811
    chroma_adapter,  # noqa: F811
    embedder,  # noqa: F811
    monkeypatch,
) -> AsyncIterator[TimelineService]:
    repo = TimelineRepository(storage=sqlite_adapter, vector=chroma_adapter)
    svc = TimelineService(repository=repo, embedder=embedder)
    await svc.initialize()
    monkeypatch.setattr(dependencies, "_service", svc)
    yield svc
    await svc.close()


@pytest.fixture
def user(monkeypatch) -> UserSwitch:
    switch = UserSwitch()
    monkeypatch.setattr(_common, "get_user_id", lambda: switch.user_id)
    return switch


@pytest.fixture
def current_user(service, user) -> UserSwitch:
    """Alias of `user` used by the project tool tests"""
    return user


@pytest.fixture
async def client(current_user) -> AsyncIterator[Client]:
    async with Client(mcp) as c:
        yield c


@pytest.fixture
async def call(service, user) -> AsyncIterator[Callable[..., Awaitable[Any]]]:
    """call(tool_name, **args) -> structured result (raises ToolError on failure)."""
    async with Client(mcp) as client:

        async def _call(tool: str, /, **kwargs: Any) -> Any:
            result = await client.call_tool(tool, kwargs)
            content = result.structured_content
            # Non-object return values (lists) are wrapped as {"result": ...}
            if isinstance(content, dict) and set(content) == {"result"}:
                return content["result"]
            return content

        yield _call


@pytest.fixture
async def project(call) -> dict[str, Any]:
    return await call("create_project", name="Saga", description="A test world")


@pytest.fixture
async def timeline(call, project) -> dict[str, Any]:
    return await call("create_timeline", project_id=project["id"], name="Main")

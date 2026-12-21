"""
Tool test fixtures

Runs tools through an in-memory FastMCP client with the service and
user identity patched, so no files or network are touched.
"""

from uuid import UUID, uuid4

import pytest
from fastmcp import Client

from tests.adapters.conftest import chroma_adapter, sqlite_adapter  # noqa: F401
from tests.services.conftest import embedder, service  # noqa: F401
from timelines_mcp.server import mcp
from timelines_mcp.tools import project_tools


class CurrentUser:
    """Mutable holder so a test can switch the authenticated user"""

    def __init__(self) -> None:
        self.id: UUID = uuid4()


@pytest.fixture
def current_user(monkeypatch, service):  # noqa: F811
    user = CurrentUser()

    async def fake_get_service():
        return service

    monkeypatch.setattr(project_tools, "get_service", fake_get_service)
    monkeypatch.setattr(project_tools, "get_user_id", lambda: user.id)
    return user


@pytest.fixture
async def client(current_user):
    async with Client(mcp) as c:
        yield c

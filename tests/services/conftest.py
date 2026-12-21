"""
Service test fixtures

Provides a TimelineService wired to real in-memory adapters.
"""

import pytest

from tests.adapters.conftest import chroma_adapter, sqlite_adapter  # noqa: F401
from timelines_mcp.domain.repository import TimelineRepository
from timelines_mcp.services.timeline_service import TimelineService


@pytest.fixture
async def service(sqlite_adapter, chroma_adapter):  # noqa: F811
    """TimelineService backed by in-memory SQLite and Chroma"""
    repo = TimelineRepository(storage=sqlite_adapter, vector=chroma_adapter)
    svc = TimelineService(repository=repo)
    await svc.initialize()
    yield svc
    await svc.close()

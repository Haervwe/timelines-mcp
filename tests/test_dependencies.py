"""
Tests for lazily created shared config and service
"""

import pytest

from timelines_mcp import dependencies
from timelines_mcp.services.timeline_service import TimelineService
from timelines_mcp.settings.config import DatabaseConfig


@pytest.fixture
def fresh_dependencies(monkeypatch, tmp_path):
    """Reset singletons and point storage at a temp directory"""
    monkeypatch.setattr(dependencies, "_service", None)
    monkeypatch.setattr(dependencies, "_config", None)
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "timelines.db"))
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    return tmp_path


def test_get_config_loads_env_once(fresh_dependencies):
    config = dependencies.get_config()

    assert isinstance(config, DatabaseConfig)
    assert config.sqlite_path == fresh_dependencies / "timelines.db"
    assert dependencies.get_config() is config


async def test_get_service_initializes_once(fresh_dependencies):
    service = await dependencies.get_service()
    try:
        assert isinstance(service, TimelineService)
        assert await dependencies.get_service() is service
        assert (fresh_dependencies / "timelines.db").exists()
    finally:
        await service.close()

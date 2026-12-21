"""
Tests for lazily created shared config and service
"""

from uuid import uuid4

import pytest

from timelines_mcp import dependencies
from timelines_mcp.services.timeline_service import TimelineService
from timelines_mcp.settings.config import DatabaseConfig, default_data_dir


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


async def test_close_service_closes_and_forgets(fresh_dependencies):
    service = await dependencies.get_service()

    await dependencies.close_service()

    with pytest.raises(RuntimeError, match="not initialized"):
        await service.get_project(uuid4())
    assert dependencies._service is None
    await dependencies.close_service()  # nothing to close: no error


async def test_server_lifespan_closes_service(fresh_dependencies):
    from timelines_mcp.server import lifespan, mcp

    async with lifespan(mcp):
        service = await dependencies.get_service()
        assert await service.list_user_projects(uuid4()) == []

    assert dependencies._service is None


class TestDataPaths:
    def test_defaults_do_not_depend_on_working_directory(self, monkeypatch, tmp_path):
        for name in ("TIMELINES_DATA_DIR", "SQLITE_PATH", "CHROMA_PERSIST_DIR"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.chdir(tmp_path)

        config = DatabaseConfig.from_env()

        assert config.sqlite_path.is_absolute()
        assert config.sqlite_path == default_data_dir() / "timelines.db"
        assert config.chroma_persist_dir == default_data_dir() / "chroma_db"
        assert tmp_path not in config.sqlite_path.parents
        assert DatabaseConfig().sqlite_path == config.sqlite_path
        assert DatabaseConfig().chroma_persist_dir == config.chroma_persist_dir

    def test_data_dir_override(self, monkeypatch, tmp_path):
        monkeypatch.delenv("SQLITE_PATH", raising=False)
        monkeypatch.delenv("CHROMA_PERSIST_DIR", raising=False)
        monkeypatch.setenv("TIMELINES_DATA_DIR", str(tmp_path))

        config = DatabaseConfig.from_env()

        assert config.sqlite_path == tmp_path / "timelines.db"
        assert config.chroma_persist_dir == tmp_path / "chroma_db"

    def test_explicit_paths_win(self, monkeypatch, tmp_path):
        monkeypatch.setenv("TIMELINES_DATA_DIR", str(tmp_path / "ignored"))
        monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "a.db"))
        monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "vectors"))

        config = DatabaseConfig.from_env()

        assert config.sqlite_path == tmp_path / "a.db"
        assert config.chroma_persist_dir == tmp_path / "vectors"

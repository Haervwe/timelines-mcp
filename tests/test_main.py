"""
Tests for the `python -m timelines_mcp` entry point
"""

import asyncio
import runpy
from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from tests.services.conftest import FakeEmbedder
from timelines_mcp import __main__ as entry
from timelines_mcp import dependencies
from timelines_mcp.domain.models import EntityType, EventType
from timelines_mcp.server import mcp


@pytest.fixture
def run(monkeypatch):
    fake_run = MagicMock()
    monkeypatch.setattr(mcp, "run", fake_run)
    return fake_run


def test_defaults_to_stdio(monkeypatch, run):
    monkeypatch.delenv("FASTMCP_TRANSPORT", raising=False)

    entry.main([])

    run.assert_called_once_with()


def test_http_uses_defaults(monkeypatch, run):
    monkeypatch.setenv("FASTMCP_TRANSPORT", "HTTP")
    monkeypatch.delenv("FASTMCP_HOST", raising=False)
    monkeypatch.delenv("FASTMCP_PORT", raising=False)

    entry.main([])

    run.assert_called_once_with(transport="http", host="127.0.0.1", port=8000)


def test_http_uses_env_host_and_port(monkeypatch, run):
    monkeypatch.setenv("FASTMCP_TRANSPORT", "http")
    monkeypatch.setenv("FASTMCP_HOST", "127.0.0.1")
    monkeypatch.setenv("FASTMCP_PORT", "9001")

    entry.main([])

    run.assert_called_once_with(transport="http", host="127.0.0.1", port=9001)


@pytest.mark.filterwarnings("ignore::RuntimeWarning")
def test_module_runs_main(monkeypatch, run):
    monkeypatch.delenv("FASTMCP_TRANSPORT", raising=False)

    monkeypatch.setattr("sys.argv", ["timelines-mcp"])

    runpy.run_module("timelines_mcp.__main__", run_name="__main__")

    run.assert_called_once_with()


def test_serve_command(monkeypatch, run):
    monkeypatch.delenv("FASTMCP_TRANSPORT", raising=False)

    entry.main(["serve"])

    run.assert_called_once_with()


def test_reindex_command(monkeypatch, tmp_path, run, capsys):
    monkeypatch.setattr(dependencies, "_service", None)
    monkeypatch.setattr(dependencies, "_config", None)
    monkeypatch.setenv("TIMELINES_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SQLITE_PATH", raising=False)
    monkeypatch.delenv("CHROMA_PERSIST_DIR", raising=False)
    monkeypatch.setattr(dependencies, "get_embedding_provider", lambda config: FakeEmbedder())

    async def seed() -> None:
        service = await dependencies.get_service()
        project = await service.create_project(uuid4(), "Saga")
        timeline = await service.create_timeline(project.id, project.user_id, "Main")
        await service.add_event(timeline.id, datetime.now(UTC), EventType.OBSERVATION, "one")
        await service.create_entity(project.id, EntityType.CHARACTER, "Ana", "hero")
        await dependencies.close_service()

    asyncio.run(seed())

    entry.main(["reindex"])

    assert capsys.readouterr().out == "Indexed 1 events and 1 entities.\n"
    assert dependencies._service is None
    run.assert_not_called()


def test_reindex_command_reports_disabled_search(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(dependencies, "_service", None)
    monkeypatch.setattr(dependencies, "_config", None)
    monkeypatch.setenv("TIMELINES_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SQLITE_PATH", raising=False)
    monkeypatch.delenv("CHROMA_PERSIST_DIR", raising=False)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "none")

    with pytest.raises(SystemExit) as exit_info:
        entry.main(["reindex"])

    assert exit_info.value.code == 1
    assert "EMBEDDING_PROVIDER=none" in capsys.readouterr().err

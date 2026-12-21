"""
Tests for the `python -m timelines_mcp` entry point
"""

import runpy
from unittest.mock import MagicMock

import pytest

from timelines_mcp import __main__ as entry
from timelines_mcp.server import mcp


@pytest.fixture
def run(monkeypatch):
    fake_run = MagicMock()
    monkeypatch.setattr(mcp, "run", fake_run)
    return fake_run


def test_defaults_to_stdio(monkeypatch, run):
    monkeypatch.delenv("FASTMCP_TRANSPORT", raising=False)

    entry.main()

    run.assert_called_once_with()


def test_http_uses_defaults(monkeypatch, run):
    monkeypatch.setenv("FASTMCP_TRANSPORT", "HTTP")
    monkeypatch.delenv("FASTMCP_HOST", raising=False)
    monkeypatch.delenv("FASTMCP_PORT", raising=False)

    entry.main()

    run.assert_called_once_with(transport="http", host="127.0.0.1", port=8000)


def test_http_uses_env_host_and_port(monkeypatch, run):
    monkeypatch.setenv("FASTMCP_TRANSPORT", "http")
    monkeypatch.setenv("FASTMCP_HOST", "127.0.0.1")
    monkeypatch.setenv("FASTMCP_PORT", "9001")

    entry.main()

    run.assert_called_once_with(transport="http", host="127.0.0.1", port=9001)


@pytest.mark.filterwarnings("ignore::RuntimeWarning")
def test_module_runs_main(monkeypatch, run):
    monkeypatch.delenv("FASTMCP_TRANSPORT", raising=False)

    runpy.run_module("timelines_mcp.__main__", run_name="__main__")

    run.assert_called_once_with()

"""
Tests for project MCP tools, called through the FastMCP protocol
"""

from datetime import datetime
from uuid import UUID, uuid4

import pytest
from fastmcp.exceptions import ToolError


async def test_tools_are_registered(client):
    names = {tool.name for tool in await client.list_tools()}

    assert {"create_project", "list_projects", "get_project"} <= names


async def test_create_project(client, current_user):
    result = await client.call_tool(
        "create_project", {"name": "Saga", "description": "A long story"}
    )
    data = result.data

    UUID(data["id"])
    assert data["user_id"] == str(current_user.id)
    assert data["name"] == "Saga"
    assert data["description"] == "A long story"
    datetime.fromisoformat(data["created_at"])


async def test_create_project_without_description(client):
    result = await client.call_tool("create_project", {"name": "Untitled"})

    assert result.data["description"] is None


async def list_projects(client):
    # List-returning tools are wrapped as {"result": [...]} in structured output
    result = await client.call_tool("list_projects", {})
    return result.structured_content["result"]


async def test_list_projects_only_returns_own(client, current_user):
    first = (await client.call_tool("create_project", {"name": "One"})).data
    second = (await client.call_tool("create_project", {"name": "Two"})).data

    current_user.id = uuid4()
    await client.call_tool("create_project", {"name": "Someone else's"})
    assert [p["name"] for p in await list_projects(client)] == [
        "Someone else's"
    ]

    current_user.id = UUID(first["user_id"])
    projects = await list_projects(client)
    assert {p["id"] for p in projects} == {first["id"], second["id"]}
    assert set(projects[0]) == {"id", "name", "description", "created_at"}


async def test_list_projects_empty(client):
    assert await list_projects(client) == []


async def test_get_project(client):
    created = (await client.call_tool("create_project", {"name": "Saga"})).data

    fetched = (await client.call_tool("get_project", {"project_id": created["id"]})).data

    assert fetched == {k: created[k] for k in ("id", "name", "description", "created_at")}


async def test_get_project_not_found(client):
    missing = str(uuid4())

    with pytest.raises(ToolError, match="not found"):
        await client.call_tool("get_project", {"project_id": missing})


async def test_get_project_of_another_user_denied(client, current_user):
    created = (await client.call_tool("create_project", {"name": "Private"})).data
    current_user.id = uuid4()

    with pytest.raises(ToolError, match="Access denied"):
        await client.call_tool("get_project", {"project_id": created["id"]})

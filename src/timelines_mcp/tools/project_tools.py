"""
Project Management Tools

Tools for creating and managing projects (top-level containers for timelines).
"""

from typing import Any

from ..dependencies import get_service
from ..server import mcp
from ._common import current_user, project_to_dict, require_project


@mcp.tool
async def create_project(name: str, description: str | None = None) -> dict[str, Any]:
    """
    Create a new project for organizing timelines.

    Args:
        name: Project name
        description: Optional project description

    Returns:
        Project details including id, name, description, created_at
    """
    service = await get_service()
    project = await service.create_project(
        user_id=current_user(),
        name=name,
        description=description,
    )
    return project_to_dict(project)


@mcp.tool
async def list_projects() -> list[dict[str, Any]]:
    """
    List all projects for the authenticated user.

    Returns:
        List of projects with their details
    """
    service = await get_service()
    projects = await service.list_user_projects(current_user())
    return [project_to_dict(p) for p in projects]


@mcp.tool
async def get_project(project_id: str) -> dict[str, Any]:
    """
    Get details of a specific project.

    Args:
        project_id: UUID of the project

    Returns:
        Project details

    Raises:
        ValueError: If project not found or user doesn't have access
    """
    service = await get_service()
    project = await require_project(service, project_id)
    return project_to_dict(project)

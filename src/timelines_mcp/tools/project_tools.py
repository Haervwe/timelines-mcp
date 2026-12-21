"""
Project Management Tools

Tools for creating and managing projects (top-level containers for timelines).
"""

from typing import Any

from ..dependencies import get_service
from ..server import mcp
from ._common import DEFAULT_PAGE_SIZE, current_user, paginate, project_to_dict, require_project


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
async def list_projects(limit: int = DEFAULT_PAGE_SIZE, offset: int = 0) -> list[dict[str, Any]]:
    """
    List the authenticated user's projects.

    Args:
        limit: Maximum number of results per page (default 100, at most 500)
        offset: Number of results to skip, to get the next page (default 0)

    Returns:
        List of projects with their details
    """
    service = await get_service()
    projects = await service.list_user_projects(current_user())
    return [project_to_dict(p) for p in paginate(projects, limit, offset)]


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


@mcp.tool
async def update_project(
    project_id: str, name: str | None = None, description: str | None = None
) -> dict[str, Any]:
    """
    Rename a project or change its description. Omitted fields stay as they are.

    Args:
        project_id: UUID of the project
        name: New name
        description: New description

    Returns:
        The updated project
    """
    service = await get_service()
    project = await require_project(service, project_id)
    return project_to_dict(await service.update_project(project.id, name, description))


@mcp.tool
async def delete_project(project_id: str) -> dict[str, Any]:
    """
    Permanently delete a project with all of its timelines, events and entities.

    This cannot be undone.

    Args:
        project_id: UUID of the project
    """
    service = await get_service()
    project = await require_project(service, project_id)
    await service.delete_project(project.id)
    return {"id": str(project.id), "deleted": True}

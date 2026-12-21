"""
Timeline Tools

Create, inspect and fork timelines (sequences of events inside a project).
"""

from datetime import datetime
from typing import Any

from ..dependencies import get_service
from ..domain.models import TimelineStatus
from ..server import mcp
from ._common import (
    DEFAULT_PAGE_SIZE,
    current_user,
    paginate,
    parse_uuid,
    require_project,
    require_timeline,
    timeline_to_dict,
    to_utc,
)


@mcp.tool
async def create_timeline(
    project_id: str,
    name: str,
    description: str | None = None,
    parent_timeline_id: str | None = None,
) -> dict[str, Any]:
    """
    Create a new timeline in a project.

    Use fork_timeline instead to branch an existing timeline and copy its history.

    Args:
        project_id: UUID of the project
        name: Timeline name
        description: Optional description
        parent_timeline_id: Optional UUID of a parent timeline in the same project

    Returns:
        Timeline details
    """
    service = await get_service()
    project = await require_project(service, project_id)

    parent_id = None
    if parent_timeline_id:
        parent = await require_timeline(service, parent_timeline_id)
        if parent.project_id != project.id:
            raise ValueError("Parent timeline must belong to the same project")
        parent_id = parent.id

    timeline = await service.create_timeline(
        project_id=project.id,
        user_id=current_user(),
        name=name,
        description=description,
        parent_timeline_id=parent_id,
    )
    return timeline_to_dict(timeline)


@mcp.tool
async def get_timeline(timeline_id: str) -> dict[str, Any]:
    """
    Get details of a timeline.

    Args:
        timeline_id: UUID of the timeline
    """
    service = await get_service()
    return timeline_to_dict(await require_timeline(service, timeline_id))


@mcp.tool
async def list_timelines(
    project_id: str,
    parent_timeline_id: str | None = None,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """
    List timelines in a project.

    Args:
        project_id: UUID of the project
        parent_timeline_id: If given, only list direct children (forks) of this timeline
        limit: Maximum number of results per page (default 100, at most 500)
        offset: Number of results to skip, to get the next page (default 0)
    """
    service = await get_service()
    project = await require_project(service, project_id)
    parent_id = parse_uuid(parent_timeline_id, "parent_timeline_id") if parent_timeline_id else None
    timelines = await service.list_timelines(project.id, parent_id)
    return [timeline_to_dict(t) for t in paginate(timelines, limit, offset)]


@mcp.tool
async def get_timeline_tree(timeline_id: str, max_depth: int = 10) -> list[dict[str, Any]]:
    """
    Get a timeline and all of its descendant forks.

    Args:
        timeline_id: UUID of the root timeline
        max_depth: Maximum fork depth to traverse (default 10)

    Returns:
        Flat list of timelines; use parent_timeline_id to rebuild the hierarchy
    """
    service = await get_service()
    root = await require_timeline(service, timeline_id)
    timelines = await service.get_timeline_tree(root.id, max_depth)
    return [timeline_to_dict(t) for t in timelines]


@mcp.tool
async def fork_timeline(
    timeline_id: str, branch_name: str, from_timestamp: datetime
) -> dict[str, Any]:
    """
    Fork a timeline at a point in time to explore an alternate branch.

    All events at or before from_timestamp are copied into the new (hypothetical)
    timeline; later events are not. The copies get new ids and keep their entity
    links, the causal links between them, and their place in semantic search.

    Args:
        timeline_id: UUID of the timeline to fork
        branch_name: Name of the new branch
        from_timestamp: ISO 8601 fork point (naive values are treated as UTC)

    Returns:
        The new timeline
    """
    service = await get_service()
    source = await require_timeline(service, timeline_id)
    forked = await service.fork_timeline(source.id, branch_name, to_utc(from_timestamp))
    return timeline_to_dict(forked)


@mcp.tool
async def update_timeline(
    timeline_id: str,
    name: str | None = None,
    description: str | None = None,
    status: TimelineStatus | None = None,
) -> dict[str, Any]:
    """
    Change a timeline's name, description or status. Omitted fields stay as they are.

    Use status to promote a fork to canonical or to archive a timeline.

    Args:
        timeline_id: UUID of the timeline
        name: New name
        description: New description
        status: New status

    Returns:
        The updated timeline
    """
    service = await get_service()
    timeline = await require_timeline(service, timeline_id)
    updated = await service.update_timeline(timeline.id, name, description, status)
    return timeline_to_dict(updated)


@mcp.tool
async def delete_timeline(timeline_id: str) -> dict[str, Any]:
    """
    Permanently delete a timeline, all of its forks, and their events.

    Entities are kept, since they belong to the project. This cannot be undone.

    Args:
        timeline_id: UUID of the timeline
    """
    service = await get_service()
    timeline = await require_timeline(service, timeline_id)
    await service.delete_timeline(timeline.id)
    return {"id": str(timeline.id), "deleted": True}

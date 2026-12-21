"""
Semantic Search Tools

Search events and entities by meaning with a plain-text query. The server is
the only source of embeddings: events and entities are embedded and indexed
when they are created, and the query text is embedded the same way.
"""

from typing import Any
from uuid import UUID

from ..dependencies import get_service
from ..server import mcp
from ._common import current_user, entity_to_dict, event_to_dict, require_project, require_timeline


@mcp.tool
async def search_similar_events(
    query: str,
    timeline_ids: list[str] | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """
    Find events whose description is semantically similar to a text query.

    Args:
        query: What to look for, in natural language (e.g. "a dragon attacks the town")
        timeline_ids: Optional UUIDs of timelines to restrict results to
        limit: Maximum number of results (default 10)

    Returns:
        Events with a "score" field (higher is more similar)
    """
    if not query.strip():
        raise ValueError("Search query must not be empty")
    service = await get_service()
    allowed = None
    if timeline_ids:
        allowed = [(await require_timeline(service, tid)).id for tid in timeline_ids]

    # Over-fetch, since results are filtered by ownership afterwards
    results = await service.search_similar_events(query, allowed, limit * 2)

    user_id = current_user()
    owners: dict[UUID, bool] = {}
    out: list[dict[str, Any]] = []
    for event, score in results:
        if event.timeline_id not in owners:
            timeline = await service.get_timeline(event.timeline_id)
            project = await service.get_project(timeline.project_id) if timeline else None
            owners[event.timeline_id] = project is not None and project.user_id == user_id
        if not owners[event.timeline_id]:
            continue
        out.append({**event_to_dict(event), "score": score})
        if len(out) >= limit:
            break
    return out


@mcp.tool
async def search_similar_entities(
    query: str,
    project_id: str | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """
    Find entities whose name and description are semantically similar to a text query.

    Args:
        query: What to look for, in natural language (e.g. "a wise old wizard")
        project_id: Optional UUID of a project to restrict results to
        limit: Maximum number of results (default 10)

    Returns:
        Entities with a "score" field (higher is more similar)
    """
    if not query.strip():
        raise ValueError("Search query must not be empty")
    service = await get_service()
    scope = (await require_project(service, project_id)).id if project_id else None

    results = await service.search_similar_entities(query, scope, limit * 2)

    user_id = current_user()
    owners: dict[UUID, bool] = {}
    out: list[dict[str, Any]] = []
    for entity, score in results:
        if entity.project_id not in owners:
            project = await service.get_project(entity.project_id)
            owners[entity.project_id] = project is not None and project.user_id == user_id
        if not owners[entity.project_id]:
            continue
        out.append({**entity_to_dict(entity), "score": score})
        if len(out) >= limit:
            break
    return out

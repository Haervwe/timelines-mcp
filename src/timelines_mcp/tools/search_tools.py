"""
Semantic Search Tools

Search events and entities by meaning with a plain-text query. The server is
the only source of embeddings: events and entities are embedded and indexed
when they are created, and the query text is embedded the same way.
"""

from typing import Any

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

    # The index stores each vector's owner, so only the caller's events match
    results = await service.search_similar_events(query, current_user(), allowed, limit)
    return [{**event_to_dict(event), "score": score} for event, score in results]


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

    results = await service.search_similar_entities(query, current_user(), scope, limit)
    return [{**entity_to_dict(entity), "score": score} for entity, score in results]

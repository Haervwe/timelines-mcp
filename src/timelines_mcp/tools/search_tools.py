"""
Semantic Search Tools

Search events by embedding similarity. Embeddings are computed by the caller;
events are indexed when add_event is called with an embedding.
"""

from typing import Any

from ..dependencies import get_service
from ..server import mcp
from ._common import current_user, event_to_dict, require_timeline


@mcp.tool
async def search_similar_events(
    query_embedding: list[float],
    timeline_ids: list[str] | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """
    Find events semantically similar to a query embedding.

    Only events that were added with an embedding (same model/dimension) are searchable.

    Args:
        query_embedding: Query vector from the same embedding model used in add_event
        timeline_ids: Optional UUIDs of timelines to restrict results to
        limit: Maximum number of results (default 10)

    Returns:
        Events with a "score" field (higher is more similar)
    """
    if not query_embedding:
        raise ValueError("query_embedding must not be empty")
    service = await get_service()
    allowed = None
    if timeline_ids:
        allowed = {(await require_timeline(service, tid)).id for tid in timeline_ids}

    # Over-fetch, since results are filtered by timeline and ownership afterwards
    fetch = limit * 5 if allowed else limit * 2
    results = await service.search_similar_events(query_embedding, None, fetch)

    user_id = current_user()
    owners: dict[Any, bool] = {}
    out: list[dict[str, Any]] = []
    for event, score in results:
        if allowed is not None and event.timeline_id not in allowed:
            continue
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

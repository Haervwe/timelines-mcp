"""
Event Tools

Add and query events, and model causality between them.
"""

from datetime import datetime
from typing import Any, Literal

from ..dependencies import get_service
from ..domain.models import EventType
from ..server import mcp
from ._common import (
    Scalar,
    build_state_delta,
    event_to_dict,
    link_to_dict,
    relationship_to_dict,
    require_event,
    require_same_project,
    require_timeline,
    to_decimal,
    to_utc,
)


@mcp.tool
async def add_event(
    timeline_id: str,
    timestamp: datetime,
    event_type: EventType,
    description: str,
    importance_score: float = 0.5,
    end_timestamp: datetime | None = None,
    global_changes: dict[str, Scalar] | None = None,
    entity_changes: dict[str, dict[str, Scalar]] | None = None,
    embedding: list[float] | None = None,
) -> dict[str, Any]:
    """
    Add an event to a timeline.

    State changes are replayed by reconstruct_state to answer "what was true at time T".

    Args:
        timeline_id: UUID of the timeline
        timestamp: ISO 8601 time the event happens (naive values are treated as UTC)
        event_type: Semantic type of the event
        description: What happened
        importance_score: 0.0 to 1.0 (default 0.5)
        end_timestamp: Optional end time for events with duration
        global_changes: World properties this event sets, e.g. {"season": "winter"}
        entity_changes: Per-entity properties this event sets, keyed by entity UUID,
            e.g. {"<entity-id>": {"location": "Rivendell", "alive": true}}
        embedding: Optional vector for semantic search (computed by the caller)

    Returns:
        The created event
    """
    service = await get_service()
    timeline = await require_timeline(service, timeline_id)
    event = await service.add_event(
        timeline_id=timeline.id,
        timestamp=to_utc(timestamp),
        event_type=event_type,
        description=description,
        importance_score=to_decimal(importance_score, "importance_score"),
        embedding=embedding,
        state_delta=build_state_delta(global_changes, entity_changes),
        end_timestamp=to_utc(end_timestamp),
    )
    return event_to_dict(event)


@mcp.tool
async def get_event(event_id: str) -> dict[str, Any]:
    """
    Get an event, including the entities linked to it.

    Args:
        event_id: UUID of the event
    """
    service = await get_service()
    event, _ = await require_event(service, event_id)
    links = await service.get_event_entities(event.id)
    return {**event_to_dict(event), "entities": [link_to_dict(link) for link in links]}


@mcp.tool
async def query_events(
    timeline_id: str,
    start: datetime | None = None,
    end: datetime | None = None,
    event_types: list[EventType] | None = None,
    min_importance: float = 0.0,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """
    Query events in a timeline, ordered by timestamp.

    Args:
        timeline_id: UUID of the timeline
        start: Optional inclusive lower bound (ISO 8601)
        end: Optional inclusive upper bound (ISO 8601)
        event_types: Optional list of event types to include
        min_importance: Only events with importance_score >= this value
        limit: Optional maximum number of events
    """
    service = await get_service()
    timeline = await require_timeline(service, timeline_id)
    events = await service.query_events(
        timeline.id,
        start=to_utc(start),
        end=to_utc(end),
        event_types=event_types,
        min_importance=to_decimal(min_importance, "min_importance"),
        limit=limit,
    )
    return [event_to_dict(e) for e in events]


@mcp.tool
async def get_recent_events(
    timeline_id: str, before: datetime, limit: int = 50
) -> list[dict[str, Any]]:
    """
    Get the most recent events before a point in time (useful as writing context).

    Args:
        timeline_id: UUID of the timeline
        before: ISO 8601 cutoff time
        limit: Maximum number of events (default 50)
    """
    service = await get_service()
    timeline = await require_timeline(service, timeline_id)
    events = await service.get_recent_events(timeline.id, to_utc(before), limit)
    return [event_to_dict(e) for e in events]


@mcp.tool
async def establish_causality(
    cause_event_id: str, effect_event_id: str, strength: float = 1.0
) -> dict[str, Any]:
    """
    Record that one event caused another.

    Args:
        cause_event_id: UUID of the cause
        effect_event_id: UUID of the effect
        strength: 0.0 to 1.0 confidence/strength of the link (default 1.0)

    Returns:
        The created relationship
    """
    service = await get_service()
    cause, cause_tl = await require_event(service, cause_event_id)
    effect, effect_tl = await require_event(service, effect_event_id)
    if cause.id == effect.id:
        raise ValueError("An event cannot cause itself")
    require_same_project(cause_tl.project_id, effect_tl.project_id, "Cause and effect events")
    rel = await service.establish_causality(cause.id, effect.id, to_decimal(strength, "strength"))
    return relationship_to_dict(rel)


@mcp.tool
async def trace_causal_chain(
    event_id: str,
    direction: Literal["forward", "backward"] = "forward",
    max_depth: int = 5,
) -> list[list[dict[str, Any]]]:
    """
    Follow causal links from an event.

    Args:
        event_id: UUID of the starting event
        direction: "forward" for consequences, "backward" for causes
        max_depth: Maximum number of hops (default 5)

    Returns:
        List of paths; each path is a list of events starting at event_id
    """
    service = await get_service()
    event, _ = await require_event(service, event_id)
    paths = await service.trace_causal_chain(event.id, direction, max_depth)
    return [[event_to_dict(e) for e in path.events] for path in paths]

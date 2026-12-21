"""
State Tools

Reconstruct world state at a point in time, cache it as checkpoints, and
summarize a timeline.
"""

from datetime import datetime
from typing import Any

from ..dependencies import get_service
from ..server import mcp
from ._common import (
    event_to_dict,
    iso,
    parse_uuid,
    require_timeline,
    to_decimal,
    to_utc,
    world_state_to_dict,
)


@mcp.tool
async def reconstruct_state(
    timeline_id: str, timestamp: datetime, entity_ids: list[str] | None = None
) -> dict[str, Any]:
    """
    Reconstruct what was true at a point in time by replaying event state changes.

    Args:
        timeline_id: UUID of the timeline
        timestamp: ISO 8601 point in time (inclusive)
        entity_ids: Optional list of entity UUIDs to restrict entity_states to

    Returns:
        {"timeline_id", "timestamp", "global_properties", "entity_states"}
    """
    service = await get_service()
    timeline = await require_timeline(service, timeline_id)
    ids = [parse_uuid(e, "entity id") for e in entity_ids] if entity_ids else None
    ts = to_utc(timestamp)
    state = await service.reconstruct_state(timeline.id, ts, ids)
    return {
        "timeline_id": str(timeline.id),
        "timestamp": ts.isoformat(),
        **world_state_to_dict(state),
    }


@mcp.tool
async def save_checkpoint(timeline_id: str, timestamp: datetime) -> dict[str, Any]:
    """
    Save a state checkpoint so later reconstructions start from it instead of replaying
    the whole history. Useful on long timelines.

    Args:
        timeline_id: UUID of the timeline
        timestamp: ISO 8601 point in time to snapshot
    """
    service = await get_service()
    timeline = await require_timeline(service, timeline_id)
    ts = to_utc(timestamp)
    await service.save_checkpoint(timeline.id, ts)
    return {"timeline_id": str(timeline.id), "timestamp": ts.isoformat(), "saved": True}


@mcp.tool
async def get_timeline_summary(
    timeline_id: str,
    at_time: datetime | None = None,
    recent_limit: int = 10,
    min_importance: float = 0.7,
) -> dict[str, Any]:
    """
    Get a timeline at a glance: a compact context to load before writing.

    Returns how many events there are and the span they cover, plus the latest
    events and the important ones (both in chronological order).

    Args:
        timeline_id: UUID of the timeline
        at_time: Only consider events at or before this ISO 8601 time (default: all)
        recent_limit: How many of the latest events to return (default 10)
        min_importance: importance_score an event needs to count as important (default 0.7)

    Returns:
        {"timeline_id", "event_count", "first_event", "last_event",
         "recent_events", "important_events"}
    """
    service = await get_service()
    timeline = await require_timeline(service, timeline_id)
    summary = await service.get_timeline_summary(
        timeline.id,
        to_utc(at_time),
        recent_limit,
        to_decimal(min_importance, "min_importance"),
    )
    return {
        "timeline_id": str(timeline.id),
        "event_count": summary.event_count,
        "first_event": iso(summary.first_event),
        "last_event": iso(summary.last_event),
        "recent_events": [event_to_dict(e) for e in summary.recent_events],
        "important_events": [event_to_dict(e) for e in summary.important_events],
    }

"""
State Tools

Reconstruct world state at a point in time and cache it as checkpoints.
"""

from datetime import datetime
from typing import Any

from ..dependencies import get_service
from ..server import mcp
from ._common import parse_uuid, require_timeline, to_utc, world_state_to_dict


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

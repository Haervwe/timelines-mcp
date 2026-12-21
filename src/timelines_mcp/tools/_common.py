"""
Shared helpers for MCP tools.

- Access control: resolve a resource by id and verify it belongs to the caller.
- Input conversion: ISO timestamps, plain JSON values -> typed domain values.
- Output serialization: domain models -> JSON-friendly dicts.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, overload
from uuid import UUID

from ..auth import get_user_id
from ..domain.models import (
    Entity,
    EntityEventLink,
    EntityProperty,
    Event,
    Project,
    PropertyValue,
    Relationship,
    StateDelta,
    Timeline,
    WorldState,
)
from ..services.timeline_service import TimelineService

# JSON scalar accepted as a state property value
Scalar = str | int | float | bool


def current_user() -> UUID:
    """Return the authenticated user id (wrapper so tests can patch one place)."""
    return get_user_id()


# ==========================================
# Parsing
# ==========================================


def parse_uuid(value: str, label: str = "id") -> UUID:
    """Parse a UUID string with a readable error."""
    try:
        return UUID(str(value))
    except (ValueError, TypeError) as e:
        raise ValueError(f"Invalid {label}: {value!r} is not a valid UUID") from e


@overload
def to_utc(value: datetime) -> datetime: ...
@overload
def to_utc(value: None) -> None: ...
def to_utc(value: datetime | None) -> datetime | None:
    """Normalize datetimes to timezone-aware UTC (naive values are assumed UTC)."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


DEFAULT_PAGE_SIZE = 100
MAX_PAGE_SIZE = 500


def paginate[T](items: list[T], limit: int, offset: int) -> list[T]:
    """Return one page of a list. Ask for the next page with offset + limit;
    a page shorter than limit is the last one."""
    if limit < 1 or limit > MAX_PAGE_SIZE:
        raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE}, got {limit}")
    if offset < 0:
        raise ValueError(f"offset must be 0 or more, got {offset}")
    return items[offset : offset + limit]


def to_decimal(value: float, label: str) -> Decimal:
    """Convert a 0..1 float score to Decimal, validating the range."""
    dec = Decimal(str(value))
    if dec < 0 or dec > 1:
        raise ValueError(f"{label} must be between 0.0 and 1.0, got {value}")
    return dec


def to_property_value(value: Scalar) -> PropertyValue:
    """Convert a plain JSON scalar into a typed PropertyValue."""
    if isinstance(value, bool):
        return PropertyValue(boolean_val=value)
    if isinstance(value, int | float):
        return PropertyValue(number_val=Decimal(str(value)))
    return PropertyValue(string_val=str(value))


def to_properties(values: dict[str, Scalar]) -> dict[str, EntityProperty]:
    """Convert {key: scalar} into {key: EntityProperty}."""
    return {k: EntityProperty(key=k, value=to_property_value(v)) for k, v in values.items()}


def build_state_delta(
    global_changes: dict[str, Scalar] | None,
    entity_changes: dict[str, dict[str, Scalar]] | None,
) -> StateDelta | None:
    """Build a StateDelta from plain JSON inputs, or None if nothing changes."""
    if not global_changes and not entity_changes:
        return None
    return StateDelta(
        global_changes=to_properties(global_changes or {}),
        entity_changes={
            parse_uuid(eid, "entity id"): to_properties(props)
            for eid, props in (entity_changes or {}).items()
        },
    )


# ==========================================
# Access control
# ==========================================


async def require_project(service: TimelineService, project_id: str) -> Project:
    """Get a project owned by the caller or raise."""
    project = await service.get_project(parse_uuid(project_id, "project_id"))
    if project is None:
        raise ValueError(f"Project {project_id} not found")
    if project.user_id != current_user():
        raise ValueError(f"Access denied: project {project_id} belongs to another user")
    return project


async def require_timeline(service: TimelineService, timeline_id: str) -> Timeline:
    """Get a timeline whose project is owned by the caller or raise."""
    timeline = await service.get_timeline(parse_uuid(timeline_id, "timeline_id"))
    if timeline is None:
        raise ValueError(f"Timeline {timeline_id} not found")
    await require_project(service, str(timeline.project_id))
    return timeline


async def require_event(service: TimelineService, event_id: str) -> tuple[Event, Timeline]:
    """Get an event (and its timeline) owned by the caller or raise."""
    event = await service.get_event(parse_uuid(event_id, "event_id"))
    if event is None:
        raise ValueError(f"Event {event_id} not found")
    timeline = await require_timeline(service, str(event.timeline_id))
    return event, timeline


async def require_entity(service: TimelineService, entity_id: str) -> Entity:
    """Get an entity whose project is owned by the caller or raise."""
    entity = await service.get_entity(parse_uuid(entity_id, "entity_id"))
    if entity is None:
        raise ValueError(f"Entity {entity_id} not found")
    await require_project(service, str(entity.project_id))
    return entity


def require_same_project(a: UUID, b: UUID, what: str) -> None:
    """Ensure two resources live in the same project."""
    if a != b:
        raise ValueError(f"{what} must belong to the same project")


# ==========================================
# Serialization
# ==========================================


def property_to_json(prop: EntityProperty) -> Any:
    """Convert an EntityProperty value to a JSON-friendly value."""
    value = prop.value.get_value()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def props_to_json(props: dict[str, EntityProperty]) -> dict[str, Any]:
    """Convert a property mapping to plain JSON."""
    return {k: property_to_json(p) for k, p in props.items()}


def iso(value: datetime | None) -> str | None:
    """ISO format or None."""
    return value.isoformat() if value else None


def project_to_dict(project: Project) -> dict[str, Any]:
    return {
        "id": str(project.id),
        "user_id": str(project.user_id),
        "name": project.name,
        "description": project.description,
        "created_at": project.created_at.isoformat(),
    }


def timeline_to_dict(timeline: Timeline) -> dict[str, Any]:
    return {
        "id": str(timeline.id),
        "project_id": str(timeline.project_id),
        "name": timeline.name,
        "description": timeline.description,
        "parent_timeline_id": (
            str(timeline.parent_timeline_id) if timeline.parent_timeline_id else None
        ),
        "status": timeline.status.value,
        "created_at": timeline.created_at.isoformat(),
    }


def event_to_dict(event: Event) -> dict[str, Any]:
    delta = event.state_delta
    return {
        "id": str(event.id),
        "timeline_id": str(event.timeline_id),
        "timestamp": event.timestamp.isoformat(),
        "end_timestamp": iso(event.end_timestamp),
        "event_type": event.event_type.value,
        "description": event.description,
        "importance_score": float(event.importance_score),
        "state_changes": {
            "global_changes": props_to_json(delta.global_changes),
            "entity_changes": {
                str(eid): props_to_json(changes) for eid, changes in delta.entity_changes.items()
            },
        },
    }


def entity_to_dict(entity: Entity) -> dict[str, Any]:
    return {
        "id": str(entity.id),
        "project_id": str(entity.project_id),
        "entity_type": entity.entity_type.value,
        "name": entity.name,
        "description": entity.description,
        "properties": {k: property_to_json(p) for k, p in entity.properties.properties.items()},
        "created_at": entity.created_at.isoformat(),
    }


def link_to_dict(link: EntityEventLink) -> dict[str, Any]:
    return {"role": link.role, "entity": entity_to_dict(link.entity)}


def relationship_to_dict(rel: Relationship) -> dict[str, Any]:
    return {
        "id": str(rel.id),
        "source_id": str(rel.source_id),
        "source_type": rel.source_type.value,
        "target_id": str(rel.target_id),
        "target_type": rel.target_type.value,
        "relation_type": rel.relation_type.value,
        "strength": float(rel.strength),
    }


def world_state_to_dict(state: WorldState) -> dict[str, Any]:
    return {
        "global_properties": props_to_json(state.global_properties),
        "entity_states": {
            str(eid): props_to_json(props) for eid, props in state.entity_states.items()
        },
    }

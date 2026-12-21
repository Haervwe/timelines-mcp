"""
Entity Tools

Manage persistent entities (characters, places, objects...) and their links to events.
"""

from datetime import datetime
from typing import Any

from ..dependencies import get_service
from ..domain.models import EntityType
from ..server import mcp
from ._common import (
    DEFAULT_PAGE_SIZE,
    entity_to_dict,
    event_to_dict,
    link_to_dict,
    paginate,
    require_entity,
    require_event,
    require_project,
    require_same_project,
    require_timeline,
    to_utc,
)


@mcp.tool
async def create_entity(
    project_id: str, entity_type: EntityType, name: str, description: str
) -> dict[str, Any]:
    """
    Create a persistent entity (character, place, object, concept, organization, theme).

    Args:
        project_id: UUID of the project
        entity_type: Kind of entity
        name: Entity name
        description: Short description
    """
    service = await get_service()
    project = await require_project(service, project_id)
    entity = await service.create_entity(project.id, entity_type, name, description)
    return entity_to_dict(entity)


@mcp.tool
async def get_entity(entity_id: str) -> dict[str, Any]:
    """
    Get an entity.

    Args:
        entity_id: UUID of the entity
    """
    service = await get_service()
    return entity_to_dict(await require_entity(service, entity_id))


@mcp.tool
async def list_entities(
    project_id: str,
    entity_type: EntityType | None = None,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """
    List entities in a project.

    Args:
        project_id: UUID of the project
        entity_type: Optional filter by kind
        limit: Maximum number of results per page (default 100, at most 500)
        offset: Number of results to skip, to get the next page (default 0)
    """
    service = await get_service()
    project = await require_project(service, project_id)
    entities = await service.list_entities(project.id, entity_type)
    return [entity_to_dict(e) for e in paginate(entities, limit, offset)]


@mcp.tool
async def link_entity_to_event(event_id: str, entity_id: str, role: str) -> dict[str, Any]:
    """
    Link an entity to an event with a role.

    Common roles: actor, subject, location, observer, tool, target, possession,
    cause, beneficiary, context. Use "location" for places so get_events_at_location works.

    Args:
        event_id: UUID of the event
        entity_id: UUID of the entity
        role: Role the entity plays in the event
    """
    service = await get_service()
    event, timeline = await require_event(service, event_id)
    entity = await require_entity(service, entity_id)
    require_same_project(timeline.project_id, entity.project_id, "Event and entity")
    role = role.strip().lower()
    if not role:
        raise ValueError("role must not be empty")
    await service.link_event_entity(event.id, entity.id, role)
    return {"event_id": str(event.id), "entity_id": str(entity.id), "role": role}


@mcp.tool
async def get_event_entities(event_id: str) -> list[dict[str, Any]]:
    """
    List the entities involved in an event, with their roles.

    Args:
        event_id: UUID of the event
    """
    service = await get_service()
    event, _ = await require_event(service, event_id)
    return [link_to_dict(link) for link in await service.get_event_entities(event.id)]


@mcp.tool
async def get_entity_events(
    entity_id: str,
    timeline_id: str,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """
    List events in a timeline that involve an entity.

    Args:
        entity_id: UUID of the entity
        timeline_id: UUID of the timeline
        start: Optional ISO 8601 lower bound
        end: Optional ISO 8601 upper bound
        limit: Maximum number of results per page (default 100, at most 500)
        offset: Number of results to skip, to get the next page (default 0)
    """
    service = await get_service()
    entity = await require_entity(service, entity_id)
    timeline = await require_timeline(service, timeline_id)
    events = await service.get_entity_events(entity.id, timeline.id, to_utc(start), to_utc(end))
    return [event_to_dict(e) for e in paginate(events, limit, offset)]


@mcp.tool
async def get_events_at_location(
    location_id: str,
    timeline_id: str,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """
    List events in a timeline that happened at a place (entities linked with role "location").

    Args:
        location_id: UUID of the place entity
        timeline_id: UUID of the timeline
        start: Optional ISO 8601 lower bound
        end: Optional ISO 8601 upper bound
        limit: Maximum number of results per page (default 100, at most 500)
        offset: Number of results to skip, to get the next page (default 0)
    """
    service = await get_service()
    location = await require_entity(service, location_id)
    timeline = await require_timeline(service, timeline_id)
    events = await service.get_events_at_location(
        location.id, timeline.id, to_utc(start), to_utc(end)
    )
    return [event_to_dict(e) for e in paginate(events, limit, offset)]


@mcp.tool
async def get_character_interactions(
    character_ids: list[str],
    timeline_id: str,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """
    List events in a timeline where all the given entities were involved together.

    Args:
        character_ids: UUIDs of two or more entities
        timeline_id: UUID of the timeline
        start: Optional ISO 8601 lower bound
        end: Optional ISO 8601 upper bound
        limit: Maximum number of results per page (default 100, at most 500)
        offset: Number of results to skip, to get the next page (default 0)
    """
    if len(character_ids) < 2:
        raise ValueError("Provide at least two character_ids")
    service = await get_service()
    entities = [await require_entity(service, cid) for cid in character_ids]
    timeline = await require_timeline(service, timeline_id)
    events = await service.get_character_interactions(
        [e.id for e in entities], timeline.id, to_utc(start), to_utc(end)
    )
    return [event_to_dict(e) for e in paginate(events, limit, offset)]


@mcp.tool
async def update_entity(
    entity_id: str,
    name: str | None = None,
    description: str | None = None,
    entity_type: EntityType | None = None,
) -> dict[str, Any]:
    """
    Change an entity's name, description or kind. Omitted fields stay as they are.

    A new name or description is embedded again, so search stays in step.

    Args:
        entity_id: UUID of the entity
        name: New name
        description: New description
        entity_type: New kind of entity

    Returns:
        The updated entity
    """
    service = await get_service()
    entity = await require_entity(service, entity_id)
    updated = await service.update_entity(entity.id, name, description, entity_type)
    return entity_to_dict(updated)


@mcp.tool
async def delete_entity(entity_id: str) -> dict[str, Any]:
    """
    Permanently delete an entity and unlink it from every event.

    The events are kept. This cannot be undone.

    Args:
        entity_id: UUID of the entity
    """
    service = await get_service()
    entity = await require_entity(service, entity_id)
    await service.delete_entity(entity.id)
    return {"id": str(entity.id), "deleted": True}


@mcp.tool
async def unlink_entity_from_event(
    event_id: str, entity_id: str, role: str | None = None
) -> dict[str, Any]:
    """
    Remove an entity from an event. Both are kept.

    Args:
        event_id: UUID of the event
        entity_id: UUID of the entity
        role: Only remove this role; by default every role the entity has in the event
    """
    service = await get_service()
    event, _ = await require_event(service, event_id)
    entity = await require_entity(service, entity_id)
    role = role.strip().lower() if role else None
    await service.unlink_event_entity(event.id, entity.id, role or None)
    return {"event_id": str(event.id), "entity_id": str(entity.id), "role": role or None}

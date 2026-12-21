"""
Service Layer - High-level business operations

This layer orchestrates operations and can add:
- Validation
- Caching
- Transaction management
- Event publishing
- Complex business workflows

For now, it mostly delegates to TimelineRepository.
"""

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from ..domain.models import (
    CausalPath,
    Entity,
    EntityEventLink,
    EntityType,
    Event,
    EventType,
    Project,
    Relationship,
    RelationType,
    SourceType,
    StateDelta,
    Timeline,
    TimelineStatus,
    TimelineSummary,
    WorldState,
)
from ..domain.protocols import EmbeddingProvider
from ..domain.repository import TimelineRepository


def _changed[M: BaseModel](model: M, **changes: Any) -> M:
    """Copy a model with the given fields replaced, skipping None (meaning "keep")
    and validating the result like a newly built model."""
    updates = {k: v for k, v in changes.items() if v is not None}
    return type(model).model_validate({**model.model_dump(), **updates})


class TimelineService:
    """
    High-level business operations.
    Delegates to TimelineRepository for data access.
    """

    def __init__(self, repository: TimelineRepository, embedder: EmbeddingProvider | None = None):
        """Inject repository and, optionally, an embedding provider.

        The server is the only source of embeddings: callers never pass vectors.
        With an embedder and a vector store, events and entities are embedded and
        indexed on creation and can be found by text. Without an embedder
        (EMBEDDING_PROVIDER=none), semantic search is disabled.
        """
        self._repo = repository
        self._embedder = embedder

    async def _embed_for_index(self, text: str) -> list[float] | None:
        """Embed text for indexing, or None when semantic search is off"""
        if self._embedder is None or not self._repo.has_vector:
            return None
        vectors = await self._embedder.embed([text])
        return vectors[0]

    @staticmethod
    def entity_text(name: str, description: str) -> str:
        """Text that represents an entity in the vector index"""
        return f"{name}: {description}"

    async def initialize(self) -> None:
        """Initialize storage"""
        await self._repo.initialize()

    async def close(self) -> None:
        """Cleanup"""
        await self._repo.close()

    # === Project Operations ===

    async def create_project(
        self, user_id: UUID, name: str, description: str | None = None
    ) -> Project:
        """Create project"""
        return await self._repo.create_project(user_id, name, description)

    async def get_project(self, project_id: UUID) -> Project | None:
        """Get project"""
        return await self._repo.get_project(project_id)

    async def list_user_projects(self, user_id: UUID) -> list[Project]:
        """List user's projects"""
        return await self._repo.list_user_projects(user_id)

    # === Timeline Operations ===

    async def create_timeline(
        self,
        project_id: UUID,
        user_id: UUID,
        name: str,
        description: str | None = None,
        parent_timeline_id: UUID | None = None,
    ) -> Timeline:
        """Create timeline"""
        return await self._repo.create_timeline(
            project_id, user_id, name, description, parent_timeline_id
        )

    async def get_timeline(self, timeline_id: UUID) -> Timeline | None:
        """Get timeline"""
        return await self._repo.get_timeline(timeline_id)

    async def list_timelines(
        self, project_id: UUID, parent_timeline_id: UUID | None = None
    ) -> list[Timeline]:
        """List timelines in project"""
        return await self._repo.list_timelines_in_project(project_id, parent_timeline_id)

    async def get_timeline_tree(self, root_id: UUID, max_depth: int = 10) -> list[Timeline]:
        """Get timeline hierarchy"""
        return await self._repo.get_timeline_tree(root_id, max_depth)

    async def fork_timeline(
        self, source_id: UUID, branch_name: str, from_timestamp: datetime
    ) -> Timeline:
        """Fork timeline at specific point"""
        return await self._repo.fork_timeline(source_id, branch_name, from_timestamp)

    # === Event Operations ===

    async def add_event(
        self,
        timeline_id: UUID,
        timestamp: datetime,
        event_type: EventType,
        description: str,
        importance_score: Decimal = Decimal("0.5"),
        state_delta: StateDelta | None = None,
        end_timestamp: datetime | None = None,
    ) -> Event:
        """Add event to timeline, optionally with state changes, and index it for search"""
        event = await self._repo.add_event(
            timeline_id,
            timestamp,
            event_type,
            description,
            state_delta=state_delta,
            importance_score=importance_score,
            end_timestamp=end_timestamp,
        )

        vector = await self._embed_for_index(description)
        if vector:
            await self._repo.index_event(event.id, timeline_id, vector)

        return event

    async def get_event(self, event_id: UUID) -> Event | None:
        """Get event"""
        return await self._repo.get_event(event_id)

    async def query_events(
        self,
        timeline_id: UUID,
        start: datetime | None = None,
        end: datetime | None = None,
        event_types: list[EventType] | None = None,
        min_importance: Decimal = Decimal("0.0"),
        limit: int | None = None,
    ) -> list[Event]:
        """Query events with filters"""
        return await self._repo.query_events(
            timeline_id, start, end, event_types, min_importance, limit=limit
        )

    async def get_recent_events(
        self, timeline_id: UUID, before: datetime, limit: int = 50
    ) -> list[Event]:
        """Get recent events before timestamp"""
        return await self._repo.get_events_before(timeline_id, before, limit)

    # === State Reconstruction ===

    async def reconstruct_state(
        self, timeline_id: UUID, timestamp: datetime, entity_ids: list[UUID] | None = None
    ) -> WorldState:
        """Reconstruct world state at specific time"""
        return await self._repo.reconstruct_state_at(timeline_id, timestamp, entity_ids)

    async def save_checkpoint(self, timeline_id: UUID, timestamp: datetime) -> None:
        """Create state checkpoint for faster queries"""
        state = await self._repo.reconstruct_state_at(timeline_id, timestamp)
        await self._repo.save_state_snapshot(timeline_id, timestamp, state)

    async def get_timeline_summary(
        self,
        timeline_id: UUID,
        at_time: datetime | None = None,
        recent_limit: int = 10,
        min_importance: Decimal = Decimal("0.7"),
    ) -> TimelineSummary:
        """Summarize a timeline up to a point in time"""
        return await self._repo.get_timeline_summary(
            timeline_id, at_time, recent_limit, min_importance
        )

    # === Entity Operations ===

    async def create_entity(
        self,
        project_id: UUID,
        entity_type: EntityType,
        name: str,
        description: str,
    ) -> Entity:
        """Create entity and index it for semantic search"""
        entity = await self._repo.create_entity(project_id, entity_type, name, description)

        vector = await self._embed_for_index(self.entity_text(name, description))
        if vector:
            await self._repo.index_entity(entity.id, project_id, vector)

        return entity

    async def get_entity(self, entity_id: UUID) -> Entity | None:
        """Get entity"""
        return await self._repo.get_entity(entity_id)

    async def list_entities(
        self, project_id: UUID, entity_type: EntityType | None = None
    ) -> list[Entity]:
        """List entities in project"""
        return await self._repo.list_entities(project_id, entity_type)

    # === Event-Entity Relationships ===

    async def link_event_entity(self, event_id: UUID, entity_id: UUID, role: str) -> None:
        """Link entity to event with role"""
        await self._repo.link_event_entity(event_id, entity_id, role)

    async def get_event_entities(self, event_id: UUID) -> list[EntityEventLink]:
        """Get entities involved in event"""
        return await self._repo.get_event_entities(event_id)

    async def get_entity_events(
        self,
        entity_id: UUID,
        timeline_id: UUID,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Event]:
        """Get events involving entity"""
        return await self._repo.get_entity_events(entity_id, timeline_id, start, end)

    async def get_events_at_location(
        self,
        location_id: UUID,
        timeline_id: UUID,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Event]:
        """Get events at location"""
        return await self._repo.get_events_at_location(location_id, timeline_id, start, end)

    async def get_character_interactions(
        self,
        character_ids: list[UUID],
        timeline_id: UUID,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Event]:
        """Find events where characters interacted"""
        return await self._repo.get_events_with_entities(
            character_ids, timeline_id, match_all=True, start=start, end=end
        )

    # === Causality ===

    async def establish_causality(
        self, cause_event_id: UUID, effect_event_id: UUID, strength: Decimal = Decimal("1.0")
    ) -> Relationship:
        """Create causal relationship"""
        return await self._repo.create_relationship(
            cause_event_id,
            SourceType.EVENT,
            effect_event_id,
            SourceType.EVENT,
            RelationType.CAUSAL,
            strength,
        )

    async def trace_causal_chain(
        self, event_id: UUID, direction: str = "forward", max_depth: int = 5
    ) -> list[CausalPath]:
        """Trace causal chains"""
        forward = direction.lower() in ("forward", "effects", "consequences")
        return await self._repo.trace_causality(event_id, max_depth, forward)

    # === Editing ===
    #
    # In the update methods, None means "leave this field as it is".

    async def update_project(
        self, project_id: UUID, name: str | None = None, description: str | None = None
    ) -> Project:
        """Rename a project or change its description"""
        project = await self._repo.get_project(project_id)
        if project is None:
            raise ValueError(f"Project {project_id} not found")
        project = _changed(project, name=name, description=description)
        await self._repo.update_project(project)
        return project

    async def update_timeline(
        self,
        timeline_id: UUID,
        name: str | None = None,
        description: str | None = None,
        status: TimelineStatus | None = None,
    ) -> Timeline:
        """Change a timeline's name, description or status"""
        timeline = await self._repo.get_timeline(timeline_id)
        if timeline is None:
            raise ValueError(f"Timeline {timeline_id} not found")
        timeline = _changed(timeline, name=name, description=description, status=status)
        await self._repo.update_timeline(timeline)
        return timeline

    async def update_event(
        self,
        event_id: UUID,
        timestamp: datetime | None = None,
        end_timestamp: datetime | None = None,
        event_type: EventType | None = None,
        description: str | None = None,
        importance_score: Decimal | None = None,
        state_delta: StateDelta | None = None,
    ) -> Event:
        """Change an event. A new description is embedded again for search."""
        event = await self._repo.get_event(event_id)
        if event is None:
            raise ValueError(f"Event {event_id} not found")
        updated = _changed(
            event,
            timestamp=timestamp,
            end_timestamp=end_timestamp,
            event_type=event_type,
            description=description,
            importance_score=importance_score,
            state_delta=state_delta,
        )
        await self._repo.update_event(updated)

        if updated.description != event.description:
            vector = await self._embed_for_index(updated.description)
            if vector:
                await self._repo.index_event(updated.id, updated.timeline_id, vector)

        return updated

    async def update_entity(
        self,
        entity_id: UUID,
        name: str | None = None,
        description: str | None = None,
        entity_type: EntityType | None = None,
    ) -> Entity:
        """Change an entity. A new name or description is embedded again for search."""
        entity = await self._repo.get_entity(entity_id)
        if entity is None:
            raise ValueError(f"Entity {entity_id} not found")
        updated = _changed(entity, name=name, description=description, entity_type=entity_type)
        await self._repo.update_entity(updated)

        old_text = self.entity_text(entity.name, entity.description)
        new_text = self.entity_text(updated.name, updated.description)
        if new_text != old_text:
            vector = await self._embed_for_index(new_text)
            if vector:
                await self._repo.index_entity(updated.id, updated.project_id, vector)

        return updated

    # === Deleting ===
    #
    # Deletes also remove what depends on the record: entity links, relationships
    # and the search index entries.

    async def delete_project(self, project_id: UUID) -> None:
        """Delete a project and everything in it"""
        await self._repo.delete_project(project_id)

    async def delete_timeline(self, timeline_id: UUID) -> None:
        """Delete a timeline, its forks and their events"""
        await self._repo.delete_timeline(timeline_id)

    async def delete_event(self, event_id: UUID) -> None:
        """Delete an event"""
        await self._repo.delete_event(event_id)

    async def delete_entity(self, entity_id: UUID) -> None:
        """Delete an entity"""
        await self._repo.delete_entity(entity_id)

    async def unlink_event_entity(
        self, event_id: UUID, entity_id: UUID, role: str | None = None
    ) -> None:
        """Remove an entity from an event, for one role or for all of them"""
        await self._repo.unlink_event_entity(event_id, entity_id, role)

    async def remove_causality(self, cause_event_id: UUID, effect_event_id: UUID) -> int:
        """Remove the causal link between two events, returning how many were removed"""
        return await self._repo.delete_causal_links(cause_event_id, effect_event_id)

    # === Semantic Search ===

    async def _query_vector(self, query: str) -> list[float]:
        """Embed the search text"""
        if not query.strip():
            raise ValueError("Search query must not be empty")
        if self._embedder is None:
            raise ValueError("Semantic search is disabled (EMBEDDING_PROVIDER=none)")
        vectors = await self._embedder.embed([query])
        return vectors[0]

    async def search_similar_events(
        self,
        query: str,
        user_id: UUID,
        timeline_ids: list[UUID] | None = None,
        limit: int = 10,
    ) -> list[tuple[Event, float]]:
        """Semantic search for one user's events by text"""
        vector = await self._query_vector(query)
        results = await self._repo.search_similar_events(vector, user_id, timeline_ids, limit)

        events_with_scores = []
        for event_id, score in results:
            event = await self._repo.get_event(event_id)
            if event:
                events_with_scores.append((event, score))

        return events_with_scores

    async def search_similar_entities(
        self,
        query: str,
        user_id: UUID,
        project_id: UUID | None = None,
        limit: int = 10,
    ) -> list[tuple[Entity, float]]:
        """Semantic search for one user's entities by text"""
        vector = await self._query_vector(query)
        results = await self._repo.search_similar_entities(vector, user_id, project_id, limit)

        entities_with_scores = []
        for entity_id, score in results:
            entity = await self._repo.get_entity(entity_id)
            if entity:
                entities_with_scores.append((entity, score))

        return entities_with_scores

    async def reindex(self, batch_size: int = 64) -> dict[str, int]:
        """Rebuild the search index from the database, for every user.

        The index is emptied first, so this also works after switching to an
        embedding model with a different dimension. Returns how many events and
        entities were indexed.
        """
        if self._embedder is None:
            raise ValueError(
                "Cannot re-index: semantic search is disabled (EMBEDDING_PROVIDER=none)"
            )
        if not self._repo.has_vector:
            raise ValueError("Cannot re-index: no vector store is configured")
        embedder = self._embedder

        await self._repo.clear_index()
        counts = {"events": 0, "entities": 0}

        async def embed_batches[T](items: list[T], text: Callable[[T], str]) -> list[list[float]]:
            vectors: list[list[float]] = []
            for start in range(0, len(items), batch_size):
                batch = items[start : start + batch_size]
                vectors += await embedder.embed([text(item) for item in batch])
            return vectors

        for project in await self._repo.list_all_projects():
            entities = await self._repo.list_entities(project.id)
            vectors = await embed_batches(
                entities, lambda e: self.entity_text(e.name, e.description)
            )
            for entity, vector in zip(entities, vectors, strict=True):
                await self._repo.index_entity(entity.id, project.id, vector)
            counts["entities"] += len(entities)

            for timeline in await self._repo.list_timelines_in_project(project.id):
                events = await self._repo.list_events(timeline.id)
                vectors = await embed_batches(events, lambda e: e.description)
                for event, vector in zip(events, vectors, strict=True):
                    await self._repo.index_event(event.id, timeline.id, vector)
                counts["events"] += len(events)

        return counts


# === Context Manager ===


class TimelineContext:
    """Context manager for service lifecycle"""

    def __init__(self, service: TimelineService):
        self.service = service

    async def __aenter__(self) -> TimelineService:
        await self.service.initialize()
        return self.service

    async def __aexit__(self, *exc_info: object) -> None:
        await self.service.close()

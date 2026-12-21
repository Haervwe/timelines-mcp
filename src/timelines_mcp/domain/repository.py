"""
Repository Layer - Complex queries built from basic CRUD operations

This layer uses ONLY the StorageAdapter protocol (basic CRUD).
All filtering, sorting, joining logic happens HERE in Python.
Database adapters stay thin - just insert/get/update/delete.
"""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from .models import (
    CausalPath,
    Entity,
    EntityEventLink,
    EntityProperties,
    EntityType,
    Event,
    EventType,
    Project,
    Relationship,
    RelationType,
    SourceType,
    StateDelta,
    StateSnapshot,
    Timeline,
    TimelineStatus,
    TimelineSummary,
    WorldState,
)
from .protocols import MetadataFilter, StorageAdapter, VectorAdapter


class TimelineRepository:
    """
    Implements complex operations using ONLY basic CRUD from StorageAdapter.

    NO database-specific code. ALL logic in Python.
    Works identically with any adapter.
    """

    def __init__(self, storage: StorageAdapter, vector: VectorAdapter | None = None):
        """Inject CRUD adapter"""
        self._storage = storage
        self._vector = vector

    @property
    def has_vector(self) -> bool:
        """True when a vector store is configured for semantic search"""
        return self._vector is not None

    async def initialize(self) -> None:
        """Initialize storage"""
        await self._storage.initialize()
        if self._vector:
            await self._vector.initialize()

    async def close(self) -> None:
        """Cleanup"""
        await self._storage.close()
        if self._vector:
            await self._vector.close()

    # ==========================================
    # PROJECT - Composed Operations
    # ==========================================

    async def create_project(
        self,
        user_id: UUID,
        name: str,
        description: str | None = None,
    ) -> Project:
        """Create project - uses basic CRUD"""
        project = Project(
            user_id=user_id,
            name=name,
            description=description,
        )
        await self._storage.insert_project(project)
        return project

    async def get_project(self, project_id: UUID) -> Project | None:
        """Get project - direct CRUD call"""
        return await self._storage.get_project_by_id(project_id)

    async def list_user_projects(self, user_id: UUID) -> list[Project]:
        """List user's projects - direct CRUD call"""
        return await self._storage.get_projects_by_user(user_id)

    # ==========================================
    # TIMELINE - Composed Operations
    # ==========================================

    async def create_timeline(
        self,
        project_id: UUID,
        user_id: UUID,
        name: str,
        description: str | None = None,
        parent_timeline_id: UUID | None = None,
        status: TimelineStatus = TimelineStatus.CANONICAL,
    ) -> Timeline:
        """Create timeline - uses basic CRUD"""
        timeline = Timeline(
            project_id=project_id,
            user_id=user_id,
            name=name,
            description=description,
            parent_timeline_id=parent_timeline_id,
            status=status,
        )
        await self._storage.insert_timeline(timeline)
        return timeline

    async def get_timeline(self, timeline_id: UUID) -> Timeline | None:
        """Get timeline - direct CRUD"""
        return await self._storage.get_timeline_by_id(timeline_id)

    async def list_timelines_in_project(
        self, project_id: UUID, parent_timeline_id: UUID | None = None
    ) -> list[Timeline]:
        """
        List timelines - filtering logic in Python, NOT in database.
        Uses basic get_timelines_by_project, filters in memory.
        """
        timelines = await self._storage.get_timelines_by_project(project_id)

        # Filter by parent in Python
        if parent_timeline_id is not None:
            timelines = [t for t in timelines if t.parent_timeline_id == parent_timeline_id]

        return timelines

    async def get_timeline_children(self, parent_id: UUID) -> list[Timeline]:
        """Get child timelines - direct CRUD call"""
        return await self._storage.get_timelines_by_parent(parent_id)

    async def get_timeline_tree(
        self, root_timeline_id: UUID, max_depth: int = 10
    ) -> list[Timeline]:
        """
        Build timeline hierarchy - uses ONLY basic CRUD.
        Recursion logic in Python, NOT database.
        """
        result: list[Timeline] = []

        async def traverse(timeline_id: UUID, depth: int) -> None:
            if depth > max_depth:
                return
            timeline = await self._storage.get_timeline_by_id(timeline_id)
            if timeline:
                result.append(timeline)
                children = await self._storage.get_timelines_by_parent(timeline_id)
                for child in children:
                    await traverse(child.id, depth + 1)

        await traverse(root_timeline_id, 0)
        return result

    async def fork_timeline(
        self,
        source_timeline_id: UUID,
        branch_name: str,
        from_timestamp: datetime,
        status: TimelineStatus = TimelineStatus.HYPOTHETICAL,
    ) -> Timeline:
        """
        Fork timeline - logic in Python using basic CRUD.
        No special database support needed.
        """
        source = await self._storage.get_timeline_by_id(source_timeline_id)
        if not source:
            raise ValueError(f"Timeline {source_timeline_id} not found")

        # Create new timeline
        forked = Timeline(
            project_id=source.project_id,
            user_id=source.user_id,
            name=branch_name,
            parent_timeline_id=source_timeline_id,
            status=status,
        )
        await self._storage.insert_timeline(forked)

        # Copy events up to fork point - uses basic CRUD
        events = await self._storage.get_events_by_timeline(source_timeline_id)
        events_to_copy = [e for e in events if e.timestamp <= from_timestamp]

        # Source event id -> id of its copy in the fork
        copies: dict[UUID, UUID] = {}

        for event in events_to_copy:
            new_event = Event(
                timeline_id=forked.id,
                timestamp=event.timestamp,
                end_timestamp=event.end_timestamp,
                event_type=event.event_type,
                description=event.description,
                importance_score=event.importance_score,
                detail_level=event.detail_level,
                state_delta=event.state_delta,
                metadata=event.metadata,
            )
            await self._storage.insert_event(new_event)
            copies[event.id] = new_event.id

        for source_id, copy_id in copies.items():
            # Entities keep their role in the copied event
            links = await self._storage.get_event_entity_links_by_event(source_id)
            for entity_id, role in links:
                await self._storage.insert_event_entity_link(copy_id, entity_id, role)

            # Relationships between two copied events are rebuilt between the copies.
            # A link to an event after the fork point (or in another timeline) is dropped.
            rels = await self._storage.get_relationships_by_source(source_id, SourceType.EVENT)
            for rel in rels:
                if rel.target_type != SourceType.EVENT or rel.target_id not in copies:
                    continue
                await self._storage.insert_relationship(
                    Relationship(
                        source_id=copy_id,
                        source_type=SourceType.EVENT,
                        target_id=copies[rel.target_id],
                        target_type=SourceType.EVENT,
                        relation_type=rel.relation_type,
                        strength=rel.strength,
                        valid_from=rel.valid_from,
                        valid_until=rel.valid_until,
                        metadata=rel.metadata,
                    )
                )

            # The copy has the same description, so it reuses the source's embedding
            if self._vector:
                stored = await self._vector.get_vector_by_id(str(source_id))
                if stored:
                    await self.index_event(copy_id, forked.id, list(stored[0]))

        return forked

    # ==========================================
    # EVENT - Composed Operations
    # ==========================================

    async def add_event(
        self,
        timeline_id: UUID,
        timestamp: datetime,
        event_type: EventType,
        description: str,
        state_delta: StateDelta | None = None,
        importance_score: Decimal = Decimal("0.5"),
        end_timestamp: datetime | None = None,
    ) -> Event:
        """Add event - uses basic CRUD"""
        event = Event(
            timeline_id=timeline_id,
            timestamp=timestamp,
            event_type=event_type,
            description=description,
            state_delta=state_delta or StateDelta(),
            importance_score=importance_score,
            end_timestamp=end_timestamp,
        )
        await self._storage.insert_event(event)
        return event

    async def get_event(self, event_id: UUID) -> Event | None:
        """Get event - direct CRUD"""
        return await self._storage.get_event_by_id(event_id)

    async def query_events(
        self,
        timeline_id: UUID,
        start: datetime | None = None,
        end: datetime | None = None,
        event_types: list[EventType] | None = None,
        min_importance: Decimal = Decimal("0.0"),
        detail_level: int | None = None,
        limit: int | None = None,
    ) -> list[Event]:
        """
        Query events - filtering/sorting in Python, NOT database.
        Uses basic get_events_by_timeline, processes in memory.
        """
        # Get all events for timeline
        events = await self._storage.get_events_by_timeline(timeline_id)

        # Apply filters in Python
        if start:
            events = [e for e in events if e.timestamp >= start]
        if end:
            events = [e for e in events if e.timestamp <= end]
        if event_types:
            events = [e for e in events if e.event_type in event_types]
        if min_importance:
            events = [e for e in events if e.importance_score >= min_importance]
        if detail_level is not None:
            events = [e for e in events if e.detail_level == detail_level]

        # Sort in Python
        events = sorted(events, key=lambda e: e.timestamp)

        # Limit in Python
        if limit:
            events = events[:limit]

        return events

    async def get_events_before(
        self, timeline_id: UUID, timestamp: datetime, limit: int = 100
    ) -> list[Event]:
        """Get recent events - filtering in Python"""
        events = await self._storage.get_events_by_timeline(timeline_id)
        events = [e for e in events if e.timestamp < timestamp]
        events = sorted(events, key=lambda e: e.timestamp, reverse=True)
        return events[:limit]

    async def get_events_after(
        self, timeline_id: UUID, timestamp: datetime, limit: int = 100
    ) -> list[Event]:
        """Get future events - filtering in Python"""
        events = await self._storage.get_events_by_timeline(timeline_id)
        events = [e for e in events if e.timestamp > timestamp]
        events = sorted(events, key=lambda e: e.timestamp)
        return events[:limit]

    # ==========================================
    # STATE RECONSTRUCTION - Pure Logic
    # ==========================================

    async def reconstruct_state_at(
        self,
        timeline_id: UUID,
        timestamp: datetime,
        entity_ids: list[UUID] | None = None,
    ) -> WorldState:
        """
        Reconstruct state - ALL logic in Python.
        Uses basic CRUD to get snapshots and events.
        """
        # Find nearest snapshot using basic CRUD
        snapshots = await self._storage.get_snapshots_by_timeline(timeline_id)
        snapshots = [s for s in snapshots if s.timestamp <= timestamp]

        if snapshots:
            nearest = max(snapshots, key=lambda s: s.timestamp)
            state = nearest.state
            start_time = nearest.timestamp
        else:
            state = WorldState()
            start_time = datetime.min.replace(tzinfo=UTC)

        # Get events to replay
        events = await self.query_events(timeline_id=timeline_id, start=start_time, end=timestamp)

        # Apply deltas in Python
        for event in events:
            if event.state_delta:
                state.global_properties.update(event.state_delta.global_changes)
                for entity_id, changes in event.state_delta.entity_changes.items():
                    if entity_ids is None or entity_id in entity_ids:
                        if entity_id not in state.entity_states:
                            state.entity_states[entity_id] = {}
                        state.entity_states[entity_id].update(changes)

        return state

    async def save_state_snapshot(
        self, timeline_id: UUID, timestamp: datetime, state: WorldState
    ) -> StateSnapshot:
        """Save snapshot - uses basic CRUD"""
        snapshot = StateSnapshot(timeline_id=timeline_id, timestamp=timestamp, state=state)
        await self._storage.insert_snapshot(snapshot)
        return snapshot

    # ==========================================
    # ENTITY - Composed Operations
    # ==========================================

    async def create_entity(
        self,
        project_id: UUID,
        entity_type: EntityType,
        name: str,
        description: str,
        properties: EntityProperties | None = None,
    ) -> Entity:
        """Create entity - uses basic CRUD"""
        entity = Entity(
            project_id=project_id,
            entity_type=entity_type,
            name=name,
            description=description,
            properties=properties or EntityProperties(),
        )
        await self._storage.insert_entity(entity)
        return entity

    async def get_entity(self, entity_id: UUID) -> Entity | None:
        """Get entity - direct CRUD"""
        return await self._storage.get_entity_by_id(entity_id)

    async def list_entities(
        self, project_id: UUID, entity_type: EntityType | None = None
    ) -> list[Entity]:
        """List entities - filtering in Python"""
        entities = await self._storage.get_entities_by_project(project_id)
        if entity_type:
            entities = [e for e in entities if e.entity_type == entity_type]
        return entities

    # ==========================================
    # EVENT-ENTITY RELATIONSHIPS
    # ==========================================

    async def link_event_entity(self, event_id: UUID, entity_id: UUID, role: str) -> None:
        """Link event to entity - basic CRUD"""
        await self._storage.insert_event_entity_link(event_id, entity_id, role)

    async def get_event_entities(self, event_id: UUID) -> list[EntityEventLink]:
        """Get entities in event - uses basic CRUD"""
        links = await self._storage.get_event_entity_links_by_event(event_id)
        result = []
        for entity_id, role in links:
            entity = await self._storage.get_entity_by_id(entity_id)
            if entity:
                result.append(EntityEventLink(entity=entity, role=role))
        return result

    async def get_entity_events(
        self,
        entity_id: UUID,
        timeline_id: UUID,
        start: datetime | None = None,
        end: datetime | None = None,
        role: str | None = None,
    ) -> list[Event]:
        """
        Get events involving entity - logic in Python.
        Uses basic CRUD + filtering.
        """
        # Get event IDs for entity
        links = await self._storage.get_event_entity_links_by_entity(entity_id)

        if role:
            links = [(eid, r) for eid, r in links if r == role]

        event_ids = {eid for eid, _ in links}

        # Get events and filter
        events = await self._storage.get_events_by_timeline(timeline_id)
        events = [e for e in events if e.id in event_ids]

        if start:
            events = [e for e in events if e.timestamp >= start]
        if end:
            events = [e for e in events if e.timestamp <= end]

        return sorted(events, key=lambda e: e.timestamp)

    async def get_events_at_location(
        self,
        location_id: UUID,
        timeline_id: UUID,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Event]:
        """Get events at location - uses basic operations"""
        return await self.get_entity_events(location_id, timeline_id, start, end, role="location")

    async def get_events_with_entities(
        self,
        entity_ids: list[UUID],
        timeline_id: UUID,
        match_all: bool = False,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Event]:
        """
        Find events with multiple entities - logic in Python.
        Uses basic CRUD + set operations.
        """
        if match_all:
            # All entities must be present - intersection
            event_sets = []
            for entity_id in entity_ids:
                events = await self.get_entity_events(entity_id, timeline_id, start, end)
                event_sets.append({e.id for e in events})
            common_ids = set.intersection(*event_sets) if event_sets else set()
            events = await self._storage.get_events_by_timeline(timeline_id)
            result = [e for e in events if e.id in common_ids]
        else:
            # Any entity - union
            all_event_ids: set[UUID] = set()
            for entity_id in entity_ids:
                events = await self.get_entity_events(entity_id, timeline_id, start, end)
                all_event_ids.update(e.id for e in events)
            events = await self._storage.get_events_by_timeline(timeline_id)
            result = [e for e in events if e.id in all_event_ids]

        return sorted(result, key=lambda e: e.timestamp)

    # ==========================================
    # RELATIONSHIPS & CAUSALITY
    # ==========================================

    async def create_relationship(
        self,
        source_id: UUID,
        source_type: SourceType,
        target_id: UUID,
        target_type: SourceType,
        relation_type: RelationType,
        strength: Decimal = Decimal("1.0"),
        valid_from: datetime | None = None,
        valid_until: datetime | None = None,
    ) -> Relationship:
        """Create relationship - basic CRUD"""
        rel = Relationship(
            source_id=source_id,
            source_type=source_type,
            target_id=target_id,
            target_type=target_type,
            relation_type=relation_type,
            strength=strength,
            valid_from=valid_from,
            valid_until=valid_until,
        )
        await self._storage.insert_relationship(rel)
        return rel

    async def get_relationships(
        self,
        entity_id: UUID,
        relation_type: RelationType | None = None,
        at_time: datetime | None = None,
        as_source: bool = True,
        as_target: bool = True,
    ) -> list[Relationship]:
        """
        Get relationships - uses basic CRUD + filtering in Python.
        """
        relationships = []

        if as_source:
            rels = await self._storage.get_relationships_by_source(entity_id, SourceType.EVENT)
            relationships.extend(rels)

        if as_target:
            rels = await self._storage.get_relationships_by_target(entity_id, SourceType.EVENT)
            relationships.extend(rels)

        # Filter in Python
        if relation_type:
            relationships = [r for r in relationships if r.relation_type == relation_type]

        if at_time:
            relationships = [
                r
                for r in relationships
                if (r.valid_from is None or r.valid_from <= at_time)
                and (r.valid_until is None or r.valid_until >= at_time)
            ]

        return relationships

    async def trace_causality(
        self, event_id: UUID, max_depth: int = 5, forward: bool = True
    ) -> list[CausalPath]:
        """
        Trace causal chains - BFS algorithm in Python.
        Uses ONLY basic CRUD for relationships.
        """
        visited = set()
        paths = []

        async def bfs(current_id: UUID, depth: int, path: list[Event]) -> None:
            if depth > max_depth or current_id in visited:
                return
            visited.add(current_id)

            event = await self._storage.get_event_by_id(current_id)
            if not event:
                return

            current_path = path + [event]

            # Get relationships
            if forward:
                rels = await self._storage.get_relationships_by_source(current_id, SourceType.EVENT)
            else:
                rels = await self._storage.get_relationships_by_target(current_id, SourceType.EVENT)

            # Filter for causal relationships
            rels = [r for r in rels if r.relation_type == RelationType.CAUSAL]

            if not rels:
                # End of chain
                paths.append(CausalPath(events=current_path))
                return

            # Continue traversal
            for rel in rels:
                next_id = rel.target_id if forward else rel.source_id
                await bfs(next_id, depth + 1, current_path)

        await bfs(event_id, 0, [])
        return paths

    # ==========================================
    # UPDATE & DELETE
    # ==========================================

    async def update_project(self, project: Project) -> None:
        """Save a changed project"""
        await self._storage.update_project(project)

    async def update_timeline(self, timeline: Timeline) -> None:
        """Save a changed timeline"""
        await self._storage.update_timeline(timeline)

    async def update_event(self, event: Event) -> None:
        """Save a changed event"""
        await self._storage.update_event(event)

    async def update_entity(self, entity: Entity) -> None:
        """Save a changed entity"""
        await self._storage.update_entity(entity)

    async def _forget(self, record_id: UUID, record_type: SourceType) -> None:
        """Remove what points at a record that storage cannot cascade to:
        relationships (they have no foreign keys) and its search vector."""
        rels = await self._storage.get_relationships_by_source(record_id, record_type)
        rels += await self._storage.get_relationships_by_target(record_id, record_type)
        for rel in rels:
            await self._storage.delete_relationship(rel.id)
        if self._vector and record_type != SourceType.TIMELINE:
            await self._vector.delete_vector(str(record_id))

    async def _forget_timeline(self, timeline_id: UUID) -> None:
        """Forget a timeline, its events and all of its descendant timelines"""
        for child in await self._storage.get_timelines_by_parent(timeline_id):
            await self._forget_timeline(child.id)
        for event in await self._storage.get_events_by_timeline(timeline_id):
            await self._forget(event.id, SourceType.EVENT)
        await self._forget(timeline_id, SourceType.TIMELINE)

    async def delete_event(self, event_id: UUID) -> None:
        """Delete an event with its entity links, relationships and search vector"""
        await self._forget(event_id, SourceType.EVENT)
        await self._storage.delete_event(event_id)

    async def delete_entity(self, entity_id: UUID) -> None:
        """Delete an entity with its event links, relationships and search vector"""
        await self._forget(entity_id, SourceType.ENTITY)
        await self._storage.delete_entity(entity_id)

    async def delete_timeline(self, timeline_id: UUID) -> None:
        """Delete a timeline, its forks, and everything in them"""
        await self._forget_timeline(timeline_id)
        await self._storage.delete_timeline(timeline_id)

    async def delete_project(self, project_id: UUID) -> None:
        """Delete a project with all of its timelines, events and entities"""
        for timeline in await self._storage.get_timelines_by_project(project_id):
            if timeline.parent_timeline_id is None:
                await self._forget_timeline(timeline.id)
        for entity in await self._storage.get_entities_by_project(project_id):
            await self._forget(entity.id, SourceType.ENTITY)
        await self._storage.delete_project(project_id)

    async def unlink_event_entity(
        self, event_id: UUID, entity_id: UUID, role: str | None = None
    ) -> None:
        """Remove an entity from an event, for one role or for all of them"""
        await self._storage.delete_event_entity_link(event_id, entity_id, role)

    async def delete_causal_links(self, cause_event_id: UUID, effect_event_id: UUID) -> int:
        """Delete the causal relationships from one event to another, returning the count"""
        rels = await self._storage.get_relationships_by_source(cause_event_id, SourceType.EVENT)
        rels = [
            r
            for r in rels
            if r.relation_type == RelationType.CAUSAL
            and r.target_type == SourceType.EVENT
            and r.target_id == effect_event_id
        ]
        for rel in rels:
            await self._storage.delete_relationship(rel.id)
        return len(rels)

    # ==========================================
    # SUMMARY
    # ==========================================

    async def get_timeline_summary(
        self,
        timeline_id: UUID,
        at_time: datetime | None = None,
        recency_window: int = 10,
        importance_threshold: Decimal = Decimal("0.7"),
    ) -> TimelineSummary:
        """Summarize a timeline up to at_time (or all of it): how many events,
        the span they cover, the latest ones and the important ones.
        Both event lists are in chronological order."""
        events = await self.query_events(timeline_id=timeline_id, end=at_time)

        if not events:
            return TimelineSummary()

        return TimelineSummary(
            recent_events=events[-recency_window:] if recency_window > 0 else [],
            important_events=[e for e in events if e.importance_score >= importance_threshold],
            event_count=len(events),
            first_event=events[0].timestamp,
            last_event=events[-1].timestamp,
        )

    # ==========================================
    # VECTOR OPERATIONS (if enabled)
    # ==========================================

    async def _owner_of(self, project_id: UUID) -> UUID | None:
        project = await self._storage.get_project_by_id(project_id)
        return project.user_id if project else None

    async def index_event(self, event_id: UUID, timeline_id: UUID, embedding: list[float]) -> None:
        """Index event - embedding generated by the service.

        The owner and project are stored with the vector, so that a search only
        ever matches the caller's own data.
        """
        if not self._vector:
            return
        timeline = await self._storage.get_timeline_by_id(timeline_id)
        owner = await self._owner_of(timeline.project_id) if timeline else None
        if timeline is None or owner is None:
            raise ValueError(f"Timeline {timeline_id} not found")
        await self._vector.insert_vector(
            id=str(event_id),
            embedding=embedding,
            metadata={
                "type": "event",
                "timeline_id": str(timeline_id),
                "project_id": str(timeline.project_id),
                "user_id": str(owner),
            },
        )

    async def index_entity(self, entity_id: UUID, project_id: UUID, embedding: list[float]) -> None:
        """Index entity - embedding generated by the service"""
        if not self._vector:
            return
        owner = await self._owner_of(project_id)
        if owner is None:
            raise ValueError(f"Project {project_id} not found")
        await self._vector.insert_vector(
            id=str(entity_id),
            embedding=embedding,
            metadata={"type": "entity", "project_id": str(project_id), "user_id": str(owner)},
        )

    async def clear_index(self) -> None:
        """Empty the search index"""
        if self._vector:
            await self._vector.clear()

    async def list_all_projects(self) -> list[Project]:
        """Every project of every user"""
        return await self._storage.get_all_projects()

    async def list_events(self, timeline_id: UUID) -> list[Event]:
        """Every event of a timeline, unordered"""
        return await self._storage.get_events_by_timeline(timeline_id)

    async def search_similar_events(
        self,
        query_embedding: list[float],
        user_id: UUID,
        timeline_ids: list[UUID] | None = None,
        limit: int = 10,
    ) -> list[tuple[UUID, float]]:
        """Semantic search over one user's events, optionally limited to some timelines"""
        if not self._vector:
            return []

        metadata_filter: MetadataFilter = {"type": "event", "user_id": str(user_id)}
        if timeline_ids:
            metadata_filter["timeline_id"] = [str(t) for t in timeline_ids]

        results = await self._vector.search_vectors(query_embedding, limit, metadata_filter)
        return [(UUID(id_str), score) for id_str, score in results]

    async def search_similar_entities(
        self,
        query_embedding: list[float],
        user_id: UUID,
        project_id: UUID | None = None,
        limit: int = 10,
    ) -> list[tuple[UUID, float]]:
        """Semantic search over one user's entities, optionally limited to one project"""
        if not self._vector:
            return []

        metadata_filter: MetadataFilter = {"type": "entity", "user_id": str(user_id)}
        if project_id:
            metadata_filter["project_id"] = str(project_id)

        results = await self._vector.search_vectors(query_embedding, limit, metadata_filter)
        return [(UUID(id_str), score) for id_str, score in results]

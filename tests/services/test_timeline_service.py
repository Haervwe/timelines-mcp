"""
Tests for TimelineService

Exercises the service layer end to end against in-memory adapters.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from timelines_mcp.domain.models import EntityType, EventType, RelationType, SourceType
from timelines_mcp.services.timeline_service import TimelineContext, TimelineService

T0 = datetime(2024, 1, 1, tzinfo=UTC)


@pytest.fixture
async def project(service):
    return await service.create_project(uuid4(), "Saga", "A long story")


@pytest.fixture
async def timeline(service, project):
    return await service.create_timeline(project.id, project.user_id, "Main", "Canon")


class TestProjects:
    async def test_create_get_and_list(self, service):
        user_id = uuid4()
        project = await service.create_project(user_id, "Saga", "desc")

        assert project.name == "Saga"
        assert project.description == "desc"
        assert (await service.get_project(project.id)) == project
        assert [p.id for p in await service.list_user_projects(user_id)] == [project.id]

    async def test_get_missing_project_returns_none(self, service):
        assert await service.get_project(uuid4()) is None


class TestTimelines:
    async def test_create_get_list_and_tree(self, service, project, timeline):
        child = await service.create_timeline(
            project.id, project.user_id, "Branch", parent_timeline_id=timeline.id
        )

        assert (await service.get_timeline(timeline.id)).name == "Main"
        assert {t.id for t in await service.list_timelines(project.id)} >= {timeline.id}
        assert [t.id for t in await service.list_timelines(project.id, timeline.id)] == [child.id]
        tree_ids = {t.id for t in await service.get_timeline_tree(timeline.id)}
        assert tree_ids == {timeline.id, child.id}

    async def test_fork_copies_events_up_to_timestamp(self, service, timeline):
        await service.add_event(timeline.id, T0, EventType.OBSERVATION, "before")
        await service.add_event(timeline.id, T0 + timedelta(days=2), EventType.OBSERVATION, "after")

        fork = await service.fork_timeline(timeline.id, "What if", T0 + timedelta(days=1))

        assert fork.parent_timeline_id == timeline.id
        events = await service.query_events(fork.id)
        assert [e.description for e in events] == ["before"]

    async def test_fork_without_vector_store_copies_events(self, service_no_vector):
        project = await service_no_vector.create_project(uuid4(), "Saga")
        timeline = await service_no_vector.create_timeline(project.id, project.user_id, "Main")
        await service_no_vector.add_event(timeline.id, T0, EventType.OBSERVATION, "before")

        fork = await service_no_vector.fork_timeline(timeline.id, "What if", T0)

        assert len(await service_no_vector.query_events(fork.id)) == 1

    async def test_fork_skips_unindexed_events_and_other_relationships(self, service_no_embedder):
        svc = service_no_embedder
        project = await svc.create_project(uuid4(), "Saga")
        timeline = await svc.create_timeline(project.id, project.user_id, "Main")
        event = await svc.add_event(timeline.id, T0, EventType.OBSERVATION, "before")
        entity = await svc.create_entity(project.id, EntityType.CHARACTER, "Aria", "A knight")
        # A relationship from an event to something that is not an event is not copied
        await svc._repo.create_relationship(
            event.id, SourceType.EVENT, entity.id, SourceType.ENTITY, RelationType.REFERENTIAL
        )

        fork = await svc.fork_timeline(timeline.id, "What if", T0)

        (copy,) = await svc.query_events(fork.id)
        assert await svc._repo.get_relationships(copy.id) == []
        assert await svc._repo._vector.get_vector_by_id(str(copy.id)) is None


class TestEvents:
    async def test_query_and_recent_events(self, service, timeline):
        low = await service.add_event(
            timeline.id, T0, EventType.OBSERVATION, "low", importance_score=Decimal("0.1")
        )
        high = await service.add_event(
            timeline.id,
            T0 + timedelta(hours=1),
            EventType.MILESTONE,
            "high",
            importance_score=Decimal("0.9"),
        )

        filtered = await service.query_events(
            timeline.id,
            start=T0,
            end=T0 + timedelta(days=1),
            event_types=[EventType.MILESTONE],
            min_importance=Decimal("0.5"),
            limit=10,
        )
        assert [e.id for e in filtered] == [high.id]

        recent = await service.get_recent_events(timeline.id, T0 + timedelta(minutes=30))
        assert [e.id for e in recent] == [low.id]

    async def test_get_missing_event_returns_none(self, service):
        assert await service.get_event(uuid4()) is None


class TestStateReconstruction:
    async def test_reconstruct_and_checkpoint(self, service, timeline):
        await service.add_event(timeline.id, T0, EventType.OBSERVATION, "x")

        state = await service.reconstruct_state(timeline.id, T0 + timedelta(days=1))
        assert state.entity_states == {}

        await service.save_checkpoint(timeline.id, T0 + timedelta(days=1))
        snapshots = await service._repo._storage.get_snapshots_by_timeline(timeline.id)
        assert [s.timestamp for s in snapshots] == [T0 + timedelta(days=1)]


class TestEntities:
    async def test_create_get_and_list(self, service, project):
        hero = await service.create_entity(project.id, EntityType.CHARACTER, "Ana", "Hero")
        await service.create_entity(project.id, EntityType.PLACE, "Town", "Home")

        assert (await service.get_entity(hero.id)).name == "Ana"
        assert len(await service.list_entities(project.id)) == 2
        characters = await service.list_entities(project.id, EntityType.CHARACTER)
        assert [e.id for e in characters] == [hero.id]

    async def test_links_and_entity_queries(self, service, project, timeline):
        ana = await service.create_entity(project.id, EntityType.CHARACTER, "Ana", "Hero")
        ben = await service.create_entity(project.id, EntityType.CHARACTER, "Ben", "Friend")
        town = await service.create_entity(project.id, EntityType.PLACE, "Town", "Home")

        meet = await service.add_event(timeline.id, T0, EventType.INTERACTION, "meet")
        solo = await service.add_event(
            timeline.id, T0 + timedelta(hours=1), EventType.OBSERVATION, "solo"
        )

        await service.link_event_entity(meet.id, ana.id, "participant")
        await service.link_event_entity(meet.id, ben.id, "participant")
        await service.link_event_entity(meet.id, town.id, "location")
        await service.link_event_entity(solo.id, ana.id, "participant")

        linked = await service.get_event_entities(meet.id)
        assert {link.entity.id for link in linked} == {ana.id, ben.id, town.id}

        ana_events = await service.get_entity_events(ana.id, timeline.id)
        assert [e.id for e in ana_events] == [meet.id, solo.id]

        at_town = await service.get_events_at_location(town.id, timeline.id)
        assert [e.id for e in at_town] == [meet.id]

        together = await service.get_character_interactions([ana.id, ben.id], timeline.id)
        assert [e.id for e in together] == [meet.id]


class TestCausality:
    async def test_establish_and_trace(self, service, timeline):
        cause = await service.add_event(timeline.id, T0, EventType.TRANSITION, "storm")
        effect = await service.add_event(
            timeline.id, T0 + timedelta(hours=1), EventType.DESTRUCTION, "flood"
        )

        rel = await service.establish_causality(cause.id, effect.id, Decimal("0.8"))
        assert rel.relation_type == RelationType.CAUSAL
        assert rel.strength == Decimal("0.8")

        forward = await service.trace_causal_chain(cause.id, "Effects")
        assert any(effect.id in [e.id for e in p.events] for p in forward)

        backward = await service.trace_causal_chain(effect.id, "backward")
        assert any(cause.id in [e.id for e in p.events] for p in backward)


class TestLifecycle:
    async def test_context_manager_initializes_and_closes(self):
        repo = MagicMock()
        repo.initialize = AsyncMock()
        repo.close = AsyncMock()
        service = TimelineService(repository=repo)

        async with TimelineContext(service) as svc:
            assert svc is service
            repo.initialize.assert_awaited_once()
            repo.close.assert_not_awaited()

        repo.close.assert_awaited_once()

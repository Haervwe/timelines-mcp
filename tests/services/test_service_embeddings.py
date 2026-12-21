"""End-to-end embedding behaviour of TimelineService"""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from timelines_mcp.domain.models import EntityType, EventType

from .conftest import DIMS


async def _setup(svc):
    user_id = uuid4()
    project = await svc.create_project(user_id, "Saga")
    timeline = await svc.create_timeline(project.id, user_id, "Main")
    return project, timeline


async def test_events_are_embedded_and_searchable_by_text(service, embedder):
    _, timeline = await _setup(service)
    now = datetime.now(UTC)
    dragon = await service.add_event(
        timeline.id, now, EventType.OBSERVATION, "the dragon burns the village"
    )
    await service.add_event(timeline.id, now, EventType.OBSERVATION, "merchants trade silk")

    assert ["the dragon burns the village"] in embedder.calls

    results = await service.search_similar_events("dragon village", timeline_ids=[timeline.id])
    assert results[0][0].id == dragon.id


async def test_entities_are_embedded_and_searchable_by_text(service, embedder):
    project, _ = await _setup(service)
    ana = await service.create_entity(
        project.id, EntityType.CHARACTER, "Ana", "a young blacksmith from the north"
    )
    await service.create_entity(project.id, EntityType.PLACE, "Port", "a busy harbour town")

    assert ["Ana: a young blacksmith from the north"] in embedder.calls

    results = await service.search_similar_entities("blacksmith", project_id=project.id)
    assert results[0][0].id == ana.id
    assert 0.0 <= results[0][1] <= 1.0


async def test_api_takes_no_vectors(service):
    import inspect

    for name in (
        "add_event",
        "create_entity",
        "search_similar_events",
        "search_similar_entities",
    ):
        params = inspect.signature(getattr(service, name)).parameters
        assert not any("embedding" in p for p in params), name


async def test_without_embedder_nothing_is_indexed_and_search_is_disabled(
    service_no_embedder, chroma_adapter
):
    project, timeline = await _setup(service_no_embedder)
    await service_no_embedder.create_entity(project.id, EntityType.CHARACTER, "Ana", "hero")
    await service_no_embedder.add_event(
        timeline.id, datetime.now(UTC), EventType.OBSERVATION, "nothing indexed"
    )

    vector = [1.0] + [0.0] * (DIMS - 1)
    assert await chroma_adapter.search_vectors(vector) == []

    with pytest.raises(ValueError, match="disabled"):
        await service_no_embedder.search_similar_events("hero")
    with pytest.raises(ValueError, match="disabled"):
        await service_no_embedder.search_similar_entities("hero")


async def test_search_rejects_empty_query(service):
    with pytest.raises(ValueError, match="must not be empty"):
        await service.search_similar_entities("   ")


async def test_search_without_vector_store_returns_empty(service_no_vector):
    assert await service_no_vector.search_similar_events("hero") == []


async def test_no_vector_store_skips_embedding(service_no_vector, embedder):
    project, timeline = await _setup(service_no_vector)
    await service_no_vector.create_entity(project.id, EntityType.CHARACTER, "Ana", "hero")
    await service_no_vector.add_event(
        timeline.id, datetime.now(UTC), EventType.OBSERVATION, "no store"
    )
    assert embedder.calls == []


async def test_search_skips_deleted_rows(service, sqlite_adapter):
    project, timeline = await _setup(service)
    entity = await service.create_entity(project.id, EntityType.CHARACTER, "Ana", "hero")
    event = await service.add_event(
        timeline.id, datetime.now(UTC), EventType.OBSERVATION, "hero arrives"
    )
    await sqlite_adapter.delete_entity(entity.id)
    await sqlite_adapter.delete_event(event.id)

    assert await service.search_similar_entities("hero") == []
    assert await service.search_similar_events("hero") == []

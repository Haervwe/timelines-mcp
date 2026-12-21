"""Repository vector tests: entity indexing and filtered event search"""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from timelines_mcp.domain.models import EntityType, EventType


def _vec(axis: int, dims: int = 8) -> list[float]:
    v = [0.0] * dims
    v[axis] = 1.0
    return v


async def _project_with_two_timelines(repo):
    user_id = uuid4()
    project = await repo.create_project(user_id=user_id, name="P")
    t1 = await repo.create_timeline(project_id=project.id, user_id=user_id, name="T1")
    t2 = await repo.create_timeline(project_id=project.id, user_id=user_id, name="T2")
    return project, t1, t2


async def _other_users_data(repo):
    """An indexed event and entity that belong to somebody else"""
    project, t1, _ = await _project_with_two_timelines(repo)
    event = await repo.add_event(t1.id, datetime.now(UTC), EventType.OBSERVATION, "theirs")
    entity = await repo.create_entity(project.id, EntityType.CHARACTER, "Zed", "stranger")
    await repo.index_event(event.id, t1.id, _vec(0))
    await repo.index_entity(entity.id, project.id, _vec(1))


async def test_has_vector(repository, repository_with_vector):
    assert repository.has_vector is False
    assert repository_with_vector.has_vector is True


async def test_event_search_filters_by_timeline_and_excludes_entities(repository_with_vector):
    repo = repository_with_vector
    project, t1, t2 = await _project_with_two_timelines(repo)
    now = datetime.now(UTC)
    e1 = await repo.add_event(t1.id, now, EventType.OBSERVATION, "in t1")
    e2 = await repo.add_event(t2.id, now, EventType.OBSERVATION, "in t2")
    entity = await repo.create_entity(project.id, EntityType.CHARACTER, "Ana", "hero")

    await repo.index_event(e1.id, t1.id, _vec(0))
    await repo.index_event(e2.id, t2.id, _vec(0))
    await repo.index_entity(entity.id, project.id, _vec(0))

    await _other_users_data(repo)
    user = project.user_id

    only_t1 = await repo.search_similar_events(_vec(0), user, timeline_ids=[t1.id])
    assert [i for i, _ in only_t1] == [e1.id]

    both = await repo.search_similar_events(_vec(0), user, timeline_ids=[t1.id, t2.id])
    assert {i for i, _ in both} == {e1.id, e2.id}

    unfiltered = await repo.search_similar_events(_vec(0), user)
    assert {i for i, _ in unfiltered} == {e1.id, e2.id}


async def test_entity_search_filters_by_project(repository_with_vector):
    repo = repository_with_vector
    p1, _, _ = await _project_with_two_timelines(repo)
    p2 = await repo.create_project(user_id=p1.user_id, name="P2")
    await _other_users_data(repo)
    a = await repo.create_entity(p1.id, EntityType.CHARACTER, "Ana", "hero")
    b = await repo.create_entity(p2.id, EntityType.CHARACTER, "Bo", "villain")
    await repo.index_entity(a.id, p1.id, _vec(1))
    await repo.index_entity(b.id, p2.id, _vec(1))

    in_p1 = await repo.search_similar_entities(_vec(1), p1.user_id, project_id=p1.id)
    assert [i for i, _ in in_p1] == [a.id]

    everywhere = await repo.search_similar_entities(_vec(1), p1.user_id)
    assert {i for i, _ in everywhere} == {a.id, b.id}


async def test_entity_vector_ops_without_vector_store(repository):
    project, _, _ = await _project_with_two_timelines(repository)
    entity = await repository.create_entity(project.id, EntityType.CHARACTER, "Ana", "hero")
    await repository.index_entity(entity.id, project.id, _vec(0))
    assert await repository.search_similar_entities(_vec(0), project.user_id) == []
    await repository.clear_index()  # nothing to clear: no error


async def test_indexing_needs_an_existing_timeline_and_project(repository_with_vector):
    with pytest.raises(ValueError, match="Timeline .* not found"):
        await repository_with_vector.index_event(uuid4(), uuid4(), _vec(0))
    with pytest.raises(ValueError, match="Project .* not found"):
        await repository_with_vector.index_entity(uuid4(), uuid4(), _vec(0))


async def test_index_stores_owner_and_project(repository_with_vector):
    repo = repository_with_vector
    project, t1, _ = await _project_with_two_timelines(repo)
    event = await repo.add_event(t1.id, datetime.now(UTC), EventType.OBSERVATION, "mine")
    await repo.index_event(event.id, t1.id, _vec(0))

    _, metadata = await repo._vector.get_vector_by_id(str(event.id))
    assert metadata == {
        "type": "event",
        "timeline_id": str(t1.id),
        "project_id": str(project.id),
        "user_id": str(project.user_id),
    }

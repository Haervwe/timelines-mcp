"""
End-to-end tests for the update and delete tools.
"""

from typing import Any
from uuid import UUID, uuid4

import pytest
from fastmcp.exceptions import ToolError

from timelines_mcp.domain.models import RelationType, SourceType
from timelines_mcp.domain.repository import TimelineRepository
from timelines_mcp.services.timeline_service import TimelineService

from .conftest import USER_B

T1 = "2024-01-01T10:00:00Z"
T2 = "2024-01-02T10:00:00Z"
T3 = "2024-01-03T10:00:00Z"


async def add(call, timeline, ts, desc, **kw) -> dict[str, Any]:
    return await call(
        "add_event",
        timeline_id=timeline["id"],
        timestamp=ts,
        event_type="observation",
        description=desc,
        **kw,
    )


@pytest.fixture
async def hero(call, project) -> dict[str, Any]:
    return await call(
        "create_entity",
        project_id=project["id"],
        entity_type="character",
        name="Aria",
        description="A knight",
    )


async def indexed(service, record: dict[str, Any]) -> bool:
    return await service._repo._vector.get_vector_by_id(record["id"]) is not None


async def relationships(service, record: dict[str, Any]) -> list:
    return await service._repo.get_relationships(UUID(record["id"]))


async def test_edit_and_delete_tools_registered():
    from timelines_mcp.server import mcp

    assert {
        "update_project",
        "delete_project",
        "update_timeline",
        "delete_timeline",
        "update_event",
        "delete_event",
        "remove_causality",
        "update_entity",
        "delete_entity",
        "unlink_entity_from_event",
    } <= set(await mcp.get_tools())


class TestUpdate:
    async def test_update_project(self, call, project):
        updated = await call("update_project", project_id=project["id"], name="Epic")
        assert (updated["name"], updated["description"]) == ("Epic", "A test world")
        got = await call("get_project", project_id=project["id"])
        assert got["name"] == "Epic"

    async def test_update_timeline(self, call, timeline):
        updated = await call(
            "update_timeline", timeline_id=timeline["id"], description="Canon", status="archived"
        )
        assert (updated["name"], updated["description"], updated["status"]) == (
            "Main",
            "Canon",
            "archived",
        )
        assert (await call("get_timeline", timeline_id=timeline["id"]))["status"] == "archived"

    async def test_update_event_fields_and_search(self, call, timeline, embedder):
        event = await add(call, timeline, T1, "dragon burns the village")
        updated = await call(
            "update_event",
            event_id=event["id"],
            timestamp="2024-01-02T10:00:00",  # naive -> UTC
            end_timestamp=T3,
            event_type="milestone",
            description="wizard calms the storm",
            importance_score=0.9,
        )
        assert updated["timestamp"].startswith("2024-01-02T10:00:00")
        assert updated["end_timestamp"] is not None
        assert updated["event_type"] == "milestone"
        assert updated["importance_score"] == 0.9
        assert (await call("get_event", event_id=event["id"]))["description"] == (
            "wizard calms the storm"
        )

        hits = await call("search_similar_events", query="wizard calms the storm")
        assert hits[0]["id"] == event["id"]
        assert hits[0]["score"] > 0.99

    async def test_update_event_keeps_index_when_description_is_unchanged(
        self, call, timeline, embedder
    ):
        event = await add(call, timeline, T1, "dragon burns the village")
        embeds = len(embedder.calls)
        await call("update_event", event_id=event["id"], importance_score=0.1)
        assert len(embedder.calls) == embeds

    async def test_update_event_state_changes(self, call, timeline):
        event = await add(call, timeline, T1, "winter comes", global_changes={"season": "winter"})

        untouched = await call("update_event", event_id=event["id"], importance_score=0.2)
        assert untouched["state_changes"]["global_changes"] == {"season": "winter"}

        replaced = await call(
            "update_event", event_id=event["id"], global_changes={"season": "spring"}
        )
        assert replaced["state_changes"]["global_changes"] == {"season": "spring"}

        cleared = await call("update_event", event_id=event["id"], global_changes={})
        assert cleared["state_changes"] == {"global_changes": {}, "entity_changes": {}}

    async def test_update_event_validates(self, call, timeline):
        event = await add(call, timeline, T2, "something")
        with pytest.raises(ToolError, match="end_timestamp must be after timestamp"):
            await call("update_event", event_id=event["id"], end_timestamp=T1)
        with pytest.raises(ToolError, match="between 0.0 and 1.0"):
            await call("update_event", event_id=event["id"], importance_score=2)

    async def test_update_entity_and_search(self, call, hero, embedder):
        updated = await call(
            "update_entity", entity_id=hero["id"], name="Brann", entity_type="concept"
        )
        assert (updated["name"], updated["description"], updated["entity_type"]) == (
            "Brann",
            "A knight",
            "concept",
        )
        hits = await call("search_similar_entities", query="Brann: A knight")
        assert hits[0]["id"] == hero["id"]

        embeds = len(embedder.calls)
        await call("update_entity", entity_id=hero["id"], entity_type="character")
        assert len(embedder.calls) == embeds

    async def test_update_denied_for_other_user(self, call, project, timeline, hero, user):
        event = await add(call, timeline, T1, "something")
        user.user_id = USER_B
        for tool, args in [
            ("update_project", {"project_id": project["id"]}),
            ("update_timeline", {"timeline_id": timeline["id"]}),
            ("update_event", {"event_id": event["id"]}),
            ("update_entity", {"entity_id": hero["id"]}),
            ("delete_project", {"project_id": project["id"]}),
            ("delete_timeline", {"timeline_id": timeline["id"]}),
            ("delete_event", {"event_id": event["id"]}),
            ("delete_entity", {"entity_id": hero["id"]}),
        ]:
            with pytest.raises(ToolError, match="Access denied"):
                await call(tool, **args)

    async def test_service_update_of_missing_records(self, service):
        for update in (
            service.update_project,
            service.update_timeline,
            service.update_event,
            service.update_entity,
        ):
            with pytest.raises(ValueError, match="not found"):
                await update(uuid4())

    async def test_updates_without_embedder_leave_search_alone(self, call, service, timeline, hero):
        event = await add(call, timeline, T1, "dragon burns the village")
        service._embedder = None
        await call("update_event", event_id=event["id"], description="a quiet day")
        await call("update_entity", entity_id=hero["id"], description="A rogue")
        assert (await call("get_entity", entity_id=hero["id"]))["description"] == "A rogue"


class TestDelete:
    async def test_delete_event_cleans_links_causality_and_index(
        self, call, service, timeline, hero
    ):
        first = await add(call, timeline, T1, "dragon burns the village")
        second = await add(call, timeline, T2, "villagers flee north")
        third = await add(call, timeline, T3, "king raises an army")
        await call(
            "link_entity_to_event", event_id=second["id"], entity_id=hero["id"], role="actor"
        )
        await call("establish_causality", cause_event_id=first["id"], effect_event_id=second["id"])
        await call("establish_causality", cause_event_id=second["id"], effect_event_id=third["id"])

        assert await call("delete_event", event_id=second["id"]) == {
            "id": second["id"],
            "deleted": True,
        }

        with pytest.raises(ToolError, match="not found"):
            await call("get_event", event_id=second["id"])
        assert not await indexed(service, second)
        assert await indexed(service, first)
        assert await relationships(service, first) == []
        assert await relationships(service, third) == []
        assert (
            await call("get_entity_events", entity_id=hero["id"], timeline_id=timeline["id"]) == []
        )
        hits = await call("search_similar_events", query="villagers flee north")
        assert second["id"] not in [h["id"] for h in hits]

    async def test_delete_entity_cleans_links_relationships_and_index(
        self, call, service, timeline, hero
    ):
        event = await add(call, timeline, T1, "dragon burns the village")
        await call("link_entity_to_event", event_id=event["id"], entity_id=hero["id"], role="actor")
        await service._repo.create_relationship(
            UUID(hero["id"]),
            SourceType.ENTITY,
            UUID(event["id"]),
            SourceType.EVENT,
            RelationType.REFERENTIAL,
        )

        await call("delete_entity", entity_id=hero["id"])

        with pytest.raises(ToolError, match="not found"):
            await call("get_entity", entity_id=hero["id"])
        assert not await indexed(service, hero)
        assert await call("get_event_entities", event_id=event["id"]) == []
        assert await relationships(service, event) == []
        assert await call("search_similar_entities", query="Aria: A knight") == []

    async def test_delete_timeline_removes_forks_and_keeps_entities(
        self, call, service, project, timeline, hero
    ):
        other = await call("create_timeline", project_id=project["id"], name="Other")
        kept = await add(call, other, T1, "a quiet day elsewhere")
        first = await add(call, timeline, T1, "dragon burns the village")
        second = await add(call, timeline, T2, "villagers flee north")
        await call("establish_causality", cause_event_id=first["id"], effect_event_id=kept["id"])
        fork = await call(
            "fork_timeline", timeline_id=timeline["id"], branch_name="What if", from_timestamp=T2
        )
        fork_events = await call("query_events", timeline_id=fork["id"])

        await call("delete_timeline", timeline_id=timeline["id"])

        listed = await call("list_timelines", project_id=project["id"])
        assert [t["id"] for t in listed] == [other["id"]]
        for event in [first, second, *fork_events]:
            assert not await indexed(service, event)
        assert await indexed(service, kept)
        assert await relationships(service, kept) == []
        assert (await call("get_entity", entity_id=hero["id"]))["name"] == "Aria"

    async def test_delete_project_removes_everything(self, call, service, project, timeline, hero):
        event = await add(call, timeline, T1, "dragon burns the village")
        fork = await call(
            "fork_timeline", timeline_id=timeline["id"], branch_name="What if", from_timestamp=T1
        )
        (copy,) = await call("query_events", timeline_id=fork["id"])
        other_project = await call("create_project", name="Other")

        await call("delete_project", project_id=project["id"])

        assert [p["id"] for p in await call("list_projects")] == [other_project["id"]]
        for record in (event, copy, hero):
            assert not await indexed(service, record)
        assert await service.get_timeline(UUID(fork["id"])) is None
        assert await service.get_event(UUID(event["id"])) is None
        assert await service.get_entity(UUID(hero["id"])) is None

    async def test_delete_without_vector_store(self, sqlite_adapter):
        svc = TimelineService(TimelineRepository(sqlite_adapter))
        project = await svc.create_project(uuid4(), "Saga")
        await svc.delete_project(project.id)
        assert await svc.get_project(project.id) is None


class TestUnlink:
    async def test_unlink_one_role_then_all(self, call, timeline, hero):
        event = await add(call, timeline, T1, "something")
        for role in ("actor", "observer", "target"):
            await call(
                "link_entity_to_event", event_id=event["id"], entity_id=hero["id"], role=role
            )

        result = await call(
            "unlink_entity_from_event", event_id=event["id"], entity_id=hero["id"], role=" Actor "
        )
        assert result["role"] == "actor"
        roles = {link["role"] for link in await call("get_event_entities", event_id=event["id"])}
        assert roles == {"observer", "target"}

        result = await call("unlink_entity_from_event", event_id=event["id"], entity_id=hero["id"])
        assert result["role"] is None
        assert await call("get_event_entities", event_id=event["id"]) == []

    async def test_remove_causality(self, call, timeline):
        first = await add(call, timeline, T1, "cause")
        second = await add(call, timeline, T2, "effect")
        await call("establish_causality", cause_event_id=first["id"], effect_event_id=second["id"])

        result = await call(
            "remove_causality", cause_event_id=first["id"], effect_event_id=second["id"]
        )
        assert result["removed"] == 1
        paths = await call("trace_causal_chain", event_id=first["id"])
        assert [[e["id"] for e in path] for path in paths] == [[first["id"]]]

        with pytest.raises(ToolError, match="No causal link"):
            await call("remove_causality", cause_event_id=first["id"], effect_event_id=second["id"])

"""
End-to-end tests for the MCP tools, called through a FastMCP client.
"""

from typing import Any

import pytest
from fastmcp.exceptions import ToolError

from timelines_mcp import dependencies
from timelines_mcp.tools import _common

from .conftest import USER_B

T1 = "2024-01-01T10:00:00Z"
T2 = "2024-01-02T10:00:00Z"
T3 = "2024-01-03T10:00:00Z"
T4 = "2024-01-04T10:00:00Z"


async def add(call, timeline, ts, desc, event_type="observation", **kw) -> dict[str, Any]:
    return await call(
        "add_event",
        timeline_id=timeline["id"],
        timestamp=ts,
        event_type=event_type,
        description=desc,
        **kw,
    )


# ==========================================
# Registration
# ==========================================


async def test_all_tools_registered():
    from timelines_mcp.server import mcp

    names = set(await mcp.get_tools())
    expected = {
        "create_project",
        "list_projects",
        "get_project",
        "create_timeline",
        "get_timeline",
        "list_timelines",
        "get_timeline_tree",
        "fork_timeline",
        "add_event",
        "get_event",
        "query_events",
        "get_recent_events",
        "establish_causality",
        "trace_causal_chain",
        "create_entity",
        "get_entity",
        "list_entities",
        "link_entity_to_event",
        "get_event_entities",
        "get_entity_events",
        "get_events_at_location",
        "get_character_interactions",
        "reconstruct_state",
        "save_checkpoint",
        "search_similar_events",
        "search_similar_entities",
    }
    assert expected <= names


# ==========================================
# Projects
# ==========================================


class TestProjects:
    async def test_create_list_get(self, call, project):
        assert project["name"] == "Saga"
        listed = await call("list_projects")
        assert [p["id"] for p in listed] == [project["id"]]
        got = await call("get_project", project_id=project["id"])
        assert got["description"] == "A test world"

    async def test_not_found_and_invalid_id(self, call):
        with pytest.raises(ToolError, match="not found"):
            await call("get_project", project_id="00000000-0000-0000-0000-000000000099")
        with pytest.raises(ToolError, match="not a valid UUID"):
            await call("get_project", project_id="nope")

    async def test_other_user_denied(self, call, project, user):
        user.user_id = USER_B
        with pytest.raises(ToolError, match="Access denied"):
            await call("get_project", project_id=project["id"])
        assert await call("list_projects") == []


# ==========================================
# Timelines and forks
# ==========================================


class TestTimelines:
    async def test_create_get_list(self, call, project, timeline):
        assert timeline["project_id"] == project["id"]
        assert timeline["status"] == "canonical"
        assert (await call("get_timeline", timeline_id=timeline["id"]))["name"] == "Main"
        listed = await call("list_timelines", project_id=project["id"])
        assert [t["id"] for t in listed] == [timeline["id"]]

    async def test_child_timeline_and_filter(self, call, project, timeline):
        child = await call(
            "create_timeline",
            project_id=project["id"],
            name="Child",
            parent_timeline_id=timeline["id"],
        )
        assert child["parent_timeline_id"] == timeline["id"]
        children = await call(
            "list_timelines", project_id=project["id"], parent_timeline_id=timeline["id"]
        )
        assert [t["id"] for t in children] == [child["id"]]

    async def test_parent_must_be_same_project(self, call, project, timeline):
        other = await call("create_project", name="Other")
        with pytest.raises(ToolError, match="same project"):
            await call(
                "create_timeline",
                project_id=other["id"],
                name="X",
                parent_timeline_id=timeline["id"],
            )

    async def test_fork_copies_events_up_to_point(self, call, timeline):
        await add(call, timeline, T1, "first")
        await add(call, timeline, T2, "second")
        await add(call, timeline, T3, "third")
        fork = await call(
            "fork_timeline",
            timeline_id=timeline["id"],
            branch_name="What if",
            from_timestamp="2024-01-02T10:00:00",  # naive -> UTC
        )
        assert fork["parent_timeline_id"] == timeline["id"]
        assert fork["status"] == "hypothetical"
        events = await call("query_events", timeline_id=fork["id"])
        assert [e["description"] for e in events] == ["first", "second"]

        tree = await call("get_timeline_tree", timeline_id=timeline["id"])
        assert {t["id"] for t in tree} == {timeline["id"], fork["id"]}

    async def test_fork_keeps_entities_causality_and_search(self, call, project, timeline):
        hero = await call(
            "create_entity",
            project_id=project["id"],
            entity_type="character",
            name="Aria",
            description="A knight",
        )
        first = await add(call, timeline, T1, "dragon burns the village")
        second = await add(call, timeline, T2, "villagers flee north")
        third = await add(call, timeline, T3, "king raises an army")
        await call(
            "link_entity_to_event", event_id=first["id"], entity_id=hero["id"], role="witness"
        )
        await call("establish_causality", cause_event_id=first["id"], effect_event_id=second["id"])
        await call("establish_causality", cause_event_id=second["id"], effect_event_id=third["id"])

        fork = await call(
            "fork_timeline", timeline_id=timeline["id"], branch_name="What if", from_timestamp=T2
        )
        copies = await call("query_events", timeline_id=fork["id"])
        assert [e["description"] for e in copies] == [first["description"], second["description"]]
        assert {e["id"] for e in copies}.isdisjoint({first["id"], second["id"]})

        # Entity links follow the copied events
        linked = await call("get_event_entities", event_id=copies[0]["id"])
        assert [(link["entity"]["id"], link["role"]) for link in linked] == [
            (hero["id"], "witness")
        ]
        in_fork = await call("get_entity_events", entity_id=hero["id"], timeline_id=fork["id"])
        assert [e["id"] for e in in_fork] == [copies[0]["id"]]

        # The causal chain is rebuilt between the copies and stops at the fork point
        paths = await call("trace_causal_chain", event_id=copies[0]["id"])
        assert [[e["id"] for e in path] for path in paths] == [[c["id"] for c in copies]]

        # Copies are searchable inside the fork
        hits = await call(
            "search_similar_events", query="dragon burns the village", timeline_ids=[fork["id"]]
        )
        assert hits[0]["id"] == copies[0]["id"]

        # The source timeline is untouched
        paths = await call("trace_causal_chain", event_id=first["id"])
        assert [[e["id"] for e in path] for path in paths] == [
            [first["id"], second["id"], third["id"]]
        ]

    async def test_timeline_not_found_and_denied(self, call, timeline, user):
        with pytest.raises(ToolError, match="Timeline .* not found"):
            await call("get_timeline", timeline_id="00000000-0000-0000-0000-000000000099")
        user.user_id = USER_B
        with pytest.raises(ToolError, match="Access denied"):
            await call("get_timeline", timeline_id=timeline["id"])
        with pytest.raises(ToolError, match="Access denied"):
            await call(
                "fork_timeline", timeline_id=timeline["id"], branch_name="x", from_timestamp=T1
            )


# ==========================================
# Events and causality
# ==========================================


class TestEvents:
    async def test_add_and_get(self, call, timeline):
        ev = await add(
            call,
            timeline,
            T1,
            "The battle",
            event_type="interaction",
            importance_score=0.9,
            end_timestamp=T2,
        )
        assert ev["event_type"] == "interaction"
        assert ev["importance_score"] == 0.9
        assert ev["end_timestamp"].startswith("2024-01-02")
        got = await call("get_event", event_id=ev["id"])
        assert got["description"] == "The battle"
        assert got["entities"] == []

    async def test_invalid_event_type_and_importance(self, call, timeline):
        with pytest.raises(ToolError):
            await add(call, timeline, T1, "x", event_type="not-a-type")
        with pytest.raises(ToolError, match="between 0.0 and 1.0"):
            await add(call, timeline, T1, "x", importance_score=2)

    async def test_query_filters(self, call, timeline):
        await add(call, timeline, T1, "a", importance_score=0.2)
        await add(call, timeline, T2, "b", event_type="milestone", importance_score=0.8)
        await add(call, timeline, T3, "c", importance_score=0.9)

        between = await call("query_events", timeline_id=timeline["id"], start=T2, end=T3)
        assert [e["description"] for e in between] == ["b", "c"]
        typed = await call("query_events", timeline_id=timeline["id"], event_types=["milestone"])
        assert [e["description"] for e in typed] == ["b"]
        important = await call("query_events", timeline_id=timeline["id"], min_importance=0.85)
        assert [e["description"] for e in important] == ["c"]
        limited = await call("query_events", timeline_id=timeline["id"], limit=1)
        assert len(limited) == 1

        recent = await call("get_recent_events", timeline_id=timeline["id"], before=T3, limit=10)
        assert {e["description"] for e in recent} <= {"a", "b", "c"}
        assert "a" in {e["description"] for e in recent}

    async def test_event_not_found(self, call):
        with pytest.raises(ToolError, match="Event .* not found"):
            await call("get_event", event_id="00000000-0000-0000-0000-000000000099")

    async def test_causality_forward_and_backward(self, call, timeline):
        a = await add(call, timeline, T1, "spark")
        b = await add(call, timeline, T2, "fire")
        c = await add(call, timeline, T3, "ruin")
        rel = await call("establish_causality", cause_event_id=a["id"], effect_event_id=b["id"])
        assert rel["relation_type"] == "causal"
        assert rel["strength"] == 1.0
        await call(
            "establish_causality", cause_event_id=b["id"], effect_event_id=c["id"], strength=0.5
        )

        fwd = await call("trace_causal_chain", event_id=a["id"])
        assert [[e["description"] for e in p] for p in fwd] == [["spark", "fire", "ruin"]]
        back = await call("trace_causal_chain", event_id=c["id"], direction="backward")
        assert [[e["description"] for e in p] for p in back] == [["ruin", "fire", "spark"]]

    async def test_causality_validation(self, call, project, timeline):
        a = await add(call, timeline, T1, "a")
        with pytest.raises(ToolError, match="cannot cause itself"):
            await call("establish_causality", cause_event_id=a["id"], effect_event_id=a["id"])
        other_project = await call("create_project", name="Other")
        other_tl = await call("create_timeline", project_id=other_project["id"], name="O")
        b = await add(call, other_tl, T1, "b")
        with pytest.raises(ToolError, match="same project"):
            await call("establish_causality", cause_event_id=a["id"], effect_event_id=b["id"])
        with pytest.raises(ToolError):
            await call("trace_causal_chain", event_id=a["id"], direction="sideways")

    async def test_other_user_cannot_add_events(self, call, timeline, user):
        user.user_id = USER_B
        with pytest.raises(ToolError, match="Access denied"):
            await add(call, timeline, T1, "intrusion")


# ==========================================
# Entities and links
# ==========================================


class TestEntities:
    async def test_create_get_list(self, call, project):
        hero = await call(
            "create_entity",
            project_id=project["id"],
            entity_type="character",
            name="Aria",
            description="A wandering bard",
        )
        await call(
            "create_entity",
            project_id=project["id"],
            entity_type="place",
            name="Harbor",
            description="Busy port",
        )
        assert (await call("get_entity", entity_id=hero["id"]))["name"] == "Aria"
        everyone = await call("list_entities", project_id=project["id"])
        assert len(everyone) == 2
        chars = await call("list_entities", project_id=project["id"], entity_type="character")
        assert [e["name"] for e in chars] == ["Aria"]

    async def test_entity_not_found_and_denied(self, call, project, user):
        with pytest.raises(ToolError, match="Entity .* not found"):
            await call("get_entity", entity_id="00000000-0000-0000-0000-000000000099")
        ent = await call(
            "create_entity",
            project_id=project["id"],
            entity_type="object",
            name="Key",
            description="Brass key",
        )
        user.user_id = USER_B
        with pytest.raises(ToolError, match="Access denied"):
            await call("get_entity", entity_id=ent["id"])

    async def test_links_and_queries(self, call, project, timeline):
        pid = project["id"]
        aria = await call(
            "create_entity",
            project_id=pid,
            entity_type="character",
            name="Aria",
            description="Bard",
        )
        bren = await call(
            "create_entity",
            project_id=pid,
            entity_type="character",
            name="Bren",
            description="Smith",
        )
        harbor = await call(
            "create_entity", project_id=pid, entity_type="place", name="Harbor", description="Port"
        )

        meet = await add(call, timeline, T1, "Aria meets Bren", event_type="interaction")
        solo = await add(call, timeline, T2, "Aria sings alone")

        link = await call(
            "link_entity_to_event", event_id=meet["id"], entity_id=aria["id"], role=" Actor "
        )
        assert link["role"] == "actor"
        await call("link_entity_to_event", event_id=meet["id"], entity_id=bren["id"], role="actor")
        await call(
            "link_entity_to_event", event_id=meet["id"], entity_id=harbor["id"], role="location"
        )
        await call("link_entity_to_event", event_id=solo["id"], entity_id=aria["id"], role="actor")

        linked = await call("get_event_entities", event_id=meet["id"])
        assert {(lk["entity"]["name"], lk["role"]) for lk in linked} == {
            ("Aria", "actor"),
            ("Bren", "actor"),
            ("Harbor", "location"),
        }
        full = await call("get_event", event_id=meet["id"])
        assert len(full["entities"]) == 3

        aria_events = await call(
            "get_entity_events", entity_id=aria["id"], timeline_id=timeline["id"]
        )
        assert {e["description"] for e in aria_events} == {"Aria meets Bren", "Aria sings alone"}

        at_harbor = await call(
            "get_events_at_location", location_id=harbor["id"], timeline_id=timeline["id"]
        )
        assert [e["description"] for e in at_harbor] == ["Aria meets Bren"]

        together = await call(
            "get_character_interactions",
            character_ids=[aria["id"], bren["id"]],
            timeline_id=timeline["id"],
        )
        assert [e["description"] for e in together] == ["Aria meets Bren"]

    async def test_link_validation(self, call, project, timeline):
        ev = await add(call, timeline, T1, "e")
        ent = await call(
            "create_entity",
            project_id=project["id"],
            entity_type="concept",
            name="Hope",
            description="An idea",
        )
        with pytest.raises(ToolError, match="role must not be empty"):
            await call("link_entity_to_event", event_id=ev["id"], entity_id=ent["id"], role="  ")
        other = await call("create_project", name="Other")
        foreign = await call(
            "create_entity",
            project_id=other["id"],
            entity_type="concept",
            name="Fear",
            description="Another idea",
        )
        with pytest.raises(ToolError, match="same project"):
            await call(
                "link_entity_to_event", event_id=ev["id"], entity_id=foreign["id"], role="subject"
            )
        with pytest.raises(ToolError, match="at least two"):
            await call(
                "get_character_interactions", character_ids=[ent["id"]], timeline_id=timeline["id"]
            )


# ==========================================
# State reconstruction and checkpoints
# ==========================================


class TestState:
    async def test_reconstruct_replays_changes(self, call, project, timeline):
        aria = await call(
            "create_entity",
            project_id=project["id"],
            entity_type="character",
            name="Aria",
            description="Bard",
        )
        bren = await call(
            "create_entity",
            project_id=project["id"],
            entity_type="character",
            name="Bren",
            description="Smith",
        )
        await add(
            call,
            timeline,
            T1,
            "Winter comes",
            global_changes={"season": "winter"},
            entity_changes={
                aria["id"]: {"location": "Harbor", "gold": 10, "alive": True},
                bren["id"]: {"location": "Forge"},
            },
        )
        await add(
            call,
            timeline,
            T3,
            "Aria travels",
            entity_changes={aria["id"]: {"location": "Capital", "gold": 2.5}},
        )

        early = await call("reconstruct_state", timeline_id=timeline["id"], timestamp=T2)
        assert early["global_properties"] == {"season": "winter"}
        assert early["entity_states"][aria["id"]] == {
            "location": "Harbor",
            "gold": 10,
            "alive": True,
        }

        late = await call(
            "reconstruct_state", timeline_id=timeline["id"], timestamp=T4, entity_ids=[aria["id"]]
        )
        assert late["entity_states"] == {
            aria["id"]: {"location": "Capital", "gold": 2.5, "alive": True}
        }

    async def test_checkpoint_then_reconstruct(self, call, timeline):
        await add(call, timeline, T1, "a", global_changes={"weather": "rain"})
        saved = await call("save_checkpoint", timeline_id=timeline["id"], timestamp=T2)
        assert saved["saved"] is True
        await add(call, timeline, T3, "b", global_changes={"weather": "sun"})
        state = await call("reconstruct_state", timeline_id=timeline["id"], timestamp=T4)
        assert state["global_properties"] == {"weather": "sun"}

    async def test_event_returns_state_changes(self, call, timeline):
        ev = await add(call, timeline, T1, "x", global_changes={"flag": False})
        assert ev["state_changes"]["global_changes"] == {"flag": False}

    async def test_invalid_entity_key(self, call, timeline):
        with pytest.raises(ToolError, match="not a valid UUID"):
            await add(call, timeline, T1, "x", entity_changes={"bad": {"a": 1}})


class TestSummary:
    async def test_summary(self, call, timeline, user):
        empty = await call("get_timeline_summary", timeline_id=timeline["id"])
        assert empty["event_count"] == 0
        assert empty["first_event"] is None
        assert empty["recent_events"] == []

        await add(call, timeline, T1, "first", importance_score=0.9)
        await add(call, timeline, T2, "second")
        await add(call, timeline, T3, "third", importance_score=0.8)
        await add(call, timeline, T4, "fourth")

        summary = await call(
            "get_timeline_summary", timeline_id=timeline["id"], at_time=T3, recent_limit=2
        )
        assert summary["event_count"] == 3
        assert summary["first_event"].startswith("2024-01-01")
        assert summary["last_event"].startswith("2024-01-03")
        assert [e["description"] for e in summary["recent_events"]] == ["second", "third"]
        assert [e["description"] for e in summary["important_events"]] == ["first", "third"]

        user.user_id = USER_B
        with pytest.raises(ToolError, match="Access denied"):
            await call("get_timeline_summary", timeline_id=timeline["id"])


# ==========================================
# Semantic search
# ==========================================


class TestSearch:
    async def test_search_events_ranks_and_filters(self, call, project, timeline, user):
        other_tl = await call("create_timeline", project_id=project["id"], name="Other")
        await add(call, timeline, T1, "dragon attack")
        await add(call, timeline, T2, "quiet market")
        await add(call, other_tl, T1, "dragon sighting")

        hits = await call("search_similar_events", query="dragon", limit=2)
        assert {h["description"] for h in hits} == {"dragon attack", "dragon sighting"}
        assert "score" in hits[0]

        scoped = await call("search_similar_events", query="dragon", timeline_ids=[other_tl["id"]])
        assert [h["description"] for h in scoped] == ["dragon sighting"]

        # A different user's project shares the vector index but must not see these events
        user.user_id = USER_B
        assert await call("search_similar_events", query="dragon") == []

    async def test_search_events_rejects_foreign_timeline(self, call, timeline, user):
        user.user_id = USER_B
        with pytest.raises(ToolError, match="Access denied"):
            await call("search_similar_events", query="x", timeline_ids=[timeline["id"]])

    async def test_search_events_stops_at_limit(self, call, timeline):
        for i in range(3):
            await add(call, timeline, T1, f"dragon {i}")
        assert len(await call("search_similar_events", query="dragon", limit=1)) == 1

    async def test_search_entities_ranks_and_filters(self, call, project, user):
        other = await call("create_project", name="Other")
        await call(
            "create_entity",
            project_id=project["id"],
            entity_type="character",
            name="Gandalf",
            description="old wizard",
        )
        await call(
            "create_entity",
            project_id=project["id"],
            entity_type="place",
            name="Shire",
            description="green hills",
        )
        await call(
            "create_entity",
            project_id=other["id"],
            entity_type="character",
            name="Saruman",
            description="old wizard",
        )

        hits = await call("search_similar_entities", query="old wizard", limit=2)
        assert {h["name"] for h in hits} == {"Gandalf", "Saruman"}
        assert "score" in hits[0]

        scoped = await call("search_similar_entities", query="old wizard", project_id=other["id"])
        assert [h["name"] for h in scoped] == ["Saruman"]

        user.user_id = USER_B
        assert await call("search_similar_entities", query="old wizard") == []

    @pytest.mark.parametrize("tool", ["search_similar_events", "search_similar_entities"])
    async def test_empty_query_rejected(self, call, tool):
        with pytest.raises(ToolError, match="must not be empty"):
            await call(tool, query="  ")


# ==========================================
# Helpers not reachable through the tool schema
# ==========================================


class TestHelpers:
    def test_to_utc_converts_aware(self):
        from datetime import datetime, timedelta, timezone

        aware = datetime(2024, 1, 1, 12, tzinfo=timezone(timedelta(hours=2)))
        assert _common.to_utc(aware).hour == 10
        assert _common.to_utc(None) is None

    def test_property_to_json_datetime(self):
        from datetime import UTC, datetime

        from timelines_mcp.domain.models import EntityProperty, PropertyValue

        when = datetime(2024, 1, 1, tzinfo=UTC)
        prop = EntityProperty(key="k", value=PropertyValue(datetime_val=when))
        assert _common.property_to_json(prop) == when.isoformat()

    def test_build_state_delta_empty(self):
        assert _common.build_state_delta(None, {}) is None

    async def test_get_service_singleton(self, monkeypatch, tmp_path):
        from timelines_mcp.settings.config import DatabaseConfig

        monkeypatch.setattr(dependencies, "_service", None)
        monkeypatch.setattr(dependencies, "_config", None)
        monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "t.db"))
        monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
        cfg = dependencies.get_config()
        assert isinstance(cfg, DatabaseConfig)
        svc = await dependencies.get_service()
        assert await dependencies.get_service() is svc
        await svc.close()


# ==========================================
# Pagination
# ==========================================


class TestPagination:
    async def test_pages_of_events(self, call, timeline):
        for day in range(1, 6):
            await add(call, timeline, f"2024-01-0{day}T10:00:00Z", f"event {day}")

        async def page(**kw) -> list[str]:
            events = await call("query_events", timeline_id=timeline["id"], **kw)
            return [e["description"] for e in events]

        assert len(await page()) == 5
        assert await page(limit=2) == ["event 1", "event 2"]
        assert await page(limit=2, offset=2) == ["event 3", "event 4"]
        assert await page(limit=2, offset=4) == ["event 5"]
        assert await page(limit=2, offset=6) == []

        recent = await call("get_recent_events", timeline_id=timeline["id"], before=T4, limit=2)
        assert [e["description"] for e in recent] == ["event 3", "event 2"]

    async def test_pages_of_projects_timelines_and_entities(self, call, project, timeline):
        await call("create_project", name="Second")
        await call("create_timeline", project_id=project["id"], name="Second")
        for name in ("Ana", "Bo"):
            await call(
                "create_entity",
                project_id=project["id"],
                entity_type="character",
                name=name,
                description="someone",
            )

        assert len(await call("list_projects", limit=1)) == 1
        assert len(await call("list_projects", limit=1, offset=1)) == 1
        assert await call("list_projects", offset=2) == []
        assert len(await call("list_timelines", project_id=project["id"], limit=1)) == 1
        assert len(await call("list_entities", project_id=project["id"], limit=1, offset=1)) == 1

    async def test_pages_of_entity_events(self, call, project, timeline):
        place = await call(
            "create_entity",
            project_id=project["id"],
            entity_type="place",
            name="Harbor",
            description="A port",
        )
        hero = await call(
            "create_entity",
            project_id=project["id"],
            entity_type="character",
            name="Ana",
            description="someone",
        )
        for ts in (T1, T2):
            event = await add(call, timeline, ts, "at the harbor")
            for entity, role in ((place, "location"), (hero, "actor")):
                await call(
                    "link_entity_to_event", event_id=event["id"], entity_id=entity["id"], role=role
                )

        scope = {"timeline_id": timeline["id"], "limit": 1, "offset": 1}
        for tool, args in (
            ("get_entity_events", {"entity_id": hero["id"]}),
            ("get_events_at_location", {"location_id": place["id"]}),
            ("get_character_interactions", {"character_ids": [hero["id"], place["id"]]}),
        ):
            events = await call(tool, **args, **scope)
            assert [e["timestamp"][:10] for e in events] == ["2024-01-02"], tool

    async def test_invalid_page(self, call, project):
        with pytest.raises(ToolError, match="limit must be between 1 and 500"):
            await call("list_projects", limit=0)
        with pytest.raises(ToolError, match="limit must be between 1 and 500"):
            await call("list_projects", limit=501)
        with pytest.raises(ToolError, match="offset must be 0 or more"):
            await call("list_projects", offset=-1)

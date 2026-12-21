"""Tests for Chroma where-clause building (list values and multiple keys)"""

from timelines_mcp.core.adapters.chroma import ChromaAdapter


def test_build_where_none():
    assert ChromaAdapter._build_where(None) is None
    assert ChromaAdapter._build_where({}) is None


def test_build_where_single_key():
    assert ChromaAdapter._build_where({"type": "event"}) == {"type": "event"}


def test_build_where_list_value():
    assert ChromaAdapter._build_where({"timeline_id": ["a", "b"]}) == {
        "timeline_id": {"$in": ["a", "b"]}
    }


def test_build_where_multiple_keys():
    assert ChromaAdapter._build_where({"type": "event", "count": 3}) == {
        "$and": [{"type": "event"}, {"count": "3"}]
    }


async def test_search_with_and_and_in(chroma_adapter):
    await chroma_adapter.insert_vector("e1", [1.0, 0.0, 0.0], {"type": "event", "t": "a"})
    await chroma_adapter.insert_vector("e2", [1.0, 0.1, 0.0], {"type": "event", "t": "b"})
    await chroma_adapter.insert_vector("e3", [1.0, 0.0, 0.1], {"type": "event", "t": "c"})
    await chroma_adapter.insert_vector("n1", [1.0, 0.0, 0.0], {"type": "entity", "t": "a"})

    results = await chroma_adapter.search_vectors(
        [1.0, 0.0, 0.0], limit=10, metadata_filter={"type": "event", "t": ["a", "b"]}
    )

    assert sorted(i for i, _ in results) == ["e1", "e2"]

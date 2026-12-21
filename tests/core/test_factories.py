"""
Tests for adapter factory functions
"""

from unittest.mock import AsyncMock

import pytest

from timelines_mcp.core import factories
from timelines_mcp.core.adapters.chroma import ChromaAdapter
from timelines_mcp.core.adapters.sqlite import SQLiteAdapter
from timelines_mcp.settings.config import DatabaseConfig, StorageAdapter, VectorAdapter


class TestGetStorageAdapter:
    def test_sqlite(self, tmp_path):
        db_path = tmp_path / "t.db"
        adapter = factories.get_storage_adapter(DatabaseConfig(sqlite_path=db_path))

        assert isinstance(adapter, SQLiteAdapter)
        assert str(adapter.db_path) == str(db_path)

    def test_defaults_to_global_config(self, monkeypatch, tmp_path):
        monkeypatch.setattr(
            factories, "default_config", DatabaseConfig(sqlite_path=tmp_path / "d.db")
        )

        assert isinstance(factories.get_storage_adapter(), SQLiteAdapter)

    def test_postgres_not_implemented(self):
        cfg = DatabaseConfig(storage_adapter=StorageAdapter.POSTGRES)

        with pytest.raises(NotImplementedError, match="PostgreSQL"):
            factories.get_storage_adapter(cfg)

    def test_unknown_adapter(self):
        cfg = DatabaseConfig(storage_adapter="mongodb")  # type: ignore[arg-type]

        with pytest.raises(ValueError, match="Unknown storage adapter"):
            factories.get_storage_adapter(cfg)


class TestGetVectorAdapter:
    def test_chroma(self, tmp_path):
        persist = tmp_path / "chroma"
        adapter = factories.get_vector_adapter(DatabaseConfig(chroma_persist_dir=persist))

        assert isinstance(adapter, ChromaAdapter)
        assert adapter.persist_directory == str(persist)

    def test_defaults_to_global_config(self, monkeypatch, tmp_path):
        monkeypatch.setattr(
            factories, "default_config", DatabaseConfig(chroma_persist_dir=tmp_path / "c")
        )

        assert isinstance(factories.get_vector_adapter(), ChromaAdapter)

    def test_qdrant_not_implemented(self):
        cfg = DatabaseConfig(vector_adapter=VectorAdapter.QDRANT)

        with pytest.raises(NotImplementedError, match="Qdrant"):
            factories.get_vector_adapter(cfg)

    def test_unknown_adapter(self):
        cfg = DatabaseConfig(vector_adapter="pinecone")  # type: ignore[arg-type]

        with pytest.raises(ValueError, match="Unknown vector adapter"):
            factories.get_vector_adapter(cfg)


class TestLifecycleHelpers:
    @pytest.mark.parametrize(
        ("helper", "method"),
        [
            (factories.initialize_storage, "initialize"),
            (factories.initialize_vector, "initialize"),
            (factories.close_storage, "close"),
            (factories.close_vector, "close"),
        ],
    )
    async def test_delegates_to_adapter(self, helper, method):
        adapter = AsyncMock()

        await helper(adapter)

        getattr(adapter, method).assert_awaited_once_with()

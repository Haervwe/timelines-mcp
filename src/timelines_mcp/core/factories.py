"""
Factory Functions - Instantiate adapters based on configuration

Clear, simple names. No abbreviations.
"""

from ..domain.protocols import EmbeddingProvider, StorageAdapter, VectorAdapter
from ..settings.config import (
    DatabaseConfig,
)
from ..settings.config import (
    EmbeddingProvider as EmbeddingProviderEnum,
)
from ..settings.config import (
    StorageAdapter as StorageAdapterEnum,
)
from ..settings.config import (
    VectorAdapter as VectorAdapterEnum,
)
from ..settings.config import (
    config as default_config,
)


def get_storage_adapter(config: DatabaseConfig | None = None) -> StorageAdapter:
    """Factory for storage adapter based on config

    Returns:
        StorageAdapter implementation (SQLite or Postgres)
    """
    cfg = config or default_config

    if cfg.storage_adapter == StorageAdapterEnum.SQLITE:
        from .adapters.sqlite import SQLiteAdapter

        return SQLiteAdapter(db_path=cfg.sqlite_path)

    elif cfg.storage_adapter == StorageAdapterEnum.POSTGRES:
        # TODO: Implement PostgresAdapter when ready for production
        raise NotImplementedError(
            "PostgreSQL adapter not yet implemented. Set STORAGE_ADAPTER=sqlite in .env for now."
        )

    else:
        raise ValueError(f"Unknown storage adapter: {cfg.storage_adapter}")


def get_vector_adapter(config: DatabaseConfig | None = None) -> VectorAdapter:
    """Factory for vector adapter based on config

    Returns:
        VectorAdapter implementation (Chroma or Qdrant)
    """
    cfg = config or default_config

    if cfg.vector_adapter == VectorAdapterEnum.CHROMA:
        from .adapters.chroma import ChromaAdapter

        return ChromaAdapter(persist_directory=str(cfg.chroma_persist_dir))

    elif cfg.vector_adapter == VectorAdapterEnum.QDRANT:
        # TODO: Implement QdrantAdapter when ready for production
        raise NotImplementedError(
            "Qdrant adapter not yet implemented. Set VECTOR_ADAPTER=chroma in .env for now."
        )

    else:
        raise ValueError(f"Unknown vector adapter: {cfg.vector_adapter}")


def get_embedding_provider(config: DatabaseConfig | None = None) -> EmbeddingProvider | None:
    """Factory for embedding provider based on config

    Returns:
        EmbeddingProvider implementation, or None when EMBEDDING_PROVIDER=none
    """
    cfg = config or default_config

    if cfg.embedding_provider == EmbeddingProviderEnum.LOCAL:
        from .embeddings import LocalEmbeddingProvider

        return LocalEmbeddingProvider()

    elif cfg.embedding_provider == EmbeddingProviderEnum.OPENAI:
        if not cfg.embedding_model:
            raise ValueError("EMBEDDING_MODEL must be set when EMBEDDING_PROVIDER=openai")
        from .embeddings import OpenAICompatibleEmbeddingProvider

        return OpenAICompatibleEmbeddingProvider(
            base_url=cfg.embedding_base_url,
            model=cfg.embedding_model,
            api_key=cfg.embedding_api_key,
        )

    elif cfg.embedding_provider == EmbeddingProviderEnum.NONE:
        return None

    else:
        raise ValueError(f"Unknown embedding provider: {cfg.embedding_provider}")


async def initialize_storage(storage: StorageAdapter) -> None:
    """Initialize storage adapter (creates schema/connections)"""
    await storage.initialize()


async def initialize_vector(vector: VectorAdapter) -> None:
    """Initialize vector adapter (creates collections/indexes)"""
    await vector.initialize()


async def close_storage(storage: StorageAdapter) -> None:
    """Cleanup storage adapter"""
    await storage.close()


async def close_vector(vector: VectorAdapter) -> None:
    """Cleanup vector adapter"""
    await vector.close()

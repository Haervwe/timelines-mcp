"""
Configuration - Load settings from environment
"""

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from dotenv import load_dotenv
from platformdirs import user_data_path

# Load .env file if present
load_dotenv()


def default_data_dir() -> Path:
    """Where data lives unless SQLITE_PATH / CHROMA_PERSIST_DIR say otherwise.

    TIMELINES_DATA_DIR if set, else the per-user data directory of the platform
    (e.g. ~/.local/share/timelines-mcp on Linux). It does not depend on the
    working directory, which MCP clients choose and which differs between them.
    """
    override = os.getenv("TIMELINES_DATA_DIR")
    if override:
        return Path(override).expanduser()
    return user_data_path("timelines-mcp", appauthor=False)


def _default_sqlite_path() -> Path:
    return default_data_dir() / "timelines.db"


def _default_chroma_dir() -> Path:
    return default_data_dir() / "chroma_db"


def _path_from_env(name: str, default: Path) -> Path:
    value = os.getenv(name)
    return Path(value).expanduser() if value else default


class StorageAdapter(str, Enum):
    """Storage backend options"""

    SQLITE = "sqlite"


class VectorAdapter(str, Enum):
    """Vector backend options"""

    CHROMA = "chroma"


class EmbeddingProvider(str, Enum):
    """Who turns text into vectors for semantic search"""

    LOCAL = "local"  # Chroma's bundled all-MiniLM-L6-v2 (ONNX, CPU)
    OPENAI = "openai"  # Any OpenAI-compatible /embeddings endpoint
    NONE = "none"  # Semantic search disabled


@dataclass
class DatabaseConfig:
    """Database configuration"""

    # Storage backend
    storage_adapter: StorageAdapter = StorageAdapter.SQLITE

    # SQLite settings
    sqlite_path: Path = field(default_factory=_default_sqlite_path)

    # Vector backend
    vector_adapter: VectorAdapter = VectorAdapter.CHROMA

    # Chroma settings
    chroma_persist_dir: Path = field(default_factory=_default_chroma_dir)
    chroma_embedding_model: str = "all-MiniLM-L6-v2"

    # Embeddings
    embedding_provider: EmbeddingProvider = EmbeddingProvider.LOCAL
    embedding_base_url: str = "http://localhost:8080/v1"
    embedding_model: str = ""
    embedding_api_key: str = ""

    @classmethod
    def from_env(cls) -> "DatabaseConfig":
        """Load configuration from environment variables"""
        return cls(
            # Storage backend
            storage_adapter=StorageAdapter(
                os.getenv("STORAGE_ADAPTER", StorageAdapter.SQLITE.value)
            ),
            # SQLite
            sqlite_path=_path_from_env("SQLITE_PATH", _default_sqlite_path()),
            # Vector backend
            vector_adapter=VectorAdapter(os.getenv("VECTOR_ADAPTER", VectorAdapter.CHROMA.value)),
            # Chroma
            chroma_persist_dir=_path_from_env("CHROMA_PERSIST_DIR", _default_chroma_dir()),
            chroma_embedding_model=os.getenv("CHROMA_EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
            # Embeddings
            embedding_provider=EmbeddingProvider(
                os.getenv("EMBEDDING_PROVIDER", EmbeddingProvider.LOCAL.value)
            ),
            embedding_base_url=os.getenv("EMBEDDING_BASE_URL", "http://localhost:8080/v1"),
            embedding_model=os.getenv("EMBEDDING_MODEL", ""),
            embedding_api_key=os.getenv("EMBEDDING_API_KEY", ""),
        )


# Global config instance
config = DatabaseConfig.from_env()

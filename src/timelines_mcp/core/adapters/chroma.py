"""
Chroma Vector Storage Adapter - Pure vector operations

Thin wrapper around ChromaDB with no embedding generation.
Embeddings are always provided externally (from LLM calls).
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import chromadb
from chromadb.api import ClientAPI
from chromadb.config import Settings

from ...domain.protocols import MetadataFilter


class ChromaAdapter:
    """ChromaDB adapter implementing VectorAdapter protocol"""

    def __init__(
        self,
        collection_name: str = "timelines_events",
        persist_directory: str | None = "./chroma_data",
    ):
        """
        Initialize Chroma adapter

        Args:
            collection_name: Name of the collection to use
            persist_directory: Directory to persist data, or None for in-memory (tests only)
        """
        self.collection_name = collection_name
        self.persist_directory = persist_directory
        self.client: ClientAPI | None = None
        self.collection: chromadb.Collection | None = None

    async def initialize(self) -> None:
        """Setup vector collection"""
        if self.persist_directory is None:
            # In-memory for tests only
            self.client = chromadb.EphemeralClient(
                settings=Settings(anonymized_telemetry=False),
            )
        else:
            # Persistent storage for production
            Path(self.persist_directory).mkdir(parents=True, exist_ok=True)
            self.client = chromadb.PersistentClient(
                path=self.persist_directory,
                settings=Settings(anonymized_telemetry=False),
            )

        self.collection = self._open_collection(self.client)

    def _open_collection(self, client: ClientAPI) -> chromadb.Collection:
        return client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    async def clear(self) -> None:
        """Delete every vector by dropping and recreating the collection"""
        if not self.client:
            raise RuntimeError("Collection not initialized. Call initialize() first.")
        self.client.delete_collection(self.collection_name)
        self.collection = self._open_collection(self.client)

    async def close(self) -> None:
        """Cleanup connections and release resources"""

        self.collection = None
        self.client = None

    async def insert_vector(
        self,
        id: str,
        embedding: list[float],
        metadata: dict[str, str | int | float],
    ) -> None:
        """Store vector with metadata (NO embedding generation)"""
        if not self.collection:
            raise RuntimeError("Collection not initialized. Call initialize() first.")

        # Convert all metadata values to strings (Chroma requirement)
        str_metadata = {k: str(v) for k, v in metadata.items()}

        # Upsert, so indexing the same id again replaces its vector
        vectors: list[Sequence[float] | Sequence[int]] = [embedding]
        self.collection.upsert(ids=[id], embeddings=vectors, metadatas=[str_metadata])

    async def search_vectors(
        self,
        query_embedding: list[float],
        limit: int = 10,
        metadata_filter: MetadataFilter | None = None,
    ) -> list[tuple[str, float]]:
        """Search by embedding - returns (id, score) tuples"""
        if not self.collection:
            raise RuntimeError("Collection not initialized. Call initialize() first.")

        where = self._build_where(metadata_filter)

        vectors: list[Sequence[float] | Sequence[int]] = [query_embedding]
        results = self.collection.query(
            query_embeddings=vectors,
            n_results=limit,
            where=where,
        )

        # Extract IDs and distances (convert distance to similarity score)
        if not results["ids"] or not results["ids"][0]:
            return []

        ids = results["ids"][0]
        distances = (results["distances"] or [[]])[0]

        # Convert distance to similarity score (1 - distance for cosine)
        # Chroma returns cosine distance [0, 2], convert to similarity [0, 1]
        scores = [1.0 - (d / 2.0) for d in distances]

        return list(zip(ids, scores))

    @staticmethod
    def _build_where(
        metadata_filter: MetadataFilter | None,
    ) -> dict[str, Any] | None:
        """Convert a flat metadata filter into a Chroma where clause.

        Values are compared as strings (metadata is stored as strings). A list value
        becomes an $in clause, and several keys are combined with $and.
        """
        if not metadata_filter:
            return None
        clauses: list[dict[str, Any]] = []
        for key, value in metadata_filter.items():
            if isinstance(value, list):
                clauses.append({key: {"$in": [str(v) for v in value]}})
            else:
                clauses.append({key: str(value)})
        if len(clauses) == 1:
            return clauses[0]
        return {"$and": clauses}

    async def get_vector_by_id(self, id: str) -> tuple[list[float], dict[str, Any]] | None:
        """Get vector and metadata by ID"""
        if not self.collection:
            raise RuntimeError("Collection not initialized. Call initialize() first.")

        try:
            results = self.collection.get(
                ids=[id],
                include=["embeddings", "metadatas"],
            )

            if not results["ids"]:
                return None

            embeddings = results["embeddings"]
            metadatas = results["metadatas"]
            if embeddings is None or metadatas is None:  # pragma: no cover
                return None

            return ([float(x) for x in embeddings[0]], dict(metadatas[0]))
        except Exception:  # pragma: no cover
            # ID not found
            return None

    async def delete_vector(self, id: str) -> None:
        """Delete vector by ID"""
        if not self.collection:
            raise RuntimeError("Collection not initialized. Call initialize() first.")

        try:
            self.collection.delete(ids=[id])
        except Exception:  # pragma: no cover
            # ID not found - silently ignore
            pass

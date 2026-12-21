"""
Embedding Providers - Turn text into vectors for semantic search

Two implementations of the EmbeddingProvider protocol:

- LocalEmbeddingProvider: Chroma's bundled all-MiniLM-L6-v2 (ONNX, CPU, 384 dims).
  No server or API key needed; the model (~80 MB) is downloaded on first use.
- OpenAICompatibleEmbeddingProvider: any server that speaks the OpenAI
  `POST /embeddings` API, such as llama.cpp's `llama-server --embeddings`,
  OpenRouter, Ollama or OpenAI itself.
"""

import asyncio
from typing import Any

import httpx


class LocalEmbeddingProvider:
    """Chroma's default ONNX MiniLM model, run in a worker thread"""

    def __init__(self) -> None:
        self._function: Any = None

    def _load(self) -> Any:
        if self._function is None:
            from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

            self._function = DefaultEmbeddingFunction()
        return self._function

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts locally"""
        if not texts:
            return []

        def run() -> list[list[float]]:
            vectors = self._load()(texts)
            return [[float(x) for x in v] for v in vectors]

        return await asyncio.to_thread(run)


class OpenAICompatibleEmbeddingProvider:
    """Calls an OpenAI-compatible /embeddings endpoint"""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str = "",
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self._transport = transport

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts through the remote endpoint"""
        if not texts:
            return []

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        async with httpx.AsyncClient(timeout=self.timeout, transport=self._transport) as client:
            response = await client.post(
                f"{self.base_url}/embeddings",
                json={"model": self.model, "input": texts},
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()

        data = sorted(payload["data"], key=lambda item: item.get("index", 0))
        if len(data) != len(texts):
            raise ValueError(
                f"Embedding endpoint returned {len(data)} vectors for {len(texts)} texts"
            )
        return [[float(x) for x in item["embedding"]] for item in data]

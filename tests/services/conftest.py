"""Service fixtures with a deterministic fake embedder"""

import hashlib
import math

import pytest

from tests.adapters.conftest import chroma_adapter, sqlite_adapter  # noqa: F401
from timelines_mcp.domain.repository import TimelineRepository
from timelines_mcp.services.timeline_service import TimelineService

DIMS = 64


class FakeEmbedder:
    """Bag-of-words hashing embedder: texts sharing words end up close"""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        out = []
        for text in texts:
            v = [0.0] * DIMS
            for word in text.lower().replace(":", " ").split():
                v[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIMS] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out


@pytest.fixture
def embedder():
    return FakeEmbedder()


@pytest.fixture
async def service(sqlite_adapter, chroma_adapter, embedder):  # noqa: F811
    svc = TimelineService(TimelineRepository(sqlite_adapter, chroma_adapter), embedder)
    await svc.initialize()
    yield svc
    await svc.close()


@pytest.fixture
async def service_no_embedder(sqlite_adapter, chroma_adapter):  # noqa: F811
    svc = TimelineService(TimelineRepository(sqlite_adapter, chroma_adapter))
    await svc.initialize()
    yield svc
    await svc.close()


@pytest.fixture
async def service_no_vector(sqlite_adapter, embedder):  # noqa: F811
    svc = TimelineService(TimelineRepository(sqlite_adapter), embedder)
    await svc.initialize()
    yield svc
    await svc.close()

"""
Main FastMCP Server - Infrastructure Layer

This module initializes the FastMCP server.
Tools are defined in the tools/ directory and imported here.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio
from fastmcp import FastMCP

from .dependencies import close_service


@asynccontextmanager
async def lifespan(server: FastMCP) -> AsyncIterator[None]:
    """Close the database and vector store when the server stops.

    The service itself is created on first use, so startup stays fast.
    """
    try:
        yield
    finally:
        # The server is usually stopped by cancellation; shield the close so the
        # database connection is really closed before the event loop goes away.
        with anyio.CancelScope(shield=True):
            await close_service()


# Initialize the FastMCP server
mcp = FastMCP(name="Timelines MCP", lifespan=lifespan)

# Import and register tools (they will auto-register via decorators)
from . import tools  # noqa: E402, F401

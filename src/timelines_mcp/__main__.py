"""
Command line entry point for the Timelines MCP server.

    timelines-mcp            Run the server (same as `timelines-mcp serve`)
    timelines-mcp reindex    Rebuild the semantic search index from the database

Also available as `python -m timelines_mcp`.
"""

import argparse
import asyncio
import os
from collections.abc import Sequence

from .dependencies import close_service, get_service
from .server import mcp


def serve() -> None:
    """Run the server with configured transport."""
    # Determine transport from environment or default to stdio
    transport = os.getenv("FASTMCP_TRANSPORT", "stdio").lower()

    if transport == "http":
        # HTTP mode - requires JWT authentication. Binds to localhost unless
        # FASTMCP_HOST says otherwise (the Docker image sets 0.0.0.0).
        host = os.getenv("FASTMCP_HOST", "127.0.0.1")
        port = int(os.getenv("FASTMCP_PORT", "8000"))
        mcp.run(transport="http", host=host, port=port)
    else:
        # STDIO mode - single user, no authentication required
        mcp.run()  # Defaults to stdio


async def reindex() -> dict[str, int]:
    """Rebuild the search index with the configured embedding provider."""
    try:
        service = await get_service()
        return await service.reindex()
    finally:
        await close_service()


def main(argv: Sequence[str] | None = None) -> None:
    """Parse the command line and run the chosen command."""
    parser = argparse.ArgumentParser(
        prog="timelines-mcp",
        description="MCP server that keeps timelines, events and entities coherent.",
    )
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the MCP server (default)")
    commands.add_parser(
        "reindex",
        help="rebuild the semantic search index from the database, for example "
        "after changing the embedding provider or model",
    )
    args = parser.parse_args(argv)

    if args.command == "reindex":
        try:
            counts = asyncio.run(reindex())
        except ValueError as e:
            parser.exit(1, f"timelines-mcp reindex: {e}\n")
        print(f"Indexed {counts['events']} events and {counts['entities']} entities.")
    else:
        serve()


if __name__ == "__main__":
    main()

"""
MCP Tools - Exposed functionality for LLMs

Each file in this directory defines one or more MCP tools.
Tools are auto-registered with the FastMCP server when imported in server.py.

All tools automatically handle:
- JWT authentication (HTTP mode)
- Single-user mode (STDIO)
- User access control via current_user()
"""

# Import all tool modules to register them with the server
from . import (  # noqa: F401
    entity_tools,
    event_tools,
    project_tools,
    search_tools,
    state_tools,
    timeline_tools,
)

__all__ = [
    "entity_tools",
    "event_tools",
    "project_tools",
    "search_tools",
    "state_tools",
    "timeline_tools",
]

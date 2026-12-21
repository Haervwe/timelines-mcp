# timelines-mcp

[![CI](https://github.com/Haervwe/timelines-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Haervwe/timelines-mcp/actions/workflows/ci.yml)

MCP server to aid LLMs in maintaining coherent long generations for time dependent narratives (fiction / history).

## Overview

This is a FastMCP server that helps Language Models maintain coherent timelines, track events, and manage characters across long-form narratives, whether fiction or historical accounts.

## Project Structure

```
timelines-mcp/
├── src/
│   └── timelines_mcp/
│       ├── __init__.py          # Main package initialization
│       ├── server.py            # FastMCP server entry point
│       ├── domain/              # Domain objects (Timeline, Event, Character, etc.)
│       │   └── __init__.py
│       ├── adapters/            # Database adapters for persistence
│       │   └── __init__.py
│       ├── tools/               # MCP tools exposed via FastMCP
│       │   └── __init__.py
│       └── agents/              # Agent implementations for complex operations
│           └── __init__.py
├── tests/                       # Test suite
│   └── __init__.py
├── pyproject.toml              # Python project configuration
├── README.md                   # This file
└── LICENSE
```

## Installation

```bash
# Install in development mode
pip install -e .

# Install with development dependencies
pip install -e ".[dev]"
```

## Development

The project uses:
- **FastMCP** for the MCP server framework
- **pytest** for testing
- **ruff** for linting and formatting

### Running Tests

```bash
pytest
```

### Linting

```bash
ruff check .
ruff format .
```

## Usage

```bash
# Run the server (implementation details to be added)
python -m timelines_mcp.server
```

## MCP Tools

All tools check that the caller owns the project a resource belongs to. Timestamps are ISO 8601 (naive values are treated as UTC).

| Area | Tools |
|------|-------|
| Projects | `create_project`, `list_projects`, `get_project` |
| Timelines & forks | `create_timeline`, `get_timeline`, `list_timelines`, `get_timeline_tree`, `fork_timeline` |
| Events | `add_event`, `get_event`, `query_events`, `get_recent_events` |
| Entities & links | `create_entity`, `get_entity`, `list_entities`, `link_entity_to_event`, `get_event_entities`, `get_entity_events`, `get_events_at_location`, `get_character_interactions` |
| Causality | `establish_causality`, `trace_causal_chain` |
| State | `reconstruct_state`, `save_checkpoint` |
| Semantic search | `search_similar_events`, `search_similar_entities` (plain-text queries; the server embeds events and entities on creation) |

`add_event` accepts `global_changes` and `entity_changes` (keyed by entity id) as plain JSON values; `reconstruct_state` replays them to answer "what was true at time T".

## License

See LICENSE file for details.

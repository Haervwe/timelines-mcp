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

Once the first release is published, the server can be run without cloning the repository.

### With uvx (PyPI)

```bash
uvx timelines-mcp
```

This starts a single-user server over stdio, which is what most MCP clients expect:

```json
{
  "mcpServers": {
    "timelines": { "command": "uvx", "args": ["timelines-mcp"] }
  }
}
```

Data is stored under `./data` in the working directory; set `SQLITE_PATH` and `CHROMA_PERSIST_DIR` to change that. See `.env.example` for every setting.

### With Docker (GHCR)

The image serves MCP over HTTP on port 8000 and keeps its data in `/data`. HTTP mode requires JWT authentication, configured with the `FASTMCP_SERVER_AUTH_*` variables described in [docs/JWT_SETUP.md](docs/JWT_SETUP.md):

```bash
docker run -p 8000:8000 -v timelines-data:/data --env-file .env \
  ghcr.io/haervwe/timelines-mcp:latest
```

For a local single-user server over stdio instead:

```bash
docker run -i --rm -v timelines-data:/data -e FASTMCP_TRANSPORT=stdio \
  ghcr.io/haervwe/timelines-mcp:latest
```

### From source

```bash
uv sync
uv run timelines-mcp
```

## Development

The project uses [uv](https://docs.astral.sh/uv/), **FastMCP**, **pytest** and **ruff**. CI runs the same checks on every pull request and requires 100% test coverage.

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=src
```

## Releasing

Releases are cut from a version tag. Bump `version` in `pyproject.toml`, run `uv lock`, merge to `main`, then:

```bash
git tag v0.1.0
git push origin v0.1.0
```

The release workflow checks that the tag matches the package version, runs the tests, publishes the package to PyPI (trusted publishing, no stored token), pushes `ghcr.io/haervwe/timelines-mcp` for amd64 and arm64, and creates a GitHub Release.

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

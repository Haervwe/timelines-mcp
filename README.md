# timelines-mcp

[![CI](https://github.com/Haervwe/timelines-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Haervwe/timelines-mcp/actions/workflows/ci.yml)

MCP server to aid LLMs in maintaining coherent long generations for time dependent narratives (fiction / history).

## Overview

A [FastMCP](https://gofastmcp.com) server that gives a language model a memory for stories and histories that unfold over time. It stores:

- **Timelines** of events, which can be **forked** at any point to explore a "what if" branch
- **Entities** (characters, places, objects...) and the role each plays in an event
- **Causal links** between events, so a chain of consequences can be traced
- **State changes** carried by events, replayed to answer "what was true at time T"
- A **semantic search** index over events and entities

Data lives in SQLite and a local Chroma index. Nothing else needs to be running.

## Quick start

The server speaks MCP over stdio by default, single-user and with no authentication, which is what desktop MCP clients expect.

### Claude Desktop

Add the server to `claude_desktop_config.json` (Settings > Developer > Edit Config):

```json
{
  "mcpServers": {
    "timelines": {
      "command": "uvx",
      "args": ["timelines-mcp"]
    }
  }
}
```

### VS Code

Add it to `.vscode/mcp.json` in a workspace (or run **MCP: Add Server**):

```json
{
  "servers": {
    "timelines": {
      "type": "stdio",
      "command": "uvx",
      "args": ["timelines-mcp"]
    }
  }
}
```

Settings go in an `env` object next to `args` in either file, for example `"env": {"EMBEDDING_PROVIDER": "none"}`.

### Other ways to run it

`uvx timelines-mcp` needs the package on PyPI, which starts with the first release. Until then, or to work on the code, run it from a clone:

```bash
uv sync
uv run timelines-mcp
```

In a client config that is `"command": "uv"` with `"args": ["run", "--directory", "/path/to/timelines-mcp", "timelines-mcp"]`. This repository's own `.vscode/mcp.json` runs it from the workspace with `uv run timelines-mcp`.

With Docker, over stdio:

```bash
docker run -i --rm -v timelines-data:/data -e FASTMCP_TRANSPORT=stdio \
  ghcr.io/haervwe/timelines-mcp:latest
```

## Configuration

Everything is set with environment variables, or a `.env` file in the working directory. [.env.example](.env.example) lists them all.

### Where data is stored

By default in the per-user data directory, whatever directory the client starts the server in:

| Platform | Default |
|----------|---------|
| Linux | `~/.local/share/timelines-mcp` |
| macOS | `~/Library/Application Support/timelines-mcp` |
| Windows | `%LOCALAPPDATA%\timelines-mcp` |

| Variable | Effect |
|----------|--------|
| `TIMELINES_DATA_DIR` | Directory for both stores |
| `SQLITE_PATH` | Path of the SQLite database only |
| `CHROMA_PERSIST_DIR` | Directory of the search index only |

The Docker image keeps its data in `/data`.

### Embeddings and semantic search

The server makes its own embeddings: tools take plain text and never vectors. Events are embedded from their description and entities from their name and description, when they are created or edited.

| `EMBEDDING_PROVIDER` | What it does |
|----------------------|--------------|
| `local` (default) | Chroma's bundled all-MiniLM-L6-v2 on the CPU. 384 dimensions, about 80 MB downloaded on first use, no API key. |
| `openai` | Any OpenAI-compatible `/embeddings` endpoint: llama.cpp, Ollama, OpenRouter, OpenAI. Needs `EMBEDDING_MODEL`, and usually `EMBEDDING_BASE_URL` and `EMBEDDING_API_KEY`. |
| `none` | Nothing is embedded and the two search tools return an error. Everything else works. |

For example, with a local llama.cpp server (`llama-server -m model.gguf --embeddings --port 8080`):

```bash
EMBEDDING_PROVIDER=openai
EMBEDDING_BASE_URL=http://localhost:8080/v1
EMBEDDING_MODEL=nomic-embed-text-v1.5
```

All vectors in the index must come from the same model. After changing the provider or model, or to repair the index, rebuild it from the database with the same environment the server uses:

```bash
timelines-mcp reindex
```

### HTTP and JWT authentication

Set `FASTMCP_TRANSPORT=http` to serve several users over HTTP at `http://127.0.0.1:8000/mcp`. `FASTMCP_HOST` and `FASTMCP_PORT` change the address; the default only accepts connections from the same machine.

HTTP mode requires a JWT on every request, and the token's `sub` claim, which must be a UUID, is the user id. Each user only sees their own projects. Configure verification with FastMCP's settings:

```bash
FASTMCP_TRANSPORT=http
FASTMCP_SERVER_AUTH=fastmcp.server.auth.providers.jwt.JWTVerifier
FASTMCP_SERVER_AUTH_JWT_PUBLIC_KEY=<public key, or a shared secret for HS256>
FASTMCP_SERVER_AUTH_JWT_ALGORITHM=HS256
FASTMCP_SERVER_AUTH_JWT_ISSUER=timelines-mcp-local
FASTMCP_SERVER_AUTH_JWT_AUDIENCE=timelines-mcp-api
```

Clients then send `Authorization: Bearer <token>`. In VS Code:

```json
{
  "servers": {
    "timelines": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer ${input:timelines-token}" }
    }
  },
  "inputs": [
    { "id": "timelines-token", "type": "promptString", "description": "Timelines JWT", "password": true }
  ]
}
```

[docs/QUICKSTART_JWT.md](docs/QUICKSTART_JWT.md) sets this up on localhost with a test token, and [docs/JWT_SETUP.md](docs/JWT_SETUP.md) covers JWKS and identity providers.

The Docker image runs in HTTP mode on port 8000, bound to all interfaces inside the container:

```bash
docker run -p 8000:8000 -v timelines-data:/data --env-file .env \
  ghcr.io/haervwe/timelines-mcp:latest
```

## MCP Tools

All tools check that the caller owns the project a resource belongs to. Timestamps are ISO 8601 (naive values are treated as UTC).

| Area | Tools |
|------|-------|
| Projects | `create_project`, `list_projects`, `get_project`, `update_project`, `delete_project` |
| Timelines & forks | `create_timeline`, `get_timeline`, `list_timelines`, `get_timeline_tree`, `fork_timeline`, `update_timeline`, `delete_timeline`, `get_timeline_summary` |
| Events | `add_event`, `get_event`, `query_events`, `get_recent_events`, `update_event`, `delete_event` |
| Entities & links | `create_entity`, `get_entity`, `list_entities`, `update_entity`, `delete_entity`, `link_entity_to_event`, `unlink_entity_from_event`, `get_event_entities`, `get_entity_events`, `get_events_at_location`, `get_character_interactions` |
| Causality | `establish_causality`, `remove_causality`, `trace_causal_chain` |
| State | `reconstruct_state`, `save_checkpoint` |
| Semantic search | `search_similar_events`, `search_similar_entities` |

A few things worth knowing:

- `add_event` accepts `global_changes` and `entity_changes` (keyed by entity id) as plain JSON values; `reconstruct_state` replays them.
- `fork_timeline` copies the events up to the fork point together with their entity links, the causal links between them and their search entries. Entities are shared by all timelines of a project.
- Deleting is permanent and cascades: a project takes its timelines, events and entities with it, and a timeline takes its forks.
- Tools that return lists take `limit` (default 100, at most 500) and `offset`. A page shorter than `limit` is the last one.

## Architecture

```
src/timelines_mcp/
├── server.py        FastMCP server and shutdown hook
├── __main__.py      Command line: serve, reindex
├── auth.py          User id from the JWT, or the single stdio user
├── tools/           MCP tools: validation, access control, JSON shapes
├── services/        TimelineService: embeddings and orchestration
├── domain/          Models, storage protocols and TimelineRepository
├── core/            SQLite and Chroma adapters, embedding providers
└── settings/        Configuration from the environment
```

Storage sits behind two small protocols (`StorageAdapter`, `VectorAdapter`), so another database is a new adapter. The SQLite schema carries a version number and is upgraded in place when the server starts.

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

## License

See LICENSE file for details.

# meal-diary-mcp — dev notes

Python MCP server (FastMCP 2.x, Streamable HTTP) that parses pasted food diaries and returns structured meals, rough macro estimates, weekly rollups, and heuristic flags.

## Layout

- `src/meal_diary_mcp/server.py` — FastMCP app, dev logging middleware, `/health`, tool registration
- `src/meal_diary_mcp/tools.py` — MCP tool entrypoints (thin wrappers)
- `src/meal_diary_mcp/parsing.py` — date/meal line heuristics
- `src/meal_diary_mcp/nutrition.py` — reference JSON + fuzzy match + totals
- `src/meal_diary_mcp/off_client.py` — Open Food Facts + SQLite cache
- `src/meal_diary_mcp/data/foods_reference.json` — bundled reference table (versioned)

## Commands

```bash
pip install -e ".[dev]"
pytest -q
ruff check src tests
bash test-mcp.sh          # health endpoint only
export PORT=8080 && python -m meal_diary_mcp.server
```

MCPize: `mcpize dev`, `mcpize deploy` (requires `mcpize login`).

## Adding a tool

1. Implement logic in `tools.py` (or a new module) with typed args and dict return.
2. Register with `mcp.tool()(your_fn)` in `server.py`.
3. Extend `tests/test_tools.py`.

## Env

See `.env.example`. `MEAL_DIARY_OFF_CACHE_DB` should be writable in Docker (default `/tmp/...` in Dockerfile).

## PRD

Parent monorepo: `mcp-brief-meal-diary-mcp.md` one level up from this package directory.

# meal-diary-mcp

Turn pasted food-diary text into structured meals, daily/weekly totals, and pattern flags — built with [FastMCP](https://gofastmcp.com) for [MCPize](https://mcpize.com).

[![Available on MCPize](https://img.shields.io/badge/MCPize-Listing-blue)](https://mcpize.com)

**Disclaimer:** Estimates are educational only — not medical advice or a clinical record.

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) recommended (see `uv.lock` for reproducible MCPize/Docker builds)

## Quick start (local)

```bash
uv sync --extra dev
export PORT=8080
uv run python -m meal_diary_mcp.server
```

Alternative without uv:

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export PORT=8080
python -m meal_diary_mcp.server
```

- Health: `http://localhost:8080/health`
- MCP (Streamable HTTP): `http://localhost:8080/mcp`

Or: `make dev` / `make run` if you use the Makefile with `uv`.

## Tools

| Tool | Description |
|------|-------------|
| `parse_diary_text` | Split free-form diary into dated segments |
| `structure_meals` | Map lines to meal types and item lists |
| `estimate_day_totals` | Rough kcal + macros from structured day JSON (bundled reference + optional OFF search fallback) |
| `summarize_week` | Week rollup + markdown summary |
| `flag_patterns` | Heuristic flags (e.g. skipped breakfast, low protein) |
| `lookup_product_barcode` | Open Food Facts lookup (cached, optional) |
| `export_for_coach` | Markdown export from rollup JSON |
| `validate_diary_schema` | Validate JSON against diary schema |

## Configuration

See `.env.example`. Optional:

| Variable | Purpose |
|----------|---------|
| `MEAL_DIARY_OFF_SEARCH_FALLBACK` | When `1` (default), if a line does not match the bundled food list, try **Open Food Facts text search** and estimate from the first product with nutrition data. Set to `0` for offline-only estimates. |
| `MEAL_DIARY_OFF_CACHE_DB` | SQLite path for Open Food Facts cache (default: user cache dir) |
| `MEAL_DIARY_OFF_USER_AGENT` | Custom User-Agent for Open Food Facts |

## Development

```bash
pytest -q
bash test-mcp.sh
ruff check src tests
```

### MCP inspector

```bash
npx @anthropic-ai/mcp-inspector http://localhost:8080/mcp
```

## Deploy (MCPize Cloud)

```bash
mcpize login
mcpize deploy
```

## PRD

When developing inside the MCPize skill monorepo, the spec lives at `../mcp-brief-meal-diary-mcp.md` relative to this folder. Copy that brief into your own repo if you fork.

## License

MIT

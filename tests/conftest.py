"""Pytest fixtures and defaults for meal-diary-mcp."""

import os

# Avoid network calls during unit tests; integration can override before import.
os.environ.setdefault("MEAL_DIARY_OFF_SEARCH_FALLBACK", "0")

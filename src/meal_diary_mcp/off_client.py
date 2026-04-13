"""Open Food Facts product lookup with optional SQLite cache."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

import httpx

OFF_USER_AGENT = os.getenv(
    "MEAL_DIARY_OFF_USER_AGENT",
    "meal-diary-mcp/1.0.0 (https://github.com/mcpize/meal-diary-mcp)",
)
OFF_PRODUCT_URL = "https://world.openfoodfacts.org/api/v2/product/{code}.json"
CACHE_TTL_SEC = 30 * 24 * 3600


def _cache_path() -> Path:
    raw = os.getenv("MEAL_DIARY_OFF_CACHE_DB")
    if raw:
        return Path(raw)
    base = Path(os.getenv("XDG_CACHE_HOME", Path.home() / ".cache"))
    base.mkdir(parents=True, exist_ok=True)
    d = base / "meal-diary-mcp"
    d.mkdir(parents=True, exist_ok=True)
    return d / "off_cache.sqlite"


def _connect() -> sqlite3.Connection:
    path = _cache_path()
    conn = sqlite3.connect(path, timeout=30)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS off_cache (
            barcode TEXT PRIMARY KEY,
            fetched_at REAL NOT NULL,
            payload TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def lookup_barcode(barcode: str) -> dict[str, Any]:
    """
    Fetch product JSON from Open Food Facts.

    Respects caching and returns structured attribution.
    """
    code = "".join(ch for ch in barcode.strip() if ch.isdigit())
    if len(code) < 8:
        return {"ok": False, "error": "Barcode must contain at least 8 digits.", "barcode": barcode}

    now = time.time()
    conn = _connect()
    try:
        cur = conn.execute(
            "SELECT fetched_at, payload FROM off_cache WHERE barcode = ?",
            (code,),
        )
        row = cur.fetchone()
        if row and now - float(row[0]) < CACHE_TTL_SEC:
            payload = json.loads(row[1])
            return {
                "ok": True,
                "barcode": code,
                "cached": True,
                "product": payload,
                "attribution": "Data © Open Food Facts contributors — ODbL 1.0",
            }
    finally:
        conn.close()

    url = OFF_PRODUCT_URL.format(code=code)
    headers = {"User-Agent": OFF_USER_AGENT, "Accept": "application/json"}
    try:
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "barcode": code,
            "error": f"HTTP error talking to Open Food Facts: {exc}",
            "retry_hint": "Try again later or use text-based estimates only.",
        }

    if resp.status_code == 404:
        return {"ok": False, "barcode": code, "error": "Product not found in Open Food Facts."}
    if resp.status_code == 429:
        return {
            "ok": False,
            "barcode": code,
            "error": "Rate limited by Open Food Facts.",
            "retry_after_sec": 60,
        }
    if resp.status_code >= 400:
        return {
            "ok": False,
            "barcode": code,
            "error": f"Open Food Facts returned HTTP {resp.status_code}",
        }

    try:
        data = resp.json()
    except json.JSONDecodeError:
        return {"ok": False, "barcode": code, "error": "Invalid JSON from Open Food Facts."}

    status = data.get("status")
    if status != 1:
        err = data.get("status_verbose", "product not found")
        return {"ok": False, "barcode": code, "error": err}

    conn = _connect()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO off_cache (barcode, fetched_at, payload) VALUES (?, ?, ?)",
            (code, now, json.dumps(data)),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "barcode": code,
        "cached": False,
        "product": data,
        "attribution": "Data © Open Food Facts contributors — ODbL 1.0 — https://world.openfoodfacts.org",
    }

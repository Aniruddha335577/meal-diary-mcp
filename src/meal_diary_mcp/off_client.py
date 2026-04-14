"""Open Food Facts product lookup with optional SQLite cache."""

from __future__ import annotations

import json
import os
import re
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
OFF_SEARCH_URL = "https://world.openfoodfacts.org/cgi/search.pl"
CACHE_TTL_SEC = 30 * 24 * 3600

_KJ_PER_KCAL = 4.184
_SERVING_G_RE = re.compile(r"(\d+(?:\.\d+)?)\s*g\b", re.I)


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
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS off_search_cache (
            query_key TEXT PRIMARY KEY,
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


def get_v2_product_by_code(code: str) -> dict[str, Any] | None:
    """
    Return the inner `product` dict from OFF API v2 for a barcode.

    Uses the same SQLite cache as `lookup_barcode`.
    """
    digits = "".join(ch for ch in code.strip() if ch.isdigit())
    if len(digits) < 8:
        return None

    now = time.time()
    conn = _connect()
    try:
        cur = conn.execute(
            "SELECT fetched_at, payload FROM off_cache WHERE barcode = ?",
            (digits,),
        )
        row = cur.fetchone()
        if row and now - float(row[0]) < CACHE_TTL_SEC:
            payload = json.loads(row[1])
            if isinstance(payload, dict) and payload.get("status") == 1:
                p = payload.get("product")
                if isinstance(p, dict):
                    return p
    finally:
        conn.close()

    url = OFF_PRODUCT_URL.format(code=digits)
    headers = {"User-Agent": OFF_USER_AGENT, "Accept": "application/json"}
    try:
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(url, headers=headers)
    except httpx.HTTPError:
        return None

    if resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except json.JSONDecodeError:
        return None
    if data.get("status") != 1:
        return None
    product = data.get("product")
    if not isinstance(product, dict):
        return None

    conn = _connect()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO off_cache (barcode, fetched_at, payload) VALUES (?, ?, ?)",
            (digits, now, json.dumps(data)),
        )
        conn.commit()
    finally:
        conn.close()

    return product


def _float_nutr(n: dict[str, Any], key: str) -> float | None:
    v = n.get(key)
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _parse_serving_g(product: dict[str, Any]) -> float:
    """Best-effort grams from serving_size / nutriments (default 100 g)."""
    ss = product.get("serving_size")
    if isinstance(ss, str) and ss.strip():
        m = _SERVING_G_RE.search(ss)
        if m:
            try:
                g = float(m.group(1))
                if g > 0:
                    return g
            except ValueError:
                pass
    n = product.get("nutriments") or {}
    sq = n.get("serving_quantity")
    if sq is not None:
        try:
            g = float(sq)
            if g > 0:
                return g
        except (TypeError, ValueError):
            pass
    return 100.0


def nutriments_per_100g_from_product(product: dict[str, Any]) -> dict[str, float] | None:
    """
    Return kcal_per_100g, protein_g, carbs_g, fat_g from OFF product, or None.
    Prefers per-100g fields; falls back to per-serving scaled to 100g when needed.
    """
    n = product.get("nutriments") or {}
    if not isinstance(n, dict):
        return None

    kcal = _float_nutr(n, "energy-kcal_100g")
    if kcal is None:
        kcal = _float_nutr(n, "energy-kcal")
    if kcal is None:
        kj = _float_nutr(n, "energy-kj_100g")
        if kj is None:
            kj = _float_nutr(n, "energy-kj")
        if kj is not None:
            kcal = kj / _KJ_PER_KCAL

    p = _float_nutr(n, "proteins_100g") or _float_nutr(n, "proteins")
    c = _float_nutr(n, "carbohydrates_100g") or _float_nutr(n, "carbohydrates")
    f = _float_nutr(n, "fat_100g") or _float_nutr(n, "fat")

    serving_g = _parse_serving_g(product)
    if kcal is None or p is None or c is None or f is None:
        kcal_s = _float_nutr(n, "energy-kcal_serving")
        if kcal_s is None:
            kj_s = _float_nutr(n, "energy-kj_serving")
            if kj_s is not None:
                kcal_s = kj_s / _KJ_PER_KCAL
        p_s = _float_nutr(n, "proteins_serving")
        c_s = _float_nutr(n, "carbohydrates_serving")
        f_s = _float_nutr(n, "fat_serving")
        if serving_g > 0 and all(x is not None for x in (kcal_s, p_s, c_s, f_s)):
            scale = 100.0 / serving_g
            kcal = kcal_s * scale
            p = p_s * scale
            c = c_s * scale
            f = f_s * scale

    if kcal is None or p is None or c is None or f is None:
        return None
    if kcal < 0 or p < 0 or c < 0 or f < 0:
        return None
    return {
        "kcal_per_100g": float(kcal),
        "protein_g": float(p),
        "carbs_g": float(c),
        "fat_g": float(f),
    }


def search_open_food_facts(
    query: str,
    page_size: int = 5,
) -> dict[str, Any]:
    """
    Text search on Open Food Facts (cached). Uses the classic search.pl JSON API.

    Returns ok, products list, error, cached flag.
    """
    q = query.strip().lower()[:300]
    if len(q) < 2:
        return {"ok": False, "error": "Search query too short.", "products": []}

    now = time.time()
    conn = _connect()
    try:
        cur = conn.execute(
            "SELECT fetched_at, payload FROM off_search_cache WHERE query_key = ?",
            (q,),
        )
        row = cur.fetchone()
        if row and now - float(row[0]) < CACHE_TTL_SEC:
            data = json.loads(row[1])
            return {
                "ok": True,
                "products": data.get("products", []),
                "cached": True,
                "count": data.get("count", 0),
                "attribution": "Data © Open Food Facts contributors — ODbL 1.0",
            }
    finally:
        conn.close()

    headers = {"User-Agent": OFF_USER_AGENT, "Accept": "application/json"}
    params = {
        "search_terms": q,
        "search_simple": 1,
        "action": "process",
        "json": 1,
        "page_size": page_size,
    }
    try:
        with httpx.Client(timeout=25.0) as client:
            resp = client.get(OFF_SEARCH_URL, headers=headers, params=params)
    except httpx.HTTPError as exc:
        err = f"HTTP error talking to Open Food Facts: {exc}"
        return {"ok": False, "error": err, "products": []}

    if resp.status_code == 429:
        return {
            "ok": False,
            "error": "Rate limited by Open Food Facts.",
            "products": [],
            "retry_after_sec": 60,
        }
    if resp.status_code >= 400:
        return {
            "ok": False,
            "error": f"Open Food Facts search returned HTTP {resp.status_code}",
            "products": [],
        }

    try:
        data = resp.json()
    except json.JSONDecodeError:
        return {"ok": False, "error": "Invalid JSON from Open Food Facts search.", "products": []}

    products = data.get("products") or []
    conn = _connect()
    try:
        sql = (
            "INSERT OR REPLACE INTO off_search_cache "
            "(query_key, fetched_at, payload) VALUES (?, ?, ?)"
        )
        conn.execute(sql, (q, now, json.dumps(data)))
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "products": products,
        "cached": False,
        "count": data.get("count", len(products)),
        "attribution": "Data © Open Food Facts contributors — ODbL 1.0 — https://world.openfoodfacts.org",
    }


def estimate_line_from_off(
    mult: float,
    search_query: str,
    raw_line: str,
) -> dict[str, Any] | None:
    """
    Resolve one diary line via OFF search + first product with usable nutriments.

    Returns a breakdown row dict compatible with nutrition.estimate_items, or None.
    """
    sr = search_open_food_facts(search_query, page_size=8)
    if not sr.get("ok"):
        return None

    products: list[dict[str, Any]] = sr.get("products") or []
    for product in products:
        cand: dict[str, Any] = product
        per = nutriments_per_100g_from_product(cand)
        if not per:
            oc = product.get("code")
            if oc:
                detail = get_v2_product_by_code(str(oc))
                if detail:
                    cand = detail
                    per = nutriments_per_100g_from_product(cand)
        if not per:
            continue
        code = str(cand.get("code") or product.get("code") or product.get("_id") or "unknown")
        name = (
            cand.get("product_name")
            or cand.get("product_name_en")
            or cand.get("abbreviated_product_name")
            or product.get("product_name")
            or code
        )
        portion_g = _parse_serving_g(cand) * max(0.0, mult)
        factor = portion_g / 100.0
        kcal = per["kcal_per_100g"] * factor
        p = per["protein_g"] * factor
        c = per["carbs_g"] * factor
        f_ = per["fat_g"] * factor
        return {
            "raw": raw_line,
            "matched_id": f"off:{code}",
            "match_score": None,
            "source": "open_food_facts",
            "product_name": name,
            "code": code,
            "portion_g": round(portion_g, 1),
            "kcal": round(kcal, 1),
            "protein_g": round(p, 1),
            "carbs_g": round(c, 1),
            "fat_g": round(f_, 1),
            "off_attribution": sr.get("attribution", ""),
            "search_cached": sr.get("cached", False),
        }
    return None

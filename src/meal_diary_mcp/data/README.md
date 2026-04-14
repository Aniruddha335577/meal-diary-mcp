# Bundled food reference (meal-diary-mcp)

This directory contains **`foods_reference.json`**: a **small curated subset** of approximate nutrition values (per 100 g and default portion) used to turn free-text diary lines into **rough estimates** before any network fallback.

- **Not clinical or lab-accurate.** Outputs are labeled `estimate` in tool responses.
- **Sources**: Values are aligned with common **USDA FoodData Central** and similar public references; each row includes a short `source_note` for traceability.
- **License**: The JSON file is project-authored factual numbers (not a dump of USDA’s database). For redistribution of large USDA extracts, see [USDA terms](https://fdc.nal.usda.gov/api-guide.html).

**Open Food Facts fallback:** When `MEAL_DIARY_OFF_SEARCH_FALLBACK=1` (default), lines that do not match this file can still be estimated via **Open Food Facts text search** (cached in SQLite alongside barcode lookups). Breakdown rows include `source: "open_food_facts"` when used.

Update the file when you add regional packs (e.g. South Asian staples) and bump `version` inside the JSON.

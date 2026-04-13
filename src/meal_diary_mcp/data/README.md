# Bundled food reference (meal-diary-mcp)

This directory contains **`foods_reference.json`**: a **small curated subset** of approximate nutrition values (per 100 g and default portion) used **only** to turn free-text diary lines into **rough estimates**.

- **Not clinical or lab-accurate.** Outputs are labeled `estimate` in tool responses.
- **Sources**: Values are aligned with common **USDA FoodData Central** and similar public references; each row includes a short `source_note` for traceability.
- **License**: The JSON file is project-authored factual numbers (not a dump of USDA’s database). For redistribution of large USDA extracts, see [USDA terms](https://fdc.nal.usda.gov/api-guide.html).

Update the file when you add regional packs (e.g. South Asian staples) and bump `version` inside the JSON.

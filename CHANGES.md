# Matklok - Project Change Log

---

## 2026-12-08

### ADDED: Lagom Mat experiment on top of the simulated validation

- Added `run_lagom_mat.py` and the `lagom_mat/` package (`nudge.py`, `estimates.py`, `cards.py`, `compare.py`, `viewer.py`), plus the browser simulator and a hand-over briefing.
- `simulate_households.py` gets `--card-weeks`, `--scenario` and `--buy-less`. Without `--card-weeks` it works as before, apart from solid food only and a default of 9.7 kg solid food per person and week.
- `data_loading.py` gets `is_liquid_lines()` (reuses `is_liquid`, adds unit `l`). `requirements.txt` adds scipy.
- No pipeline step (1, 2, 2b, 3) is changed. All outputs are simulated and go to `sim_output/` (ignored).

---

## 2026-12-02

### FIXED: Preserve string IDs and deduplicate gtin_shelf_life_lookup.csv

- Read `source_barcode_or_article_id`, `gtin`, and `gtin_barcode` as `str` via `BARCODE_DTYPES` in `data_loading.py` (used by `load_raw_items()` and `sanity_checks.py`), preserving leading zeros and eliminating `.0` float suffixes (e.g. `0003284` instead of `3284.0`).
- Updated `process_food_items.py` to group `gtin_shelf_life_lookup.csv` strictly by `gtin_barcode` (merging variant `raw_name` spellings such as `Jordgubbar 400 g` / `Jordgubbar 400 gr` into one row per unique ID, yielding `53` rows for `99` observations).
- Confirmed all 53 unique food IDs are 7-digit store article IDs (all from `lidl`; 0 have valid 8/12/13/14-digit GTIN lengths) and that all summary totals (`46.55 SEK/kg`, Method A `44.87 SEK/kg`, Method B `49.15 SEK/kg`) are unchanged.

### FIXED: Exclude CAT_-1 (non-food / trash bags) at load time

- Added shared `data_loading.py` (`NON_FOOD_CATEGORIES = ['CAT_-1']`, `load_food_items()`) so `CAT_-1` is excluded at load time in all scripts (`process_food_items.py`, `estimate_item_weights.py`, `sanity_checks.py`), and added an assertion in `estimate_waste_cost.py` verifying no `CAT_-1` rows reach Step 3.
- Removed dead `CAT_-1` entries (`category_baselines`, `category_piece_weights`, `CATEGORY_WASTE_RATES`, `CATEGORY_NAMES`) and the broken `is_food` / `include_trash_bags` filter in `process_food_items.py`.
- `sanity_checks.py` still reads raw line counts for reporting (`1,302` excluded `CAT_-1` lines out of `45,624` raw lines), while running all quality and outlier checks on the `44,322` filtered food lines.
- **Impact on results**:
  - Method A (`4,519.15 kg` waste, `202,762.48 SEK`, `44.87 SEK/kg`) and the 7.1 totals (`44,322` items, `1,098,704.25 SEK`, `23,603.62 kg`, `46.55 SEK/kg`, `43,501.86 kg CO2e`) are unchanged.
  - Method B changes from `4,408 kg / 218,239 SEK / 49.5 SEK/kg` to `4,392 kg / 215,833 SEK / 49.15 SEK/kg`.

### ADDED: sanity_checks.py (Step 2b)

- Added `sanity_checks.py` for rule-based raw receipt checks (missing/zero/negative values, duplicates, `data_lost`, `mapping_confidence < 0.5`), weight-source breakdown (`unit kg`, `parsed from name`, `category fallback`), aggregate mass consistency check, and per-category `3xIQR` outlier detection on `price_per_kg` and `co2e_per_kg`.
- Integrated `run_sanity_checks()` as **Step 2b** in `run.py` (report-only; does not remove or alter rows).
- Added outputs `output/sanity_check_summary.csv` and `output/flagged_lines.csv`.
- Updated `README.md` to document Step 2b and its outputs.

---

## 2026-11-13

### REORGANIZATION: Repository cleanup and GitHub preparation

- **Folder Structure**:
  - Organized raw receipt input data into `data/food-items-all.csv`.
  - Moved all generated pipeline outputs and lookups to `output/` (`category_waste_cost.csv`, `category_waste_summary.csv`, `category_weight_waste_summary.csv`, `food-items-with-weights.csv`, `gtin_shelf_life_lookup.csv`).
- **Pipeline Runner (`run.py`)**:
  - Hooked `estimate_waste_cost.py` into `run.py` as Step 3 to provide full end-to-end execution.
  - Added CLI flag `--method` (`literature` or `shelf_life`) to choose waste estimation method for step 3.
- **Path Resolution**:
  - Added automatic path resolution across `process_food_items.py`, `estimate_item_weights.py`, and `estimate_waste_cost.py` to seamlessly handle `data/` and `output/` directories with fallback to root.
  - Ensured output directories are automatically created if they do not exist.
- **Git & Packaging**:
  - Added comprehensive `.gitignore` for Python, macOS, editor files, and archives.
  - Added `requirements.txt` (`pandas>=2.0.0`, `numpy>=1.24.0`).
  - Removed cache and system artifacts (`.DS_Store`, `__pycache__`).
  - Initialized Git repository on `main` branch.

---

## 2026-11-01

### UPDATED: estimate_waste_cost.py

Added two selectable waste rate methods via --method CLI flag:

  METHOD A: literature (default) -- unchanged behaviour
    Hardcoded constants from Livsmedelsverket PM 2024, Naturvardsverket 2026,
    WRAP/FAO. Primary result for reporting.
    Run: python3 estimate_waste_cost.py --method literature

  METHOD B: shelf_life (NEW, data-driven)
    Waste rate derived from each category's shelf-life baseline using a
    stepped mapping. No external sources required.
      <= 5 days   -> 30%   (e.g. fish, fresh meat)
      <= 10 days  -> 25%   (e.g. dairy)
      <= 14 days  -> 20%   (e.g. bread, fresh veg)
      <= 30 days  -> 12%   (e.g. jams)
      <= 90 days  ->  8%   (e.g. snacks)
      <= 180 days ->  5%   (e.g. frozen, beverages)
      > 180 days  ->  3%   (e.g. rice, pasta, coffee)
    Run: python3 estimate_waste_cost.py --method shelf_life

  Method B results (first run):
    Total estimated waste : 4,408 kg
    Total waste value     : 218,239 SEK
    Total waste CO2e      : 9,752 kg CO2e
    Overall SEK/kg waste  : 49.5 SEK/kg

Added console note flagging Method D (repurchase gap analysis) as a
future validation path using transaction_date + gtin_barcode columns.

Added argparse CLI so method can be selected at runtime without editing code.

Added waste_rate_from_shelf_life() as a standalone utility function.

---

## 2026-10-28

### ADDED: estimate_waste_cost.py

Purpose:
  Estimates the cost of food waste in Swedish Krona per kg of waste
  generated, broken down by food category.

Methodology:
  waste_kg         = total_weight_kg x waste_rate
  waste_spend_sek  = total_spend_sek x waste_rate
  sek_per_kg_waste = waste_spend_sek / waste_kg   <-- KEY METRIC
  waste_co2e_kg    = total_co2e_kg   x waste_rate

Sources:
  Livsmedelsverket PM 2024 - Vad kostar matsvinnet i hemmet
  Naturvardsverket 2026    - ~700 SEK/person/year / ~16 kg/person/year = ~44 SEK/kg
  WRAP / FAO household food waste rates by category

Key result (first run):
  Total estimated waste : 4,519 kg
  Total waste value     : 202,762 SEK
  Total waste CO2e      : 7,929 kg CO2e
  Overall SEK/kg waste  : 44.9 SEK/kg  [target ~44 -- PASS]


### ADDED: category_waste_cost.csv

Output file produced by estimate_waste_cost.py.
Contains all columns from category_weight_waste_summary.csv plus:
  waste_rate          fraction of purchased weight wasted
  waste_kg            estimated kg of food wasted
  waste_spend_sek     SEK value of wasted food
  sek_per_kg_waste    SEK per kg of waste generated [KEY METRIC]
  waste_co2e_kg       CO2e attributed to wasted food
  co2e_per_kg_waste   kg CO2e per kg of waste

---

## Pre-existing files (unchanged)

  run.py
    Entry point. Runs process_food_items_dataset() and
    estimate_food_item_weights() in sequence.

  process_food_items.py
    Parses raw receipts, assigns shelf-life per category.
    Outputs: category_waste_summary.csv, gtin_shelf_life_lookup.csv

  estimate_item_weights.py
    Estimates product weights via regex + category fallbacks.
    Computes CO2e/kg intensity per item.
    Outputs: food-items-with-weights.csv, category_weight_waste_summary.csv

  food-items-all.csv
    Raw input (~45,600 grocery receipt line items).

  food-items-with-weights.csv
    Enriched output with estimated_total_weight_kg and co2e_per_kg per item.

  gtin_shelf_life_lookup.csv
    Per-product GTIN reference: shelf-life, spend, CO2e.

  category_waste_summary.csv
    Per-category totals: items, spend, CO2e, shelf-life baseline.

  category_weight_waste_summary.csv
    Per-category totals with weight, CO2e/kg, price/kg.

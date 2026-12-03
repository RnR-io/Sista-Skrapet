"""
sanity_checks.py
----------------
Step 2b of the Matklok pipeline: rule-based sanity checks and per-category
outlier detection on the filtered food receipt data. Reports only -- it does NOT
remove or change any rows, so all downstream results stay on the same food lines.

Outputs
-------
  output/sanity_check_summary.csv   one row per check with the number of lines
  output/flagged_lines.csv          lines flagged as outliers (price/kg or CO2e/kg)
"""

import os
import pandas as pd
import numpy as np
from data_loading import (
    NON_FOOD_CATEGORIES,
    BARCODE_DTYPES,
    load_raw_items,
    load_food_items,
    resolve_input_path,
    ensure_dir,
)

IQR_FACTOR = 3.0  # wide fence: catch gross errors, not natural skew


def run_sanity_checks(
    input_csv='data/food-items-all.csv',
    weights_csv='output/food-items-with-weights.csv',
    output_summary='output/sanity_check_summary.csv',
    output_flagged='output/flagged_lines.csv',
):
    # Count raw lines and excluded non-food (CAT_-1) lines for reporting
    raw = load_raw_items(input_csv)
    cat_col = next(
        (c for c in ['livsmedel_id', 'category_id', 'Category_ID', 'category'] if c in raw.columns),
        'livsmedel_id',
    )
    non_food_count = int(raw[cat_col].astype(str).str.strip().isin(NON_FOOD_CATEGORIES).sum())

    # Analyse the same filtered food dataset used by the pipeline
    food_raw = load_food_items(input_csv)
    num = {c: pd.to_numeric(food_raw[c], errors='coerce')
           for c in ['quantity', 'line_price_sek', 'co2e_kg']}
    rows = []

    def add(name, n):
        rows.append({'check': name, 'lines': int(n)})

    add('total raw lines', len(raw))
    for c, s in num.items():
        add(f'missing {c}', s.isna().sum())
    add('negative line_price_sek', (num['line_price_sek'] < 0).sum())
    add('zero line_price_sek', (num['line_price_sek'] == 0).sum())
    add('zero quantity', (num['quantity'] == 0).sum())
    add('zero co2e_kg', (num['co2e_kg'] == 0).sum())
    add('duplicate rows (excl. item_id)', food_raw.drop(columns='item_id').duplicated().sum())
    add('data_lost == true', food_raw['data_lost'].astype(str).str.lower().eq('true').sum())
    add('mapping_confidence < 0.5',
        (pd.to_numeric(food_raw['mapping_confidence'], errors='coerce') < 0.5).sum())
    add('non-food lines (CAT_-1) excluded', non_food_count)

    # Derived quantities need the weight output (Step 2); skip if not available yet
    wpath = resolve_input_path(weights_csv, 'output')
    flagged = pd.DataFrame()
    if os.path.exists(wpath):
        f = pd.read_csv(wpath, dtype=BARCODE_DTYPES)
        assert not f['category_id'].astype(str).str.strip().isin(NON_FOOD_CATEGORIES).any(), (
            f"Unexpected non-food categories {NON_FOOD_CATEGORIES} found in {wpath}"
        )
        add('food lines', len(f))
        add('estimated weight <= 0 (food)', (f['estimated_total_weight_kg'] <= 0).sum())

        # Origin of the weight estimate
        is_kg = f['unit'].astype(str).str.lower().eq('kg')
        has_pkg = f['raw_name'].astype(str).str.lower().str.replace(',', '.') \
            .str.contains(r'\d+(?:\.\d+)?\s*(?:kg|l|g|dl|ml)\b', regex=True)
        add('weight source: unit kg', is_kg.sum())
        add('weight source: parsed from name', (~is_kg & has_pkg).sum())
        add('weight source: category fallback', (~is_kg & ~has_pkg).sum())

        f['price_per_kg'] = np.where(f['estimated_total_weight_kg'] > 0,
                                     f['price_num'] / f['estimated_total_weight_kg'], np.nan)
        flags = {}
        for col in ['price_per_kg', 'co2e_per_kg']:
            sub = f[col].notna()
            fl = pd.Series(False, index=f.index)
            for _, g in f[sub].groupby('category_id'):
                q1, q3 = g[col].quantile([0.25, 0.75])
                iqr = q3 - q1
                fl.loc[g.index] = (g[col] < q1 - IQR_FACTOR * iqr) | (g[col] > q3 + IQR_FACTOR * iqr)
            flags[col] = fl
            add(f'outlier {col} (3xIQR within category)', fl.sum())

        any_flag = flags['price_per_kg'] | flags['co2e_per_kg']
        flagged = f[any_flag][['item_id', 'category_id', 'raw_name', 'quantity', 'unit',
                               'price_num', 'co2_num', 'estimated_total_weight_kg',
                               'price_per_kg', 'co2e_per_kg']].copy()
        flagged['flag_price_per_kg'] = flags['price_per_kg'][any_flag]
        flagged['flag_co2e_per_kg'] = flags['co2e_per_kg'][any_flag]

        # Aggregate consistency
        cat_sum = f.groupby('category_id')['estimated_total_weight_kg'].sum().sum()
        add('aggregate: |sum of category masses - total mass| < 1e-6',
            abs(cat_sum - f['estimated_total_weight_kg'].sum()) < 1e-6)
        print(f"Food lines: {len(f)}  total mass: {cat_sum:.2f} kg  "
              f"spend: {f['price_num'].sum():.2f} SEK  "
              f"price/kg: {f['price_num'].sum() / cat_sum:.2f} SEK/kg")
    else:
        print("Weights file not found -- run Step 2 first for derived checks.")

    summary = pd.DataFrame(rows)
    ensure_dir(output_summary)
    summary.to_csv(output_summary, index=False)
    if len(flagged):
        ensure_dir(output_flagged)
        flagged.sort_values('price_per_kg', ascending=False).to_csv(output_flagged, index=False)
    print(summary.to_string(index=False))
    print(f"Saved: {output_summary}, {output_flagged}")
    return summary, flagged


if __name__ == '__main__':
    run_sanity_checks()

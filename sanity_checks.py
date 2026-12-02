"""
sanity_checks.py
----------------
Step 2b of the Matklok pipeline: rule-based sanity checks and per-category
outlier detection on the raw receipt data. Reports only -- it does NOT remove
or change any rows, so all downstream results stay on the same 44,322 food lines.

Outputs
-------
  output/sanity_check_summary.csv   one row per check with the number of lines
  output/flagged_lines.csv          lines flagged as outliers (price/kg or CO2e/kg)
"""

import os
import pandas as pd
import numpy as np

IQR_FACTOR = 3.0  # wide fence: catch gross errors, not natural skew


def _resolve(path):
    for p in (path, os.path.join('data', path), os.path.join('output', path), os.path.basename(path)):
        if os.path.exists(p):
            return p
    return path


def run_sanity_checks(
    input_csv='data/food-items-all.csv',
    weights_csv='output/food-items-with-weights.csv',
    output_summary='output/sanity_check_summary.csv',
    output_flagged='output/flagged_lines.csv',
):
    raw = pd.read_csv(_resolve(input_csv), encoding='utf-8-sig')
    raw.columns = raw.columns.str.strip()

    num = {c: pd.to_numeric(raw[c], errors='coerce')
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
    add('duplicate rows (excl. item_id)', raw.drop(columns='item_id').duplicated().sum())
    add('data_lost == true', raw['data_lost'].astype(str).str.lower().eq('true').sum())
    add('mapping_confidence < 0.5',
        (pd.to_numeric(raw['mapping_confidence'], errors='coerce') < 0.5).sum())

    # Derived quantities need the weight output (Step 2); skip if not available yet
    wpath = _resolve(weights_csv)
    flagged = pd.DataFrame()
    if os.path.exists(wpath):
        d = pd.read_csv(wpath)
        add('non-food lines (CAT_-1) excluded', (d['category_id'] == 'CAT_-1').sum())
        f = d[d['category_id'] != 'CAT_-1'].copy()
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
    if os.path.dirname(output_summary):
        os.makedirs(os.path.dirname(output_summary), exist_ok=True)
    summary.to_csv(output_summary, index=False)
    if len(flagged):
        if os.path.dirname(output_flagged):
            os.makedirs(os.path.dirname(output_flagged), exist_ok=True)
        flagged.sort_values('price_per_kg', ascending=False).to_csv(output_flagged, index=False)
    print(summary.to_string(index=False))
    print(f"Saved: {output_summary}, {output_flagged}")
    return summary, flagged


if __name__ == '__main__':
    run_sanity_checks()

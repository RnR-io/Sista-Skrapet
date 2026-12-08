"""
data_loading.py
---------------
Shared data-loading helper for the Matklok pipeline.
Loads raw receipt items and excludes non-food categories (CAT_-1) at one
centralized entry point.
"""

import os
import pandas as pd

NON_FOOD_CATEGORIES = ['CAT_-1']

# Solid-only mode: drop drinks and milk-type liquids, so totals compare with
# Naturvardsverket's solid food-waste figure (liquids poured down the drain
# are reported separately). Switch on with run.py --solid-only.
EXCLUDE_LIQUIDS = False
LIQUID_CATEGORIES = ['CAT_9']  # Beverages
LIQUID_PATTERN = (
    r'juice|(?<![a-zåäö])saft(?!ig)|smoothie|cider|nektar(?!in)|'
    r'(?<![a-zåäö])l[äa]sk|dryck|vatten(?!melon)|'
    r'filmj[öo]lk|(?<!kokos)mj[öo]lk(?!choklad|fri)|stdmj|lantm'
)


def is_liquid(df, name_col='raw_name', cat_col='livsmedel_id'):
    """True for drinks and drinkable dairy: all Beverages plus lines whose
    name matches LIQUID_PATTERN (milk, oat drink, juice, soft drinks).
    Yoghurt, cream, creme fraiche and sauces count as solid."""
    names = df[name_col].astype(str).str.lower()
    cats = df[cat_col].astype(str).str.strip()
    return cats.isin(LIQUID_CATEGORIES) | names.str.contains(LIQUID_PATTERN, regex=True)

def is_liquid_lines(names, units, categories):
    """Per-line version of is_liquid for the simulation: same rules, plus unit 'l'.
    Takes three equally long sequences and returns a list of bools."""
    df = pd.DataFrame({'raw_name': list(names), 'livsmedel_id': list(categories)})
    by_rule = is_liquid(df).to_numpy()
    by_unit = pd.Series(list(units)).astype(str).str.strip().str.lower().eq('l').to_numpy()
    return list(by_rule | by_unit)


BARCODE_DTYPES = {
    'source_barcode_or_article_id': str,
    'gtin': str,
    'gtin_barcode': str,
}


def resolve_input_path(path, default_subfolder='data'):
    """Resolves input file path, checking given path, default subfolder, or root."""
    if os.path.exists(path):
        return path
    candidate = os.path.join(default_subfolder, path)
    if os.path.exists(candidate):
        return candidate
    base_candidate = os.path.basename(path)
    if os.path.exists(base_candidate):
        return base_candidate
    return path


def ensure_dir(filepath):
    """Ensures parent directory for a given file exists."""
    dirname = os.path.dirname(filepath)
    if dirname:
        os.makedirs(dirname, exist_ok=True)


def load_raw_items(path='data/food-items-all.csv'):
    """Loads the raw receipt CSV and normalizes column headers."""
    actual_path = resolve_input_path(path, 'data')
    print(f"Loading dataset from: {actual_path}")
    try:
        df = pd.read_csv(
            actual_path, sep=None, engine='python', encoding='utf-8-sig', dtype=BARCODE_DTYPES
        )
    except Exception:
        df = pd.read_csv(actual_path, dtype=BARCODE_DTYPES)

    df.columns = df.columns.str.strip().str.replace('\ufeff', '')
    return df


def load_food_items(path='data/food-items-all.csv'):
    """
    Reads the raw receipt dataset and excludes rows whose category
    (livsmedel_id / category_id) belongs to NON_FOOD_CATEGORIES.
    Logs the number of rows, spend (SEK), and weight dropped.
    """
    df = load_raw_items(path)

    cat_col = next(
        (c for c in ['livsmedel_id', 'category_id', 'Category_ID', 'category'] if c in df.columns),
        None,
    )
    if cat_col is None:
        return df

    cats = df[cat_col].astype(str).str.strip()
    mask_drop = cats.isin(NON_FOOD_CATEGORIES)

    n_dropped = int(mask_drop.sum())
    price_col = next((c for c in ['line_price_sek', 'price', 'price_sek'] if c in df.columns), None)
    dropped_spend = (
        float(pd.to_numeric(df.loc[mask_drop, price_col], errors='coerce').fillna(0.0).sum())
        if price_col is not None
        else 0.0
    )

    if 'estimated_total_weight_kg' in df.columns:
        dropped_weight = float(
            pd.to_numeric(df.loc[mask_drop, 'estimated_total_weight_kg'], errors='coerce').fillna(0.0).sum()
        )
    else:
        qty_col = next((c for c in ['quantity', 'Quantity', 'qty'] if c in df.columns), None)
        unit_col = next((c for c in ['unit', 'Unit'] if c in df.columns), None)
        if qty_col is not None and unit_col is not None:
            qty_vals = pd.to_numeric(df.loc[mask_drop, qty_col], errors='coerce').fillna(0.0)
            is_kg = df.loc[mask_drop, unit_col].astype(str).str.strip().str.lower().eq('kg')
            dropped_weight = float(qty_vals.where(is_kg, 0.0).sum())
        else:
            dropped_weight = 0.0

    print(
        f"Excluded {n_dropped} non-food rows ({', '.join(NON_FOOD_CATEGORIES)}): "
        f"{dropped_spend:.2f} SEK, {dropped_weight:.2f} kg (kg-unit weight)"
    )

    df = df.loc[~mask_drop].copy()

    if EXCLUDE_LIQUIDS:
        liq = is_liquid(df, cat_col=cat_col)
        print(f"Solid-only mode: excluded {int(liq.sum())} liquid rows")
        df = df.loc[~liq].copy()

    return df

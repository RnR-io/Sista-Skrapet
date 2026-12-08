"""
lagom_mat/estimates.py
----------------------
One row per household and week, for the card and for the effect test. Combines:
  - the pipeline's item output (pipeline/food-items-with-weights.csv), solid food only,
    with the Method A waste rate per category (imported from estimate_waste_cost.py)
  - the household's bin logs (experiment/bin_logs.csv)
  - the phase of each week (experiment/truth_household_week.csv)

receipt_*      purchased weight x Method A rate (receipts alone)
bin_total_kg   logged bag volume x density (whole bag)
edible_logged_kg  edible food logged on its own
kronor and CO2e for the card use the household's own category mix from the receipts.
"""
import os

import pandas as pd

from data_loading import is_liquid_lines
from estimate_waste_cost import CATEGORY_WASTE_RATES, CATEGORY_NAMES
from lagom_mat.nudge import DENSITY_KG_PER_L


def household_week(out):
    it = pd.read_csv(os.path.join(out, 'pipeline', 'food-items-with-weights.csv'), low_memory=False)
    it = it[[not x for x in is_liquid_lines(it['raw_name'], it['unit'], it['category_id'])]].copy()
    it['rate'] = it['category_id'].map(CATEGORY_WASTE_RATES).fillna(0.0)
    it['w_kg'] = it['estimated_total_weight_kg'] * it['rate']
    it['w_sek'] = it['price_num'] * it['rate']
    it['w_co2'] = it['co2_num'] * it['rate']
    key = ['household_id', 'arm', 'week']
    g = it.groupby(key).agg(spend_sek=('price_num', 'sum'), purchased_kg=('estimated_total_weight_kg', 'sum'),
                            receipt_waste_kg=('w_kg', 'sum'), receipt_waste_sek=('w_sek', 'sum'),
                            receipt_waste_co2e=('w_co2', 'sum')).reset_index()
    cat = it.groupby(key + ['category_id']).agg(sek=('price_num', 'sum'), w_sek=('w_sek', 'sum')).reset_index()
    worst = (cat.sort_values('w_sek', ascending=False).groupby(key).head(1)[key + ['category_id']]
             .rename(columns={'category_id': 'top_waste_category_id'}))
    worst['top_waste_category'] = worst['top_waste_category_id'].map(CATEGORY_NAMES)
    top_w = (cat[cat.w_sek > 0].sort_values('w_sek', ascending=False).groupby(key)
             .apply(lambda d: '|'.join(f"{c}:{v:.2f}" for c, v in zip(d['category_id'].head(3), d['w_sek'].head(3))),
                    include_groups=False).rename('top_waste_categories').reset_index())
    g = g.merge(worst, on=key).merge(top_w, on=key, how='left')
    g['sek_per_kg_waste'] = g['receipt_waste_sek'] / g['receipt_waste_kg']
    g['co2e_per_kg_waste'] = g['receipt_waste_co2e'] / g['receipt_waste_kg']
    ph = pd.read_csv(os.path.join(out, 'experiment', 'truth_household_week.csv'))[['household_id', 'week', 'phase']]
    b = pd.read_csv(os.path.join(out, 'experiment', 'bin_logs.csv'))
    b['bin_total_kg'] = b['bag_quarters_total'] / 4 * b['bag_litres'] * DENSITY_KG_PER_L
    g = g.merge(ph, on=['household_id', 'week']).merge(
        b[['household_id', 'week', 'bags', 'bag_quarters_total', 'bin_total_kg', 'edible_logged_kg']],
        on=['household_id', 'week'], how='left').sort_values(['household_id', 'week'])
    g.to_csv(os.path.join(out, 'experiment', 'household_week.csv'), index=False, float_format='%.4f')
    return g

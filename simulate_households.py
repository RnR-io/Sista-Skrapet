"""
simulate_households.py
----------------------
Simulated validation of the Sista Skrapet pipeline.

Generates synthetic households with receipts and entry-survey answers, records
the TRUE weight, shelf life and waste of every item, runs the unchanged
pipeline on the synthetic receipts, and compares the pipeline's estimates with
the known truth. It also writes a hand-off package for MC Matklok (expiry
notifications and weekly waste estimates per household) that their nudge
simulator can use.

EVERYTHING WRITTEN BY THIS SCRIPT IS SIMULATED DATA. It tests whether the
pipeline runs end to end and how well it recovers known inputs under stated
assumptions. It is not evidence about real households.

Design choices
--------------
* Receipt lines are resampled from the real dataset (names, units, prices,
  CO2e, categories), so the receipts look like real ones, including the
  awkward product names that the weight estimator has to parse.
* Truth is generated INDEPENDENTLY of the pipeline's assumptions, otherwise the
  test is circular:
    - true package sizes come from a stricter name parser (multipacks, cl) and,
      where the name gives no size, from the category piece weight with a
      random bias per category and per product;
    - true shelf life varies around the category baseline per item;
    - true avoidable waste comes from a household-level model (planning habits,
      household size, item shelf life), calibrated to the national figure of
      16 kg avoidable food waste per person and year (Naturvardsverket 2024).
      It does not use the Method A or Method B rates.
* Households and entry-survey answers follow Hugo's Lagom Mat simulator
  (household mix for Hjorthagen-Vartahamnen, motives, under-reporting factor
  0.6, question wording). Exit-survey answers depend on the nudge response and
  are left to that simulator.

Usage
-----
    python simulate_households.py                    # 200 households, 12 weeks
    python simulate_households.py --households 400 --weeks 12 --seed 7
    python simulate_households.py --kg-per-person-week 7.3 # low end of the researched range, solid food
    python simulate_households.py --households 120 --weeks 8 --card-weeks 4   # with the Lagom Mat card

Solid food only: liquids (milk, plant drinks, juice, water, soft drinks; data_loading.is_liquid_lines)
are bought and appear on the receipts, but they are not part of the waste truth, the
validation or the purchase target, because the experiment only counts solid food.
For the full experiment (cards, effect test, repeated trials) use run_lagom_mat.py.

Outputs (all under --out, default sim_output/)
-------
    receipts/synthetic_receipts.csv      pipeline input, same schema as food-items-all.csv
    truth/line_truth.csv                 true weight, shelf life and waste per line
    truth/households.csv                 household attributes (size, arm, motive, ...)
    survey/entry_survey.csv              simulated entry-survey answers
    pipeline/...                         unchanged pipeline outputs on the synthetic data
    validation/*.csv, validation/summary.md
    handoff_mc_matklok/expiry_notifications.csv
    handoff_mc_matklok/household_weekly_estimates.csv
    handoff_mc_matklok/parameters_for_simulator.csv
"""

import argparse
import os
import re
import uuid

import numpy as np
import pandas as pd

from data_loading import load_raw_items, ensure_dir, NON_FOOD_CATEGORIES, is_liquid_lines
from process_food_items import process_food_items_dataset
from estimate_item_weights import estimate_food_item_weights
from estimate_waste_cost import estimate_waste_cost, CATEGORY_NAMES

# ---------------------------------------------------------------------------
# Assumptions (all can be changed; sources in comments)
# ---------------------------------------------------------------------------

# Household mix, Hjorthagen-Vartahamnen 2025 (share of PERSONS by type), from
# Hugo's Lagom Mat simulator (Stockholms stad, Personer i hushall 2025, SCB).
# Order: single parent, single no kids, couple with kids, couple no kids,
# other with kids, other no kids.
PERSON_SHARES = [8.9, 19.3, 45.2, 20.2, 2.8, 3.7]
TYPES = [(1, True), (1, False), (2, True), (2, False), (3, True), (2.5, False)]
KIDS = [(1, 41 / 101), (2, 43 / 101), (3, 13 / 101), (4, 4 / 101)]  # SCB 2021
# Waste per person relative to a 2-person household (Finnish measurements, via Hugo's tool)
PER_PERSON_WASTE = {1: 36.6 / 25.2, 2: 1.0, 3: 25.7 / 25.2, 4: 23.7 / 25.2}
MOTIVES = [('money', 0.4), ('climate', 0.3), ('both', 0.3)]  # assumption in Hugo's tool

AVOIDABLE_KG_PER_PERSON_YEAR = 16.0   # Naturvardsverket 2024 (matsvinn)
SURVEY_UNDER_REPORTING = 0.6          # Hugo's tool: people report 60% of real waste

# Inedible share of purchased mass (peel, bones, shells, coffee grounds).
# Assumption, only used for the "whole bag" truth column, not for validation.
INEDIBLE_SHARE = {
    'CAT_6': 0.05, 'CAT_7': 0.20, 'CAT_17': 0.15, 'CAT_18': 0.05,
    'CAT_20': 0.30, 'CAT_21': 0.12, 'CAT_23': 0.80,
}

# Category shelf-life baselines and piece weights as used by the pipeline
# (copied from process_food_items.py and estimate_item_weights.py, read-only).
SHELF_LIFE_DAYS = {
    'CAT_0': 180, 'CAT_1': 14, 'CAT_2': 10, 'CAT_3': 90, 'CAT_4': 180, 'CAT_5': 120,
    'CAT_6': 7, 'CAT_7': 7, 'CAT_8': 30, 'CAT_9': 180, 'CAT_10': 14, 'CAT_11': 180,
    'CAT_12': 10, 'CAT_13': 180, 'CAT_14': 21, 'CAT_15': 365, 'CAT_16': 365,
    'CAT_17': 14, 'CAT_18': 5, 'CAT_19': 14, 'CAT_20': 4, 'CAT_21': 21, 'CAT_22': 60,
    'CAT_23': 365,
}
PIECE_WEIGHT_KG = {
    'CAT_0': 0.40, 'CAT_1': 0.50, 'CAT_2': 0.25, 'CAT_3': 0.20, 'CAT_4': 0.50,
    'CAT_5': 0.15, 'CAT_6': 0.25, 'CAT_7': 0.30, 'CAT_8': 0.50, 'CAT_9': 1.00,
    'CAT_10': 0.30, 'CAT_11': 0.75, 'CAT_12': 1.00, 'CAT_13': 0.20, 'CAT_14': 0.40,
    'CAT_15': 1.00, 'CAT_16': 0.50, 'CAT_17': 0.35, 'CAT_18': 0.50, 'CAT_19': 0.40,
    'CAT_20': 0.40, 'CAT_21': 0.45, 'CAT_22': 0.30, 'CAT_23': 0.10,
}

# Spread of the true values around the pipeline's assumptions (log-normal sd)
SD_CATEGORY_PIECE_BIAS = 0.25   # whole category's typical piece weight is off by ~25%
SD_PRODUCT_PIECE = 0.35         # individual products vary around their category
SD_SHELF_LIFE = 0.35            # item shelf life varies around the category baseline
SD_HOUSEHOLD_LEVEL = 0.60       # spread of waste between households (Hugo: sigmaHH)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def true_package_kg(name):
    """Stricter parser than the pipeline's: handles multipacks and centilitres."""
    if not isinstance(name, str):
        return None
    t = name.lower().replace(',', '.')
    unit_kg = {'kg': 1.0, 'g': 0.001, 'l': 1.0, 'dl': 0.1, 'cl': 0.01, 'ml': 0.001}
    m = re.search(r'(\d+)\s*[x*]\s*(\d+(?:\.\d+)?)\s*(kg|g|l|dl|cl|ml)\b', t)
    if m:
        return int(m.group(1)) * float(m.group(2)) * unit_kg[m.group(3)]
    m = re.search(r'(\d+(?:\.\d+)?)\s*(kg|g|l|dl|cl|ml)\b', t)
    if m:
        kg = float(m.group(1)) * unit_kg[m.group(2)]
        return kg if 0.005 <= kg <= 10 else None   # ignore obvious recording errors
    return None


def lognormal(rng, sd, size=None):
    """Mean-one log-normal multiplier."""
    return np.exp(rng.normal(0, sd, size) - sd * sd / 2)


def draw_households(rng, n):
    persons = np.array(PERSON_SHARES)
    mean_kids = sum(k * p for k, p in KIDS)
    hh_weights = persons / np.array([a + (mean_kids if kids else 0) for a, kids in TYPES])
    hh_weights /= hh_weights.sum()
    rows = []
    for i in range(n):
        t = rng.choice(len(TYPES), p=hh_weights)
        adults, kids = TYPES[t]
        adults = int(rng.choice([2, 3])) if adults == 2.5 else int(adults)
        n_kids = int(rng.choice([k for k, _ in KIDS], p=[p for _, p in KIDS])) if kids else 0
        z = rng.normal()
        rows.append({
            'household_id': f'HH{i + 1:04d}',
            'household_type': t,
            'size': adults + n_kids,
            'waste_level_z': z,                       # >0 wastes more than similar households
            'motive': rng.choice([m for m, _ in MOTIVES], p=[p for _, p in MOTIVES]),
            'arm': 'card' if i % 2 == 0 else 'control',
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Main simulation
# ---------------------------------------------------------------------------

def simulate(n_households=200, weeks=12, kg_per_person_week=9.7, seed=42,
             real_csv='data/food-items-all.csv', out='sim_output', card_weeks=0,
             scenario='central', buy_less=0.5):
    """
    kg_per_person_week is SOLID food bought per person and week (liquids excluded).
    card_weeks > 0 turns on the Lagom Mat experiment: the last card_weeks weeks are card
    weeks, households in the card arm respond to the card (lagom_mat/nudge.py), and bin
    logs and follow-up surveys are written to experiment/.
    buy_less: share of the food a household no longer wastes that it also no longer buys.
    """
    rng = np.random.default_rng(seed)
    paths = {k: os.path.join(out, k) for k in
             ['receipts', 'truth', 'survey', 'pipeline', 'validation', 'handoff_mc_matklok', 'experiment']}
    for p in paths.values():
        os.makedirs(p, exist_ok=True)

    # --- 1. Template lines from the real receipts -------------------------
    real = load_raw_items(real_csv)
    real['quantity'] = pd.to_numeric(real['quantity'], errors='coerce')
    real['line_price_sek'] = pd.to_numeric(real['line_price_sek'], errors='coerce')
    real['co2e_kg'] = pd.to_numeric(real['co2e_kg'], errors='coerce')
    real['livsmedel_id'] = real['livsmedel_id'].astype(str).str.strip()
    unit = real['unit'].astype(str).str.lower().str.strip()
    ok = (real['quantity'] > 0) & (real['line_price_sek'] > 0) & real['co2e_kg'].notna()
    ok &= ((unit == 'kg') & (real['quantity'] <= 5)) | ((unit != 'kg') & (real['quantity'] <= 12))
    templates = real[ok].reset_index(drop=True)
    templates['unit_l'] = templates['unit'].astype(str).str.lower().str.strip()
    templates['is_nonfood'] = templates['livsmedel_id'].isin(NON_FOOD_CATEGORIES)
    templates['is_liquid'] = is_liquid_lines(templates['raw_name'], templates['unit'], templates['livsmedel_id'])
    templates['is_solid_food'] = ~templates['is_nonfood'] & ~templates['is_liquid']

    # True unit weight per product (consistent across all its purchases)
    cat_bias = {c: float(lognormal(rng, SD_CATEGORY_PIECE_BIAS)) for c in PIECE_WEIGHT_KG}
    true_unit = {}
    truth_source = {}
    for name, cat in templates[['raw_name', 'livsmedel_id']].drop_duplicates('raw_name').itertuples(index=False):
        parsed = true_package_kg(name)
        if parsed is not None:
            true_unit[name], truth_source[name] = parsed, 'size in name'
        else:
            base = PIECE_WEIGHT_KG.get(cat, 0.30)
            true_unit[name] = base * cat_bias.get(cat, 1.0) * float(lognormal(rng, SD_PRODUCT_PIECE))
            truth_source[name] = 'drawn around category piece weight'

    def line_true_kg(row):
        if row['unit_l'] == 'kg':
            return row['quantity']
        return row['quantity'] * true_unit[row['raw_name']]

    templates['true_kg'] = templates.apply(line_true_kg, axis=1)
    templates.loc[templates['is_nonfood'], 'true_kg'] = 0.0
    template_idx = np.arange(len(templates))

    # --- 2. Households, shopping trips and receipt lines -------------------
    hh = draw_households(rng, n_households)
    response, red_of = None, {}
    if card_weeks > 0:
        from lagom_mat.nudge import simulate_response, params as nudge_params
        nudge_p = nudge_params(scenario)
        response = simulate_response(hh, weeks, card_weeks, rng, nudge_p)
        red_of = {(r.household_id, r.week): r.reduction for r in response.itertuples(index=False)}
    arm_of = dict(zip(hh['household_id'], hh['arm']))
    # expected avoidable share of solid purchases, used to turn a cut in waste into a cut in shopping
    avoid_share = AVOIDABLE_KG_PER_PERSON_YEAR / 52.0 / kg_per_person_week
    start = pd.Timestamp('2026-01-05')   # a Monday
    lines = []
    for h in hh.itertuples(index=False):
        for w in range(weeks):
            target = kg_per_person_week * h.size * float(lognormal(rng, 0.30))
            # expected value, not whole products, so the cut is not exaggerated
            target *= 1 - buy_less * red_of.get((h.household_id, w + 1), 0.0) * avoid_share
            n_trips = 1 + rng.poisson(1.0)
            days = np.sort(rng.choice(7, size=n_trips, replace=n_trips > 7))
            for d in days:
                receipt_id = str(uuid.UUID(int=int(rng.integers(0, 2 ** 63)) << 64 | int(rng.integers(0, 2 ** 63))))
                ts = start + pd.Timedelta(days=7 * w + int(d), hours=int(rng.integers(9, 21)),
                                          minutes=int(rng.integers(0, 60)))
                bought = 0.0
                while bought < target / n_trips:
                    t = templates.iloc[int(rng.choice(template_idx))]
                    bought += t['true_kg'] if t['is_solid_food'] else 0.0   # target is solid food
                    lines.append({
                        'household_id': h.household_id, 'week': w + 1, 'receipt_id': receipt_id,
                        'transaction_date': ts.strftime('%Y-%m-%d %H:%M:%S'), 'template': t,
                    })

    rec_rows, truth_rows = [], []
    hh_idx = hh.set_index('household_id')
    for ln in lines:
        t, hid = ln['template'], ln['household_id']
        item_id = str(uuid.UUID(int=int(rng.integers(0, 2 ** 63)) << 64 | int(rng.integers(0, 2 ** 63))))
        cat = t['livsmedel_id']
        rec_rows.append({
            'item_id': item_id, 'receipt_id': ln['receipt_id'],
            'transaction_date': ln['transaction_date'], 'store_name': t['store_name'],
            'receipt_source': 'simulated', 'synthetic_household': 'true',
            'raw_name': t['raw_name'], 'quantity': t['quantity'], 'unit': t['unit'],
            'line_price_sek': t['line_price_sek'], 'discount_sek': 0, 'is_food': str(not t['is_nonfood']).lower(),
            'source_barcode_or_article_id': t.get('source_barcode_or_article_id'),
            'livsmedel_id': cat, 'product_catalog_id': t.get('product_catalog_id'),
            'mapping_confidence': t.get('mapping_confidence'), 'classification_method': t.get('classification_method'),
            'data_lost': 'false', 'co2e_kg': t['co2e_kg'], 'rise_version': t.get('rise_version'),
            'household_id': hid, 'week': ln['week'], 'arm': arm_of[hid],
        })
        base_days = SHELF_LIFE_DAYS.get(cat, 14)
        truth_rows.append({
            'item_id': item_id, 'household_id': hid, 'week': ln['week'], 'category_id': cat,
            'is_nonfood': t['is_nonfood'], 'is_liquid': t['is_liquid'], 'transaction_date': ln['transaction_date'],
            'true_weight_kg': t['true_kg'],
            'true_weight_source': 'unit kg' if t['unit_l'] == 'kg' else truth_source[t['raw_name']],
            'true_shelf_life_days': 0 if t['is_nonfood'] else max(1.0, base_days * float(lognormal(rng, SD_SHELF_LIFE))),
            'price_sek': t['line_price_sek'], 'co2e_kg': t['co2e_kg'],
            'hh_size': hh_idx.loc[hid, 'size'], 'hh_z': hh_idx.loc[hid, 'waste_level_z'],
        })
    receipts = pd.DataFrame(rec_rows)
    truth = pd.DataFrame(truth_rows)

    # --- 3. True avoidable waste (independent of Method A and B) ----------
    food = ~truth['is_nonfood'] & ~truth['is_liquid']   # solid food only; liquids are poured away
    size_mult = truth['hh_size'].clip(upper=4).map(PER_PERSON_WASTE)
    lin = (1.0 * np.log(7.0 / truth['true_shelf_life_days'].clip(lower=1))
           + SD_HOUSEHOLD_LEVEL * truth['hh_z'] + np.log(size_mult)
           + rng.normal(0, 0.5, len(truth)))
    partial = rng.beta(2, 2, len(truth))            # share of an item thrown away if it is wasted
    u = rng.random(len(truth))
    person_years = hh['size'].sum() * weeks / 52.0
    target_kg = AVOIDABLE_KG_PER_PERSON_YEAR * person_years

    def total_waste(a):
        p = 1 / (1 + np.exp(-(a + lin)))
        return float((truth['true_weight_kg'] * (u < p) * partial)[food].sum())

    lo, hi = -15.0, 10.0
    for _ in range(60):                                # calibrate to the national figure
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if total_waste(mid) < target_kg else (lo, mid)
    p = 1 / (1 + np.exp(-((lo + hi) / 2 + lin)))
    truth['true_wasted_share'] = np.where(food, (u < p) * partial, 0.0)
    if card_weeks > 0:   # households in the card arm waste less in card weeks
        red = np.array([red_of.get((h, w), 0.0) for h, w in zip(truth['household_id'], truth['week'])])
        truth['true_wasted_share'] = np.clip(truth['true_wasted_share'] * (1 - red), 0, 1)
    truth['true_avoidable_waste_kg'] = truth['true_weight_kg'] * truth['true_wasted_share']
    truth['true_inedible_kg'] = np.where(food, truth['true_weight_kg'] * truth['category_id'].map(INEDIBLE_SHARE).fillna(0.0), 0.0)
    truth['true_waste_sek'] = truth['price_sek'] * truth['true_wasted_share']
    truth['true_waste_co2e_kg'] = truth['co2e_kg'] * truth['true_wasted_share']

    receipts.to_csv(os.path.join(paths['receipts'], 'synthetic_receipts.csv'), index=False)
    truth.drop(columns=['hh_z']).to_csv(os.path.join(paths['truth'], 'line_truth.csv'), index=False)

    # Household truth per week
    weekly_true = truth[food].groupby('household_id').agg(
        true_purchased_kg=('true_weight_kg', 'sum'), true_avoidable_waste_kg=('true_avoidable_waste_kg', 'sum'))
    hh = hh.merge(weekly_true, on='household_id', how='left')
    hh['true_avoidable_waste_kg_per_week'] = hh['true_avoidable_waste_kg'] / weeks
    hh.to_csv(os.path.join(paths['truth'], 'households.csv'), index=False)

    # --- 3b. Lagom Mat experiment: response, bin logs, follow-up surveys ---
    if card_weeks > 0:
        from lagom_mat.nudge import make_bin_logs, make_followup_surveys
        ex = paths['experiment']
        thw = (truth[food].groupby(['household_id', 'week'], as_index=False)
               .agg(true_avoidable_kg=('true_avoidable_waste_kg', 'sum'), true_inedible_kg=('true_inedible_kg', 'sum'),
                    true_waste_sek=('true_waste_sek', 'sum'), true_purchased_kg=('true_weight_kg', 'sum')))
        thw = thw.merge(response, on=['household_id', 'week'], how='right').fillna(
            {'true_avoidable_kg': 0.0, 'true_inedible_kg': 0.0, 'true_waste_sek': 0.0, 'true_purchased_kg': 0.0})
        thw = thw.merge(hh[['household_id', 'arm', 'size']], on='household_id')
        thw.to_csv(os.path.join(ex, 'truth_household_week.csv'), index=False)
        make_bin_logs(thw, response, rng).to_csv(os.path.join(ex, 'bin_logs.csv'), index=False)
        wk_s, exit_s = make_followup_surveys(hh, response, rng, nudge_p)
        wk_s.to_csv(os.path.join(paths['survey'], 'weekly_checkin.csv'), index=False)
        exit_s.to_csv(os.path.join(paths['survey'], 'exit_survey.csv'), index=False)

    # --- 4. Entry survey (Hugo's questions and answer logic) --------------
    s_rows = []
    for h in hh.itertuples(index=False):
        rep = h.true_avoidable_waste_kg_per_week * SURVEY_UNDER_REPORTING * float(lognormal(rng, 0.4))
        freq = 0 if rep < 0.12 else 1 if rep < 0.3 else 2 if rep < 0.7 else 3
        perceived = h.waste_level_z * 0.5 + rng.normal() * 0.8 - 0.5
        comp = 0 if perceived < -0.43 else 2 if perceived > 0.43 else 1
        s_rows.append({
            'household_id': h.household_id, 'arm': h.arm,
            'how_often_food_in_bin': ['Rarely', 'About once a week', '2 to 3 times a week', 'Almost every day'][freq],
            'how_often_code': freq,
            'compared_with_similar_households': ['Less', 'About the same', 'More'][comp],
            'main_reason': rng.choice(['Went off before we used it', 'Leftovers forgotten',
                                       'Cooked or served too much', 'Bought too much'], p=[0.35, 0.25, 0.25, 0.15]),
            'motivation': {'money': 'Saving money', 'climate': 'The climate', 'both': 'Both'}[h.motive],
            'self_reported_waste_kg_per_week': round(rep, 3),
        })
    survey = pd.DataFrame(s_rows)
    survey.to_csv(os.path.join(paths['survey'], 'entry_survey.csv'), index=False)

    # --- 5. Run the unchanged pipeline on the synthetic receipts -----------
    rin = os.path.join(paths['receipts'], 'synthetic_receipts.csv')
    pp = paths['pipeline']
    process_food_items_dataset(rin, os.path.join(pp, 'gtin_shelf_life_lookup.csv'),
                               os.path.join(pp, 'category_waste_summary.csv'))
    est, _ = estimate_food_item_weights(rin, os.path.join(pp, 'food-items-with-weights.csv'),
                                        os.path.join(pp, 'category_weight_waste_summary.csv'))
    cost = {}
    for m, key in [('literature', 'A'), ('shelf_life', 'B')]:
        cost[key] = estimate_waste_cost(os.path.join(pp, 'category_weight_waste_summary.csv'),
                                        os.path.join(pp, f'category_waste_cost_method_{key}.csv'),
                                        method=m, shelf_life_csv=os.path.join(pp, 'category_waste_summary.csv'))

    # --- 6. Validation ----------------------------------------------------
    v = truth[food].merge(est[['item_id', 'estimated_total_weight_kg']], on='item_id', how='left')
    for key in ['A', 'B']:
        rates = dict(zip(cost[key]['category_id'], cost[key]['waste_rate']))
        v[f'rate_{key}'] = v['category_id'].map(rates)
        v[f'est_waste_kg_{key}'] = v['estimated_total_weight_kg'] * v[f'rate_{key}']
        v[f'est_waste_sek_{key}'] = v['price_sek'] * v[f'rate_{key}']
        v[f'est_waste_co2e_{key}'] = v['co2e_kg'] * v[f'rate_{key}']
    v['pred_shelf_life_days'] = v['category_id'].map(SHELF_LIFE_DAYS).fillna(14)
    v['expiry_error_days'] = v['pred_shelf_life_days'] - v['true_shelf_life_days']
    v['name'] = v['category_id'].map(CATEGORY_NAMES)

    # 6a. Weight estimation
    v['weight_error_kg'] = v['estimated_total_weight_kg'] - v['true_weight_kg']
    wcat = v.groupby(['category_id', 'name'], as_index=False).agg(
        lines=('item_id', 'count'), true_kg=('true_weight_kg', 'sum'), est_kg=('estimated_total_weight_kg', 'sum'))
    wcat['est_over_true'] = wcat['est_kg'] / wcat['true_kg']
    wsrc = v.groupby('true_weight_source', as_index=False).agg(
        lines=('item_id', 'count'), true_kg=('true_weight_kg', 'sum'), est_kg=('estimated_total_weight_kg', 'sum'),
        median_abs_pct_error=('weight_error_kg', lambda e: float(np.median(np.abs(e) / v.loc[e.index, 'true_weight_kg']) * 100)))
    wsrc['est_over_true'] = wsrc['est_kg'] / wsrc['true_kg']
    wcat.to_csv(os.path.join(paths['validation'], 'weight_by_category.csv'), index=False)
    wsrc.to_csv(os.path.join(paths['validation'], 'weight_by_source.csv'), index=False)

    # 6b. Waste by category
    agg = {'true_waste_kg': ('true_avoidable_waste_kg', 'sum'), 'true_waste_sek': ('true_waste_sek', 'sum'),
           'true_waste_co2e': ('true_waste_co2e_kg', 'sum')}
    for key in ['A', 'B']:
        agg[f'est_waste_kg_{key}'] = (f'est_waste_kg_{key}', 'sum')
        agg[f'est_waste_sek_{key}'] = (f'est_waste_sek_{key}', 'sum')
        agg[f'est_waste_co2e_{key}'] = (f'est_waste_co2e_{key}', 'sum')
    wwc = v.groupby(['category_id', 'name'], as_index=False).agg(**agg)
    for key in ['A', 'B']:
        wwc[f'ratio_kg_{key}'] = wwc[f'est_waste_kg_{key}'] / wwc['true_waste_kg']
    wwc.to_csv(os.path.join(paths['validation'], 'waste_by_category.csv'), index=False)

    # 6c. Expiry prediction
    exp = v.groupby(['category_id', 'name'], as_index=False).agg(
        lines=('item_id', 'count'), predicted_days=('pred_shelf_life_days', 'first'),
        true_median_days=('true_shelf_life_days', 'median'),
        mean_abs_error_days=('expiry_error_days', lambda e: float(np.abs(e).mean())),
        share_notified_after_true_expiry=('expiry_error_days', lambda e: float((e - 1 > 0).mean())))
    exp.to_csv(os.path.join(paths['validation'], 'expiry_error_by_category.csv'), index=False)

    # 6d. Households: can the pipeline rank households by waste?
    hv = v.groupby('household_id', as_index=False).agg(
        true_waste_kg=('true_avoidable_waste_kg', 'sum'), est_waste_kg_A=('est_waste_kg_A', 'sum'),
        est_waste_kg_B=('est_waste_kg_B', 'sum'), true_purchased_kg=('true_weight_kg', 'sum'),
        est_purchased_kg=('estimated_total_weight_kg', 'sum'))
    hv = hv.merge(hh[['household_id', 'size', 'arm']], on='household_id').merge(
        survey[['household_id', 'how_often_code', 'self_reported_waste_kg_per_week']], on='household_id')
    hv.to_csv(os.path.join(paths['validation'], 'household_comparison.csv'), index=False)
    rank = lambda a, b: float(hv[a].rank().corr(hv[b].rank()))
    hv_pp = hv.assign(t=hv['true_waste_kg'] / hv['size'], a=hv['est_waste_kg_A'] / hv['size'],
                      b=hv['est_waste_kg_B'] / hv['size'])
    rank_pp = lambda a, b: float(hv_pp[a].rank().corr(hv_pp[b].rank()))

    # 6e. Survey vs pipeline at group level
    sv = hv.groupby('how_often_code', as_index=False).agg(
        households=('household_id', 'count'),
        true_waste_kg_per_week=('true_waste_kg', lambda s: s.mean() / weeks),
        est_A_kg_per_week=('est_waste_kg_A', lambda s: s.mean() / weeks),
        est_B_kg_per_week=('est_waste_kg_B', lambda s: s.mean() / weeks),
        self_reported_kg_per_week=('self_reported_waste_kg_per_week', 'mean'))
    sv['answer'] = sv['how_often_code'].map(dict(enumerate(
        ['Rarely', 'About once a week', '2 to 3 times a week', 'Almost every day'])))
    sv.to_csv(os.path.join(paths['validation'], 'survey_vs_estimates.csv'), index=False)

    # --- 7. Hand-off package for MC Matklok -------------------------------
    hand = paths['handoff_mc_matklok']
    note = v.merge(receipts[['item_id', 'raw_name']], on='item_id')
    note['purchase_date'] = pd.to_datetime(note['transaction_date']).dt.date
    note['predicted_expiry_date'] = (pd.to_datetime(note['transaction_date'])
                                     + pd.to_timedelta(note['pred_shelf_life_days'], unit='D')).dt.date
    note['notify_on'] = (pd.to_datetime(note['predicted_expiry_date']) - pd.Timedelta(days=1)).dt.date
    note[['household_id', 'item_id', 'raw_name', 'category_id', 'name', 'purchase_date',
          'predicted_expiry_date', 'notify_on']].rename(columns={'name': 'category_name'}).sort_values(
        ['household_id', 'notify_on']).to_csv(os.path.join(hand, 'expiry_notifications.csv'), index=False)

    wk = v.groupby(['household_id', 'week'], as_index=False).agg(
        purchased_kg_est=('estimated_total_weight_kg', 'sum'), spend_sek=('price_sek', 'sum'),
        **{f'{c}_{k}': (f'{c}_{k}', 'sum') for k in ['A', 'B']
           for c in ['est_waste_kg', 'est_waste_sek', 'est_waste_co2e']})
    wk = hh[['household_id', 'arm', 'size', 'motive']].merge(wk, on='household_id')
    wk.round(3).to_csv(os.path.join(hand, 'household_weekly_estimates.csv'), index=False)

    # Per-kg figures for Hugo's simulator, from the pipeline on the REAL data
    params = []
    here = os.path.dirname(os.path.abspath(__file__))
    real_summary = os.path.join(here, 'output', 'category_weight_waste_summary.csv')
    if os.path.exists(real_summary):
        for m, key in [('literature', 'A'), ('shelf_life', 'B')]:
            c = estimate_waste_cost(real_summary, None, method=m, shelf_life_csv=os.path.join(here, 'output', 'category_waste_summary.csv'))
            params.append({'method': key, 'source': 'real receipts (44,322 food lines)',
                           'kr_per_kg_waste': c['waste_spend_sek'].sum() / c['waste_kg'].sum(),
                           'kg_co2e_per_kg_waste': c['waste_co2e_kg'].sum() / c['waste_kg'].sum(),
                           'replaces_in_lagom_mat_simulator': 'krPerKg = 700/16 and co2PerKg = 19/16'})
    pd.DataFrame(params).round(3).to_csv(os.path.join(hand, 'parameters_for_simulator.csv'), index=False)

    # --- 8. Summary -------------------------------------------------------
    tot = lambda col: float(v[col].sum())
    true_w, est_w = tot('true_weight_kg'), tot('estimated_total_weight_kg')
    tw = tot('true_avoidable_waste_kg')
    lines_md = [
        '# Simulated validation of the Sista Skräpet pipeline',
        '',
        '**All data here is simulated.** It shows whether the pipeline runs end to end and how well it',
        'recovers known inputs under the stated assumptions. It is not evidence about real households.',
        '',
        f'Settings: {n_households} households, {weeks} weeks ({card_weeks} with the Lagom Mat card), '
        f'{kg_per_person_week} kg solid food bought per person per week, seed {seed}. '
        'Liquids (milk, plant drinks, juice, water, soft drinks) are bought but left out of the waste truth and validation.',
        f'Receipt lines: {len(receipts):,} ({int(food.sum()):,} food lines). True avoidable waste calibrated to '
        f'{AVOIDABLE_KG_PER_PERSON_YEAR:g} kg per person per year.',
        '',
        '## 1. Weight estimation',
        f'- Total purchased mass: estimated {est_w:,.0f} kg vs true {true_w:,.0f} kg '
        f'(estimate/true = {est_w / true_w:.3f}).',
    ]
    for r in wsrc.itertuples(index=False):
        lines_md.append(f'- {r.true_weight_source}: {r.lines:,} lines, estimate/true = {r.est_over_true:.3f}, '
                        f'median line error {r.median_abs_pct_error:.0f}%.')
    worst = wcat.assign(d=(wcat['est_over_true'] - 1).abs()).sort_values('d', ascending=False).head(3)
    lines_md.append('- Largest category errors: ' + '; '.join(
        f'{r.name} {r.est_over_true:.2f}' for r in worst.itertuples(index=False)) + '. These mostly reflect the '
        f'random bias assumed per category (log-sd {SD_CATEGORY_PIECE_BIAS}), so read them as an illustration of how '
        'wrong piece weights propagate, not as measured errors.')
    lines_md += ['', '## 2. Waste estimates (Method A and B vs true avoidable waste)']
    for key in ['A', 'B']:
        e = tot(f'est_waste_kg_{key}')
        lines_md.append(
            f'- Method {key}: {e:,.0f} kg vs true {tw:,.0f} kg (ratio {e / tw:.2f}); '
            f'{tot(f"est_waste_sek_{key}"):,.0f} SEK vs {tot("true_waste_sek"):,.0f} SEK; '
            f'{e / est_w * 100:.1f}% of purchased mass vs true {tw / true_w * 100:.1f}%.')
        lines_md.append(
            f'  Cost per kg of waste: {tot(f"est_waste_sek_{key}") / e:.1f} SEK/kg vs true '
            f'{tot("true_waste_sek") / tw:.1f} SEK/kg.')
    be = tw / person_years / (tot('est_waste_kg_A') / est_w) / 52
    lines_md.append(f'- Method A would match the national avoidable-waste figure only if households bought about '
                    f'{be:.1f} kg of food per person per week. The level of the waste estimate therefore depends '
                    f'on how much food households buy, which the receipts alone cannot confirm.')
    lines_md += ['', '## 3. Ranking households (what nudges need)',
                 f'- Rank correlation, true vs estimated waste per household: Method A {rank("true_waste_kg", "est_waste_kg_A"):.2f}, '
                 f'Method B {rank("true_waste_kg", "est_waste_kg_B"):.2f}.',
                 f'- Per person (removes household size): Method A {rank_pp("t", "a"):.2f}, Method B {rank_pp("t", "b"):.2f}.',
                 '- Category rates follow purchases, not habits, so the pipeline mostly ranks households by how much',
                 '  they buy. Household-level feedback needs measured waste (the bag) or app input, not receipts alone.',
                 '', '## 4. Expiry prediction',
                 f'- Assumes true shelf life varies around the category baseline (log-sd {SD_SHELF_LIFE}); notifications are sent 1 day before the predicted date.',
                 f'- Mean absolute error {float(np.abs(v["expiry_error_days"]).mean()):.1f} days over all food lines (dominated by long-life goods).']
    short = exp[exp['predicted_days'] <= 14].sort_values('predicted_days')
    for r in short.itertuples(index=False):
        lines_md.append(f'- {r.name}: predicted {r.predicted_days} d, true median {r.true_median_days:.1f} d, '
                        f'mean error {r.mean_abs_error_days:.1f} d, {r.share_notified_after_true_expiry * 100:.0f}% of '
                        f'notifications would come after the item had already expired.')
    lines_md += ['', '## 5. Survey vs pipeline (group level)',
                 '| Answer to "How often does food go in the bin?" | Households | True kg/week | Self-reported kg/week | Method A kg/week |',
                 '|---|---|---|---|---|']
    for r in sv.itertuples(index=False):
        lines_md.append(f'| {r.answer} | {r.households} | {r.true_waste_kg_per_week:.2f} | '
                        f'{r.self_reported_kg_per_week:.2f} | {r.est_A_kg_per_week:.2f} |')
    lines_md += ['', '## Files for MC Matklok',
                 '- `handoff_mc_matklok/expiry_notifications.csv`: one predicted expiry date and notification day per item.',
                 '- `handoff_mc_matklok/household_weekly_estimates.csv`: estimated purchases and waste (kg, SEK, CO2e) per household and week, Method A and B.',
                 '- `handoff_mc_matklok/parameters_for_simulator.csv`: SEK and CO2e per kg of waste from the real data, to replace the national averages in the Lagom Mat simulator.',
                 '', ('Card response, bin logs, weekly check-in and exit survey: see experiment/ and survey/ '
                      '(run_lagom_mat.py).' if card_weeks > 0 else
                      'Exit-survey answers and the response to nudges: run with --card-weeks or use run_lagom_mat.py.')]
    with open(os.path.join(paths['validation'], 'summary.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines_md) + '\n')
    print('\n'.join(lines_md))
    return v, hh, survey


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Simulated validation of the Sista Skrapet pipeline.')
    ap.add_argument('--households', type=int, default=200)
    ap.add_argument('--weeks', type=int, default=12)
    ap.add_argument('--kg-per-person-week', type=float, default=9.7,
                    help='SOLID food bought per person per week. 9.7 = 12 kg incl. drinks (range 9-15; '
                         'Livsmedelsverket 2024, SCB 2025) minus liquids, 19 %% of purchased mass in the real receipts')
    ap.add_argument('--card-weeks', type=int, default=0,
                    help='Lagom Mat experiment: number of final weeks with the weekly card (0 = validation only)')
    ap.add_argument('--scenario', default='central', choices=['pessimistic', 'central', 'optimistic'])
    ap.add_argument('--buy-less', type=float, default=0.5)
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--input', default='data/food-items-all.csv')
    ap.add_argument('--out', default='sim_output')
    a = ap.parse_args()
    simulate(a.households, a.weeks, a.kg_per_person_week, a.seed, a.input, a.out,
             a.card_weeks, a.scenario, a.buy_less)

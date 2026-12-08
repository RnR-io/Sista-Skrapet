"""
lagom_mat/compare.py
--------------------
Effect test: does the measured effect of the card match the real (simulated) one?

Per household: log(mean waste in card weeks) minus log(mean waste in baseline weeks).
Card arm vs control arm with Welch's t-test, for four measures of the same households:
truth (avoidable), edible food logged separately, whole bag, receipts only (Method A).
"""
import os

import numpy as np
import pandas as pd
from scipy import stats

MEASURES = [('Truth, avoidable waste', 'true_avoidable_kg'),
            ('Edible food logged separately (0.1 kg)', 'edible_logged_kg'),
            ('Bin logs, whole bag', 'bin_total_kg'),
            ('Receipts only (Method A)', 'receipt_waste_kg')]


def _effect(df, col):
    d = df.dropna(subset=[col])
    # weekly means INCLUDING weeks with 0 kg (the card also works by adding empty weeks);
    # households with a mean of 0 in either phase cannot enter a log ratio and are left out
    m = d.groupby(['household_id', 'arm', 'phase'])[col].mean().unstack('phase').dropna()
    m = m[(m['baseline'] > 0) & (m['card'] > 0)]
    m['y'] = np.log(m['card']) - np.log(m['baseline'])
    y = m['y'].reset_index()
    c, k = y.loc[y.arm == 'card', 'y'], y.loc[y.arm == 'control', 'y']
    diff = c.mean() - k.mean()
    se = np.sqrt(c.var() / len(c) + k.var() / len(k))
    return dict(effect_pct=(np.exp(diff) - 1) * 100, lo_pct=(np.exp(diff - 1.96 * se) - 1) * 100,
                hi_pct=(np.exp(diff + 1.96 * se) - 1) * 100,
                p=stats.ttest_ind(c, k, equal_var=False).pvalue, n_card=len(c), n_control=len(k))


def compare(out):
    hw = pd.read_csv(os.path.join(out, 'experiment', 'household_week.csv'))
    tr = pd.read_csv(os.path.join(out, 'experiment', 'truth_household_week.csv'))
    df = hw.merge(tr[['household_id', 'week', 'true_avoidable_kg']], on=['household_id', 'week'])
    logged = df['bin_total_kg'].notna()
    df.loc[~logged, 'true_avoidable_kg'] = np.nan            # compare the same weeks
    rows = []
    for label, col in MEASURES:
        r = _effect(df, col)
        r['measure'] = label
        rows.append(r)
    res = pd.DataFrame(rows)[['measure', 'effect_pct', 'lo_pct', 'hi_pct', 'p', 'n_card', 'n_control']]
    res.to_csv(os.path.join(out, 'experiment', 'effect_comparison.csv'), index=False, float_format='%.3f')
    return res

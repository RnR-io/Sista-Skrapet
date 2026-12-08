"""
lagom_mat/nudge.py
------------------
How households respond to the weekly Lagom Mat card, week by week. Ported from the
Lagom Mat simulator (MC Matklok, engine.js) so that the whole experiment runs in Python
next to the Sista Skrapet pipeline.

Per household and card week: does it read the card, how strong is its habit, how much
does it cut its avoidable food waste, does it drop out. Plus the bin logs the household
writes and the weekly check-in and exit survey answers.

EVERYTHING HERE IS SIMULATED. The behaviour parameters are assumptions taken from
feedback and nudging studies (Allcott and Rogers 2014; Schultz et al. 2007;
Hartikainen et al. for dropout), set as the simulator's central scenario.
"""
import numpy as np
import pandas as pd

CENTRAL = dict(
    maxEffect=0.12,    # lasting cut in avoidable waste from a plain card, fully engaged household
    salience=0.35,     # extra short-lived effect in a week the card is read (share of maxEffect)
    learnRate=0.6,     # how fast reading builds a habit
    forget=0.30,       # share of the habit lost each week
    openWeek1=0.75,    # chance an average household reads the first card
    fatigue=0.25,      # drop in reading per week (logit units)
    openSpread=1.0,    # household differences in reading (logit sd)
    respSpread=0.6,    # household differences in response (lognormal sd)
    comparison=True,   # compare with own baseline (x1.2)
    tip=True,          # one concrete tip a week (x1.15)
    gainFraming=True,  # "you kept X kr out of the bin"
    headline='kr',     # 'kr', 'co2' or 'both'
    incentive=True,    # 500 + 500 SEK: dropout 7 % instead of 29 % over the study
    attritionBias=True,  # households that ignore the card leave more often
)
SCENARIOS = {
    'pessimistic': dict(maxEffect=0.06, salience=0.2, openWeek1=0.6, fatigue=0.4, forget=0.5),
    'central': {},
    'optimistic': dict(maxEffect=0.20, salience=0.5, openWeek1=0.85, fatigue=0.15, forget=0.15),
}

BAG_LITRES = 10.0        # brown paper food waste bag
DENSITY_KG_PER_L = 0.35  # mixed food waste
MEAS_SD = 0.15           # error of the household's own logging


def params(scenario='central', **overrides):
    p = dict(CENTRAL)
    p.update(SCENARIOS[scenario])
    p.update(overrides)
    return p


def _logistic(x):
    return 1 / (1 + np.exp(-x))


def _lognormal(rng, sd):
    return float(np.exp(rng.normal(0, sd) - sd * sd / 2))


def simulate_response(hh, weeks, card_weeks, rng, p):
    """
    hh: households with household_id, arm, motive. Adds open_bias and resp to hh.
    Returns one row per household and week: phase, read, reduction (share of avoidable
    waste cut), active (still logging).
    """
    hh['open_bias'] = rng.normal(0, p['openSpread'], len(hh))
    hh['resp'] = [_lognormal(rng, p['respSpread']) for _ in range(len(hh))]
    total_drop = 0.07 if p['incentive'] else 0.29
    weekly_hazard = 1 - (1 - total_drop) ** (1 / max(card_weeks, 1))
    feat = (1.2 if p['comparison'] else 1) * (1.15 if p['tip'] else 1)
    first_card = weeks - card_weeks + 1
    rows = []
    for h in hh.itertuples(index=False):
        if p['headline'] == 'both':
            match = 0.5
        elif h.motive == 'both':
            match = 1.0
        else:
            match = 1.0 if (p['headline'] == 'kr') == (h.motive == 'money') else 0.0
        habit, active, read_last, red_last = 0.0, True, True, 0.0
        for w in range(1, weeks + 1):
            if w < first_card:
                rows.append(dict(household_id=h.household_id, week=w, phase='baseline', read=False,
                                 reduction=0.0, active=True))
                continue
            k = w - first_card
            if active:
                hz = weekly_hazard
                if h.arm == 'card' and p['attritionBias']:
                    hz = min(0.9, weekly_hazard * (0.6 if read_last else 1.8))
                if rng.random() < hz:
                    active = False
            read, red = False, 0.0
            if h.arm == 'card':
                z = np.log(p['openWeek1'] / (1 - p['openWeek1'])) + h.open_bias - p['fatigue'] * k + 0.4 * match
                if p['gainFraming'] and red_last > 0.05:
                    z += 0.4
                if not active:
                    z -= 2.5
                read = rng.random() < _logistic(z)
                habit = habit * (1 - p['forget']) + (1.0 if read else 0.0)
                scale = p['maxEffect'] * h.resp * feat * (1 + 0.25 * match)
                red = scale * (1 - np.exp(-p['learnRate'] * habit)) + (p['salience'] * scale if read else 0.0)
                red = float(min(red, 0.9))
            read_last, red_last = read, red
            rows.append(dict(household_id=h.household_id, week=w, phase='card', read=bool(read),
                             reduction=round(red, 4), active=active))
    return pd.DataFrame(rows)


def make_bin_logs(truth_hw, response, rng):
    """
    truth_hw: true solid waste per household and week (avoidable and inedible kg).
    The household logs bags in quarters of a 10 litre bag, and edible food thrown away
    on its own in 0.1 kg steps. Households that dropped out log nothing.
    """
    d = truth_hw if 'active' in truth_hw else truth_hw.merge(
        response[['household_id', 'week', 'active']], on=['household_id', 'week'])
    d = d[d['active']].copy()
    total = d['true_avoidable_kg'] + d['true_inedible_kg']
    err = np.exp(rng.normal(0, MEAS_SD, len(d)) - MEAS_SD ** 2 / 2)
    litres = total / DENSITY_KG_PER_L * err
    d['bag_quarters_total'] = np.maximum(0, np.round(litres / BAG_LITRES * 4)).astype(int)
    d['bags'] = np.ceil(d['bag_quarters_total'] / 4).astype(int)
    d['bag_litres'] = BAG_LITRES
    err2 = np.exp(rng.normal(0, MEAS_SD, len(d)) - MEAS_SD ** 2 / 2)
    d['edible_logged_kg'] = np.round(d['true_avoidable_kg'] * err2, 1)
    return d[['household_id', 'week', 'bags', 'bag_quarters_total', 'bag_litres', 'edible_logged_kg']]


def make_followup_surveys(hh, response, rng, p):
    """Weekly check-in (card weeks) and exit survey. Same answer logic as the simulator."""
    weekly, exit_rows = [], []
    for h in hh.itertuples(index=False):
        r = response[(response.household_id == h.household_id) & (response.phase == 'card')]
        for x in r.itertuples(index=False):
            if x.active and rng.random() < 0.8:
                weekly.append(dict(household_id=h.household_id, arm=h.arm, week=x.week,
                                   read_card=('Yes' if x.read else 'No') if h.arm == 'card' else '',
                                   tried_tip=('Yes' if x.read and rng.random() < 0.55 else 'No') if h.arm == 'card' else '',
                                   minutes_logging=int(max(1, round(rng.normal(4, 1.5))))))
        done = bool(r['active'].iloc[-1]) if len(r) else False
        if rng.random() >= (0.9 if done else 0.3):
            continue
        red = float(r['reduction'].mean()) if h.arm == 'card' else 0.0
        pc = red + 0.15 + rng.normal(0, 0.12)   # people report more change than happened
        row = dict(household_id=h.household_id, arm=h.arm,
                   threw_away_less=['Much less', 'A bit less', 'About the same', 'More'][0 if pc > 0.25 else 1 if pc > 0.08 else 2 if pc > -0.05 else 3])
        if h.arm == 'card':
            share = float(r['read'].mean())
            u = int(round(max(1, min(5, 1.8 + 2 * share + 4 * max(0.0, red) + rng.normal(0, 0.7)))))
            row['read_the_card'] = ['Every week', 'Most weeks', 'Sometimes', 'Never'][0 if share >= 0.85 else 1 if share >= 0.5 else 2 if share > 0 else 3]
            row['usefulness_1_to_5'] = u
            row['helped_most'] = 'Nothing' if share < 0.3 else rng.choice(
                ['The weekly tip', 'Comparison with my own baseline', 'The kr or CO2e number'], p=[0.41, 0.29, 0.30])
            row['keep_the_card'] = 'Yes' if u >= 4 else 'Maybe' if u == 3 else 'No'
        exit_rows.append(row)
    return pd.DataFrame(weekly), pd.DataFrame(exit_rows)

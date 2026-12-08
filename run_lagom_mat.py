"""
run_lagom_mat.py
----------------
The Lagom Mat Phase 2 experiment, simulated end to end on top of the Sista Skrapet
pipeline:

  simulate_households.py --card-weeks N    households, receipts, waste truth, card response,
                                           bin logs, surveys, the unchanged pipeline
  lagom_mat/estimates.py                   one row per household and week (solid food)
  lagom_mat/cards.py                       the weekly card for every card-arm household
  lagom_mat/compare.py                     does each measure detect the card's real effect?

With --trials > 1 the whole chain is repeated and the share of trials in which each
measure detects the effect (p < 0.05, less waste in the card arm) is reported.

EVERYTHING WRITTEN HERE IS SIMULATED DATA.

Usage:
    python run_lagom_mat.py                                  # one trial, 120 households, 4 + 4 weeks;
                                                             # open sim_output/lagom_mat/experiment/trial_viewer.html
    python run_lagom_mat.py --trials 30                      # how often each measure detects the effect
    python run_lagom_mat.py --trials 30 --buy-less 0         # households do not change their shopping
    python run_lagom_mat.py --scenario pessimistic
"""
import argparse
import contextlib
import io
import os

import pandas as pd

from simulate_households import simulate
from lagom_mat.estimates import household_week
from lagom_mat.cards import make_cards
from lagom_mat.compare import compare
from lagom_mat.viewer import build_viewer


def one_trial(out, a, seed, quiet):
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink) if quiet else contextlib.nullcontext():
        simulate(a.households, a.baseline_weeks + a.card_weeks, a.kg_per_person_week, seed, a.input, out,
                 a.card_weeks, a.scenario, a.buy_less)
        household_week(out)
        make_cards(out)
    res = compare(out)
    build_viewer(out)   # experiment/trial_viewer.html
    return res


def main():
    ap = argparse.ArgumentParser(description='Simulated Lagom Mat Phase 2 experiment on the Sista Skrapet pipeline.')
    ap.add_argument('--households', type=int, default=120, help='total, split evenly into card and control')
    ap.add_argument('--baseline-weeks', type=int, default=4)
    ap.add_argument('--card-weeks', type=int, default=4)
    ap.add_argument('--kg-per-person-week', type=float, default=9.7, help='solid food bought per person and week')
    ap.add_argument('--scenario', default='central', choices=['pessimistic', 'central', 'optimistic'])
    ap.add_argument('--buy-less', type=float, default=0.5)
    ap.add_argument('--trials', type=int, default=1)
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--input', default='data/food-items-all.csv')
    ap.add_argument('--out', default='sim_output/lagom_mat')
    a = ap.parse_args()

    rows = []
    for t in range(a.trials):
        out = os.path.join(a.out, f'trial_{t + 1:02d}') if a.trials > 1 else a.out
        res = one_trial(out, a, a.seed + t, quiet=a.trials > 1)
        res['trial'] = t + 1
        rows.append(res)
        if a.trials > 1:
            print(f'trial {t + 1}/{a.trials} done', flush=True)
    allr = pd.concat(rows)
    allr.to_csv(os.path.join(a.out, 'effect_all_trials.csv'), index=False)
    allr['detected'] = (allr['p'] < 0.05) & (allr['effect_pct'] < 0)
    s = (allr.groupby('measure', sort=False)
         .agg(trials=('trial', 'count'), detected_share=('detected', 'mean'), median_effect_pct=('effect_pct', 'median'))
         .reset_index())
    s.to_csv(os.path.join(a.out, 'effect_summary.csv'), index=False, float_format='%.3f')
    print(f'\nLagom Mat experiment, {a.households // 2} households per arm, {a.baseline_weeks} baseline + '
          f'{a.card_weeks} card weeks, scenario {a.scenario}, buy_less {a.buy_less}, {a.trials} trial(s)')
    print(s.to_string(index=False, float_format=lambda v: f'{v:.2f}'))


if __name__ == '__main__':
    main()

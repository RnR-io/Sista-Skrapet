# Lagom Mat experiment on the Sista Skräpet pipeline

**Everything here is simulated data.** It tests whether a Phase 2 trial of the Lagom Mat
weekly card could detect the card's effect with the data the Matklok app would collect,
and produces example cards. It is not evidence about real households.

This folder joins MC Matklok's Lagom Mat simulator (household response to the weekly card)
with Sista Skräpet's simulated validation (`simulate_households.py`: households, receipts,
item-level waste truth, unchanged pipeline).

```
run_lagom_mat.py
  └─ simulate_households.py --card-weeks 4
       households (Hjorthagen-Värtahamnen mix), receipts, true weight, shelf life and waste per line
       lagom_mat/nudge.py      card arm: reads the card or not, habit, cut in avoidable waste, dropout
                               bin logs (bags in quarters, edible food in 0.1 kg), weekly and exit surveys
       pipeline (unchanged)    Steps 1, 2 and 3 on the simulated receipts
  └─ lagom_mat/estimates.py    one row per household and week, solid food only
  └─ lagom_mat/cards.py        the weekly card (experiment/cards.html, cards.csv)
  └─ lagom_mat/compare.py      effect of the card, card arm vs control, for four measures
  └─ lagom_mat/viewer.py       experiment/trial_viewer.html: households by week, status and card on hover
```

```bash
python run_lagom_mat.py                              # one trial: 120 households, 4 baseline + 4 card weeks
python run_lagom_mat.py --trials 30                  # share of trials in which each measure detects the effect
python run_lagom_mat.py --trials 30 --buy-less 0     # households waste less but shop as before
python run_lagom_mat.py --scenario pessimistic       # or optimistic
```

## Decisions in this version

- **Solid food only.** Milk, plant drinks, juice, water and soft drinks are poured away, not
  put in the food waste bag, so the experiment does not count them. They stay on the receipts
  and go through the pipeline, but `data_loading.is_liquid_lines()` leaves them out of the purchase
  target, the waste truth, the validation and the card. In the real receipts liquids are 19 %
  of the purchased weight.
- **Purchases.** 9.7 kg of solid food per person and week: the 12 kg including drinks from the
  validation script, minus the 19 % liquids. One value for both teams.
- **Card response.** Ported from the Lagom Mat simulator, central scenario: a plain card cuts
  avoidable waste by up to 12 % for a fully engaged household, comparison with the own baseline
  and a weekly tip make it stronger, reading falls by card fatigue, habits fade when the card is
  not read, 7 % of households drop out with the 500 + 500 SEK incentive. The cut is applied to the
  item-level waste truth of the card arm in card weeks.
- **Shopping.** `--buy-less` is the share of food a household no longer wastes that it also no
  longer buys (default 0.5). The cut is applied to the expected shopping amount, not by removing
  whole products, so it is not exaggerated.

## Results

Central scenario (the card cuts avoidable waste by about 16 % on average in the card arm).
"Detected" = p < 0.05 with less waste in the card arm. Item-level waste truth from
`simulate_households.py`.

| Design | Trials | Truth, avoidable | Edible food logged separately | Whole bag (quarters) | Receipts only (Method A) |
|---|---|---|---|---|---|
| 60 per arm, 4 + 4 weeks | 30 | 10 % | 10 % | 3 % | 0 % |
| 60 per arm, 4 + 4 weeks, shopping unchanged | 30 | 20 % | 10 % | 7 % | 0 % |
| 120 per arm, 4 + 4 weeks | 15 | 27 % | 27 % | 7 % | 0 % |
| 200 per arm, 4 + 4 weeks | 15 | 80 % | 80 % | 33 % | 0 % |
| 60 per arm, 8 + 8 weeks | 15 | 47 % | 40 % | 33 % | 0 % |

Note on re-running: the table above was produced with an earlier liquid filter. On this
branch, which reuses the repository's `is_liquid` rules, the first row (60 per arm, 30 trials)
gave truth 20 %, edible food logged 17 %, whole bag 7 %, receipts 3 %. With 30 trials the
share moves by several points from run to run, so read the table as a pattern, not as exact
values. The conclusions below are unchanged: receipts alone do not detect the card, and 60 per
arm with 4 + 4 weeks is too few.

Median measured effect: truth and edible logging about -15 to -20 %, whole bag -2 to -6 %,
receipts about 0 %.

1. **Receipts alone never detect the card.** Method A multiplies purchases by a fixed rate, so a
   household that wastes less but buys about the same looks unchanged. Even when half the food not
   wasted is also not bought, the change in purchases is a fraction of a per cent.
2. **The whole bag dilutes the effect** with inedible waste (peel, bones, coffee grounds) that the
   card cannot change.
3. **Edible food logged on its own is as good as knowing the truth.** This is the measurement the
   app needs for Phase 2.
4. **With item-level waste, weeks are very uneven** (a product is thrown away or not; 16 % of
   household-weeks have no edible waste at all). Then 60 households per arm and 4 + 4 weeks are far
   too few: about 200 per arm, or longer baseline and card periods, are needed. The Lagom Mat
   simulator, which uses smoother weekly variation, gave about 100 per arm; the truth lies
   between the two models and is a question for the pilot data.

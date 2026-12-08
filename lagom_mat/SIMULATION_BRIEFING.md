# Lagom Mat simulation: briefing for the Sista Skräpet side

From MC Matklok (Hugo Ye), 7 December 2026. Written so that another Claude session, or a
person, can pick up the simulation work without the chat history. Everything described
here is **simulated data**: it tests the Phase 2 trial design, not real households.

## 1. Why this exists

Phase 1 (pilot in the supervisors' households) produced no data: KTH's legal review limited
access to receipts, all contact went through the supervisors, and by early December the start
survey had no responses. Following project coaching, MC Matklok reports these barriers as
findings and uses a simulation to ask what Phase 2 (4 weeks with the weekly card, larger group,
500 + 500 SEK incentive) would need in order to detect an effect of the card.

## 2. The three pieces

| Piece | Where | Language | What it does |
|---|---|---|---|
| Lagom Mat simulator | `lagom_mat/browser_simulator/lagom-mat-simulator.html` (one HTML file, open it in a browser) | JavaScript, runs in the browser | Agent-based trial: households, card reading, habit, waste, dropout, surveys, recruitment, power curves, sensitivity |
| Your PR #1 | `simulate_households.py` | Python | Households, receipts from the real catalogue, item-level truth (weight, shelf life, waste), unchanged pipeline, validation, hand-off |
| Integration | `lagom_mat/` and `run_lagom_mat.py` in this repository | Python | Joins the two: card response on your item-level truth, bin logs, surveys, weekly cards, effect test over many trials |
| Trial viewer | `lagom_mat/viewer.py` writes `experiment/trial_viewer.html` after each single run | HTML | One trial household by household: hover a cell for the household's status that week and the card it got; what each measure reported |

## 3. The household and card model (shared by all pieces)

**Households.** Drawn from the 2025 mix of household types in Hjorthagen-Värtahamnen
(Stockholms stad, Personer i hushåll 2025, SCB data; 13,982 residents, 2.15 persons per household).
Children per family from SCB 2021 (1: 41 %, 2: 43 %, 3: 13 %, 4+: 4 %). Waste per person by
household size from Finnish measurements (36.6, 25.2, 25.7, 23.7 kg for 1 to 4 persons).
National level: 60 kg solid food waste per person and year, 16 kg avoidable (Naturvårdsverket).
Each household has a motive (money 40 %, climate 30 %, both 30 %; assumption).

**Card response, per card week** (central scenario; ported to Python in `lagom_mat/nudge.py`):
- reads the card with probability logistic(logit(0.75) + household reading bias − 0.25 × week + 0.4 × headline-motive match), +0.4 after a good week with gain framing, −2.5 once dropped out
- habit = habit × (1 − 0.30) + read
- cut in avoidable waste = 0.12 × household responsiveness × 1.2 (comparison with own baseline) × 1.15 (weekly tip) × (1 + 0.25 × match) × (1 − exp(−0.6 × habit)), plus 0.35 × that scale in a week the card is read
- dropout over the study: 7 % with the incentive, 29 % without (Hartikainen et al.); households that ignore the card leave 3 times as often as readers
- pessimistic / optimistic scenarios change the 0.12, 0.35, 0.75, 0.25 and 0.30
- pattern of action and backsliding from Allcott and Rogers (2014); optional anonymous ranking with boomerang unless low wasters are praised (Schultz et al. 2007)

**Measurement.** The study compares each household with its own baseline (log of mean waste in
card weeks minus log of mean in baseline weeks) and the card arm with the control arm (Welch's
t-test). "Detected" means p < 0.05 with less waste in the card arm.

## 4. Decisions agreed in the integration

1. **Solid food only.** Liquids are poured away, not put in the bag, so the experiment ignores them.
   `data_loading.is_liquid_lines(names, units, categories)`: the repository's `is_liquid` rules
   (CAT_9 and product names with milk, drink, juice, saft, water and similar words) plus unit `l`. Liquids are 19 % of the purchased weight in the real receipts. They stay on the receipts
   and go through Steps 1 to 3; they are left out of the purchase target, waste truth, validation and card.
2. **One purchase value:** 9.7 kg solid food per person and week (12 kg incl. drinks minus 19 %).
3. **Shopping response:** `buy_less` = share of food no longer wasted that is also no longer bought
   (default 0.5), applied to the expected shopping amount (not by removing whole products).
4. **No pipeline step is changed.** Method A rates are imported from `estimate_waste_cost.py`.

## 5. Results

Central scenario, true cut in avoidable waste about 16 %. Share of trials that detect it.

**With your item-level waste truth** (Python, `run_lagom_mat.py`):

| Design | Trials | Truth | Edible food logged on its own (0.1 kg) | Whole bag (quarters of 10 l) | Receipts only (Method A) |
|---|---|---|---|---|---|
| 60 per arm, 4 + 4 weeks | 30 | 10 % | 10 % | 3 % | 0 % |
| same, shopping unchanged (buy_less 0) | 30 | 20 % | 10 % | 7 % | 0 % |
| 120 per arm | 15 | 27 % | 27 % | 7 % | 0 % |
| 200 per arm | 15 | 80 % | 80 % | 33 % | 0 % |
| 60 per arm, 8 + 8 weeks | 15 | 47 % | 40 % | 33 % | 0 % |

**With the simulator's smoother weekly variation** (lognormal, sd 0.5): 60 per arm detects the
effect in about 65 to 70 % of trials and about 100 per arm reach 80 %. The browser simulator now
has a switch "Weekly waste comes as: Whole products" that reproduces the item-level case
(about 1.8 products a week, 16 % of weeks with no edible waste; 60 per arm about 28 %, 200 per arm about 76 %).

What follows:
1. **Receipts alone cannot detect the card.** Method A is purchases × fixed rate; a household that
   wastes less but buys about the same looks unchanged.
2. **The whole bag dilutes the effect** with inedible waste the card cannot change.
3. **Edible food logged on its own is as good as the truth.** The app needs this entry for Phase 2.
4. **Sample size depends on how lumpy weekly waste is**: about 100 per arm (smooth) to 200 per arm
   (whole products), or longer baseline and card periods. Pilot data would settle which is closer.

## 6. Points for the pipeline

- **Kronor.** 44.7 SEK/kg is applied to all estimated waste, including inedible parts, which gives
  about 2,600 kr per person and year. Naturvårdsverket's 700 kr per person and year refers to the
  16 kg of avoidable waste only. For a card, kronor should be applied to edible waste.
- **Validation summary, section 2.** It compares Method A with avoidable waste (ratio about 8).
  Method A's rates describe all food waste, so also compare with avoidable + inedible: in the
  default run about 57 kg per person and year in the truth against 129 from Method A (factor 2.3).
  Method A matches the national 60 kg only if solid purchases are about 5 to 6 kg per person and week,
  or if the rates are about half.
- **Household-week view.** The pipeline reports totals per category; the card needs one household
  and one week. `lagom_mat/estimates.py` does this outside the pipeline (your roadmap item
  "household breakdown analysis").
- **CO2e.** Your 1.75 kg CO2e per kg of waste (real receipts) is now an option in the simulator next
  to Naturvårdsverket's 1.19.
- **Data in the public repository.** `data/food-items-all.csv` has about 4,000 lines marked
  `synthetic_household = false` (Kivra, 2020). If these are a real person's receipts, check that
  they may be public.

## 7. Corrections made on the way (so earlier numbers are not reused)

- An earlier Python run reported that receipts detected the effect in 43 % of trials. That was a bug:
  shopping was cut by removing whole products, which removed far more than intended. Fixed; it is 0 %.
- The first effect test dropped weeks with 0 kg before averaging, which hides part of the effect when
  waste comes in whole products. Fixed: weekly means include zero weeks; households with a zero mean in
  either phase are left out of the log ratio.

## 8. How to run

```bash
# Python, in the repository on branch lagom-mat-integration
pip install -r requirements.txt scipy
python run_lagom_mat.py                       # one trial; open sim_output/lagom_mat/experiment/trial_viewer.html
python run_lagom_mat.py --trials 30           # detection rates
python run_lagom_mat.py --trials 30 --buy-less 0
python run_lagom_mat.py --households 400 --trials 15
python run_lagom_mat.py --baseline-weeks 8 --card-weeks 8 --trials 15
python simulate_households.py                 # your validation, as before (solid food only now)
```

Outputs of a run: `receipts/`, `truth/` (incl. per-line truth), `survey/` (entry, weekly check-in,
exit), `pipeline/`, `validation/`, `handoff_mc_matklok/`, and `experiment/` (truth per household
and week, bin logs, household-week estimates, cards, effect comparison).

## 9. Open questions

1. How exactly will the app log waste: bags and fullness, and can it add an entry for edible food?
2. Which purchase level is right for Stockholm households (solid food, per person and week)?
3. Should Method A rates be scaled so that the total matches 60 kg per person and year?
4. Can kronor on the card use the edible share only?

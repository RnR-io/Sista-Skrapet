"""
lagom_mat/cards.py
------------------
Builds the weekly Lagom Mat card for every household in the card group and every card
week, from experiment/household_week.csv (receipts through the pipeline + bin logs).

The card follows the six parts in the report (Section 4.4):
  1 summary of the week in gain framing
  2 total spending and the three largest purchase categories
  3 estimated waste: kronor as headline, CO2e and weight beside it, share of spending
  4 change against the household's own baseline, running total, small goal (10 % below)
  5 one concrete action with the time it takes, for the category with most waste
  6 note that only solid food is counted and all figures are estimates

Outputs: experiment/cards.csv (one row per card) and experiment/cards.html (examples).
"""
import html
import os

import pandas as pd

TIPS = {  # category -> (short action, minutes)
    'CAT_6': ('Eat the ripest berries first', 1),
    'CAT_7': ('Ripest fruit to the front of the fridge', 3),
    'CAT_17': ('Soft vegetables? Make a soup', 20),
    'CAT_12': ('Check the dairy shelf before you shop', 2),
    'CAT_1': ('Freeze half the loaf today', 2),
    'CAT_18': ("Freeze meat you won't cook within 2 days", 2),
    'CAT_20': ('Cook fish the day after you buy it', 2),
    'CAT_14': ('Wrap cheese in paper, not plastic', 1),
    'CAT_19': ('Plan one leftovers meal', 5),
    'CAT_2': ('Freeze opened ham in portions', 3),
    'CAT_10': ('Freeze leftover cream in ice cubes', 3),
    'CAT_21': ('Float-test eggs before throwing them out', 1),
}
DEFAULT_TIP = ('Take a photo of the fridge before you shop', 1)
ICON = {'CAT_0': '🥫', 'CAT_1': '🍞', 'CAT_2': '🌭', 'CAT_3': '🍿', 'CAT_4': '🧊', 'CAT_5': '🍫', 'CAT_6': '🫐',
        'CAT_7': '🍎', 'CAT_8': '🧃', 'CAT_9': '🥤', 'CAT_10': '🧈', 'CAT_11': '🌾', 'CAT_12': '🥛', 'CAT_13': '🥜',
        'CAT_14': '🧀', 'CAT_15': '🍚', 'CAT_16': '🍝', 'CAT_17': '🥔', 'CAT_18': '🥩', 'CAT_19': '🍕', 'CAT_20': '🐟',
        'CAT_21': '🥚', 'CAT_22': '🧂', 'CAT_23': '☕'}
SHORT = {'CAT_0': 'Canned food', 'CAT_1': 'Bread', 'CAT_2': 'Ham and sausage', 'CAT_3': 'Snacks', 'CAT_4': 'Frozen food',
         'CAT_5': 'Sweets', 'CAT_6': 'Berries', 'CAT_7': 'Fruit and veg', 'CAT_8': 'Juice and jam', 'CAT_9': 'Drinks',
         'CAT_10': 'Butter and cream', 'CAT_11': 'Cereal and flour', 'CAT_12': 'Dairy', 'CAT_13': 'Nuts', 'CAT_14': 'Cheese',
         'CAT_15': 'Rice', 'CAT_16': 'Pasta', 'CAT_17': 'Vegetables', 'CAT_18': 'Meat', 'CAT_19': 'Ready meals',
         'CAT_20': 'Fish', 'CAT_21': 'Eggs', 'CAT_22': 'Sauces', 'CAT_23': 'Coffee and tea'}
NOTE = 'Only solid food is counted. All figures are estimates.'


def kr(v):
    return f'{v:,.0f} kr'.replace(',', ' ')


def build(hw):
    hw = hw.copy()
    hw['waste_kg'] = hw['edible_logged_kg']
    hw['waste_sek'] = hw['waste_kg'] * hw['sek_per_kg_waste']
    hw['waste_co2e'] = hw['waste_kg'] * hw['co2e_per_kg_waste']
    base = (hw[hw.phase == 'baseline'].groupby('household_id')
            .agg(base_kg=('waste_kg', 'mean'), base_sek=('waste_sek', 'mean')).reset_index())
    n_card_weeks = hw.loc[hw.phase == 'card', 'week'].nunique()
    c = hw[(hw.arm == 'card') & (hw.phase == 'card') & hw.waste_kg.notna()].merge(base, on='household_id')
    c = c.sort_values(['household_id', 'week'])
    c['card_week'] = c.groupby('household_id').cumcount() + 1
    c['kept_sek'] = (c['base_kg'] - c['waste_kg']) * c['sek_per_kg_waste']
    c['running_kept_sek'] = c.groupby('household_id')['kept_sek'].transform(lambda s: s.clip(lower=0).cumsum())
    c['goal_kg'] = c['base_kg'] * 0.9
    c['goal_met'] = c['waste_kg'] <= c['goal_kg']
    rows = []
    for hid, g in c.groupby('household_id', sort=False):
        hist = []
        for _, r in g.iterrows():
            hist.append((round(r['waste_kg'], 2), bool(r['goal_met'])))
            tip, mins = TIPS.get(r['top_waste_category_id'], DEFAULT_TIP)
            cats = []   # this week's waste in kr split over the top categories from the receipts
            if isinstance(r['top_waste_categories'], str):
                parts = [p.split(':') for p in r['top_waste_categories'].split('|')]
                tot = r['receipt_waste_sek']
                cats = [(cid, r['waste_sek'] * float(v) / tot) for cid, v in parts]
            kept = r['kept_sek']
            headline = (f"You kept {kr(kept)} out of the bin" if kept > 0.5 else "About your usual week")
            rows.append(dict(
                household_id=hid, card_week=int(r['card_week']), week=int(r['week']),
                headline=headline, waste_sek=round(r['waste_sek'], 1), waste_kg=round(r['waste_kg'], 2),
                waste_co2e=round(r['waste_co2e'], 2), share_of_spend=round(r['waste_sek'] / r['spend_sek'], 4),
                spend_sek=round(r['spend_sek'], 0), base_kg=round(r['base_kg'], 2), goal_kg=round(r['goal_kg'], 2),
                goal_met=bool(r['goal_met']), running_kept_sek=round(r['running_kept_sek'], 1),
                waste_categories='|'.join(f"{cid}:{v:.1f}" for cid, v in cats),
                action=tip, action_minutes=mins, action_category=r['top_waste_category_id'], note=NOTE,
                history='|'.join(f"{k}:{int(m)}" for k, m in hist), weeks_total=n_card_weeks))
    return pd.DataFrame(rows)


GREEN, GREY, AMBER, INK, INK2 = '#2f6b45', '#c9d3cc', '#c7811a', '#1d2a22', '#5f6b63'


def week_chart(r):
    """Columns: usual week, then card weeks so far; dashed goal line; future weeks as outlines."""
    hist = [(float(k), m == '1') for k, m in (p.split(':') for p in r.history.split('|'))]
    vals = [r.base_kg] + [h[0] for h in hist]
    top = max(vals + [r.base_kg * 1.25, 0.1])
    W, H, pad, bw = 252, 96, 16, 30
    n = 1 + r.weeks_total
    step = (W - 2 * 4) / n
    y = lambda v: pad + (H - 2 * pad) * (1 - v / top)
    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Waste per week compared with your usual week">']
    gy = y(r.goal_kg)
    for i in range(n):
        x = 4 + i * step + (step - bw) / 2
        label = 'Usual' if i == 0 else f'W{i}'
        if i == 0 or i <= len(hist):
            v = vals[i]
            cur = i == len(hist)
            fill = GREY if i == 0 else (GREEN if cur else '#8fb39b')
            hh = max(2, (H - 2 * pad) * v / top)
            out.append(f'<rect x="{x:.1f}" y="{y(v):.1f}" width="{bw}" height="{hh:.1f}" rx="4" fill="{fill}"/>')
            if i == 0 or cur:
                out.append(f'<text x="{x + bw / 2:.1f}" y="{y(v) - 4:.1f}" text-anchor="middle" font-size="10" fill="{INK}" font-weight="600" paint-order="stroke" stroke="#fff" stroke-width="3">{v:.1f} kg</text>')
        else:
            out.append(f'<rect x="{x:.1f}" y="{H - pad - 8:.1f}" width="{bw}" height="8" rx="4" fill="none" stroke="{GREY}" stroke-dasharray="3 2"/>')
        out.append(f'<text x="{x + bw / 2:.1f}" y="{H - 3}" text-anchor="middle" font-size="9.5" fill="{INK2}">{label}</text>')
    out.append(f'<line x1="4" x2="{W - 4}" y1="{gy:.1f}" y2="{gy:.1f}" stroke="{AMBER}" stroke-width="1.5" stroke-dasharray="4 3"/>')
    out.append(f'<text x="{W - 4}" y="{gy - 3:.1f}" text-anchor="end" font-size="9" fill="{AMBER}">goal</text></svg>')
    return ''.join(out)


def card_html(r):
    e = html.escape
    cats = [(c, float(v)) for c, v in (p.split(':') for p in r.waste_categories.split('|'))] if r.waste_categories else []
    mx = max([v for _, v in cats] + [1])
    cat_rows = ''.join(
        f'<div class="cr"><span class="ic">{ICON.get(c, "🍽")}</span><span class="cn">{e(SHORT.get(c, c))}</span>'
        f'<span class="cb"><i style="width:{max(6, 100 * v / mx):.0f}%"></i></span><span class="cv">{kr(v)}</span></div>'
        for c, v in cats)
    hist = [m == '1' for _, m in (p.split(':') for p in r.history.split('|'))]
    dots = ''.join(f'<span class="dot {"on" if i < len(hist) and hist[i] else ("miss" if i < len(hist) else "")}"></span>'
                   for i in range(r.weeks_total))
    happy = r.headline.startswith('You kept')
    return f"""<article class="card">
<header><span class="brand">Lagom Mat</span><span class="wk">Week {r.card_week} of {r.weeks_total}</span></header>
<p class="head {'good' if happy else ''}">{'🎉 ' if happy else ''}{e(r.headline)}</p>
<div class="hero"><b>{e(kr(r.waste_sek))}</b><small>of edible food in the bin</small></div>
<div class="chips"><span>⚖️ {r.waste_kg:.1f} kg</span><span>🌍 {r.waste_co2e:.1f} kg CO₂e</span><span>🛒 {100 * r.share_of_spend:.0f} % of spend</span></div>
<div class="sec">{week_chart(r)}</div>
<div class="sec prog"><div><small>Kept out of the bin so far</small><b>{e(kr(r.running_kept_sek))}</b></div><div class="dots" title="Weeks at or below the goal">{dots}</div></div>
<div class="sec"><small class="lbl">Where it came from</small>{cat_rows}</div>
<div class="tip"><span class="ic big">{ICON.get(r.action_category, "💡")}</span><div><small>This week, try</small><b>{e(r.action)}</b><span class="min">⏱ {r.action_minutes} min</span></div></div>
<footer>Solid food only · estimates · {e(r.household_id)} (simulated)</footer></article>"""


def make_cards(out):
    d = os.path.join(out, 'experiment')
    hw = pd.read_csv(os.path.join(d, 'household_week.csv'))
    cards = build(hw)
    cards.to_csv(os.path.join(d, 'cards.csv'), index=False)
    # examples: three households with four cards each, one that improves, one that does not, one in between
    full = cards.groupby('household_id').filter(lambda g: len(g) == g['weeks_total'].iloc[0])
    trend = full.groupby('household_id').apply(lambda g: g['waste_kg'].iloc[-1] - g['base_kg'].iloc[0], include_groups=False).sort_values()
    picks = [trend.index[0], trend.index[len(trend) // 2], trend.index[-1]]
    css = """body{font-family:system-ui,-apple-system,Segoe UI,Arial,sans-serif;background:#eef2ee;color:#1d2a22;margin:24px}
h1{font-size:20px;margin:0 0 4px}p.lead{color:#5f6b63;margin:0 0 8px;font-size:13px}h2{font-size:14px;margin:22px 0 8px;color:#5f6b63}
.row{display:flex;gap:14px;flex-wrap:wrap;align-items:flex-start}
.card{box-sizing:border-box;background:#fff;border-radius:14px;width:280px;padding:14px 14px 10px;box-shadow:0 1px 4px #0002;font-size:12.5px}
header{display:flex;justify-content:space-between;align-items:center}.brand{font-weight:700;color:#2f6b45;letter-spacing:.04em;text-transform:uppercase;font-size:11px}
.wk{font-size:11px;color:#5f6b63;background:#eef2ee;border-radius:10px;padding:2px 8px}
.head{font-weight:600;margin:10px 0 2px;font-size:13.5px}.head.good{color:#2f6b45}
.hero b{font-size:34px;line-height:1.1;display:block;color:#1d2a22}.hero small{color:#5f6b63}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 4px}.chips span{background:#f2f5f2;border-radius:10px;padding:3px 7px;font-size:11px}
.sec{border-top:1px solid #edf0ed;margin-top:8px;padding-top:8px}.lbl,.prog small,.tip small{color:#5f6b63;font-size:11px;display:block}
.prog{display:flex;justify-content:space-between;align-items:center}.prog b{font-size:18px;color:#2f6b45}
.dots{display:flex;gap:5px}.dot{width:12px;height:12px;border-radius:50%;border:1.5px solid #c9d3cc}.dot.on{background:#2f6b45;border-color:#2f6b45}.dot.miss{background:#c9d3cc}
.cr{display:grid;grid-template-columns:20px 92px 1fr 44px;align-items:center;gap:6px;margin-top:5px}
.cb{background:#f2f5f2;border-radius:4px;height:8px}.cb i{display:block;height:8px;border-radius:4px;background:#8fb39b}.cv{text-align:right;font-size:11px}
.ic{font-size:15px}.ic.big{font-size:26px}
.tip{display:flex;gap:10px;align-items:center;background:#eaf4ec;border-radius:10px;padding:9px;margin-top:10px}.tip b{display:block;font-size:13px}
.min{font-size:11px;color:#2f6b45}footer{color:#8a948d;font-size:10px;margin-top:8px;text-align:center}"""
    body = ''.join(f"<h2>Household {html.escape(h)}</h2><div class='row'>" +
                   ''.join(card_html(r) for r in cards[cards.household_id == h].itertuples()) + '</div>' for h in picks)
    page = (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Lagom Mat simulated weekly cards</title><style>{css}</style></head>"
            f"<body><h1>Lagom Mat weekly cards</h1><p class='lead'>Simulated households. Receipts processed by the Sista Skräpet pipeline, "
            f"waste from the household's own logs. The dashed line is the goal: 10 % below the usual week.</p>{body}</body></html>")
    open(os.path.join(d, 'cards.html'), 'w').write(page)
    print(f'{len(cards)} cards for {cards.household_id.nunique()} households -> cards.csv, cards.html')

    return cards

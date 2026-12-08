"""
lagom_mat/viewer.py
-------------------
Builds experiment/trial_viewer.html from one run of run_lagom_mat.py: a grid of
households by week (both arms), and for each cell the household's status that week
(purchases, true and logged waste, receipt estimate, check-in, surveys) and the weekly
card it got. Self-contained HTML; the data are inlined. Simulated data only.
"""
import json
import os

import numpy as np
import pandas as pd


def build_viewer(out):
    D = out.rstrip('/') + '/'
    hh=pd.read_csv(D+'truth/households.csv')
    thw=pd.read_csv(D+'experiment/truth_household_week.csv')
    hw=pd.read_csv(D+'experiment/household_week.csv')
    bins=pd.read_csv(D+'experiment/bin_logs.csv')
    cards=pd.read_csv(D+'experiment/cards.csv')
    ent=pd.read_csv(D+'survey/entry_survey.csv').set_index('household_id')
    ext=pd.read_csv(D+'survey/exit_survey.csv').set_index('household_id')
    wk=pd.read_csv(D+'survey/weekly_checkin.csv').set_index(['household_id','week'])
    eff=pd.read_csv(D+'experiment/effect_comparison.csv')
    TYPES=["Single parent","Lives alone","Couple with children","Couple, no children","Other, with children","Shared or other, no children"]
    hwi=hw.set_index(['household_id','week']); bi=bins.set_index(['household_id','week']); ci=cards.set_index(['household_id','week'])
    r2=lambda v: None if v is None or (isinstance(v,float) and np.isnan(v)) else round(float(v),2)
    out_rows=[]
    for h in hh.itertuples():
        e=ent.loc[h.household_id]; x=ext.loc[h.household_id] if h.household_id in ext.index else None
        rows=[]
        for t in thw[thw.household_id==h.household_id].sort_values('week').itertuples():
            k=(h.household_id,t.week); w=dict(wk=int(t.week),ph=t.phase[0],rd=bool(t.read),red=r2(t.reduction),act=bool(t.active),
                ta=r2(t.true_avoidable_kg),ti=r2(t.true_inedible_kg),tp=r2(t.true_purchased_kg))
            if k in hwi.index:
                a=hwi.loc[k]; w.update(sp=round(float(a.spend_sek)),rk=r2(a.receipt_waste_kg),rs=round(float(a.receipt_waste_sek)))
            if k in bi.index:
                b=bi.loc[k]; w.update(bq=int(b.bag_quarters_total),el=r2(b.edible_logged_kg))
            if k in wk.index:
                q=wk.loc[k]; w.update(ci=dict(read=q.read_card if isinstance(q.read_card,str) else '', tip=q.tried_tip if isinstance(q.tried_tip,str) else '', min=int(q.minutes_logging)))
            if k in ci.index:
                c=ci.loc[k]; w['card']=dict(cw=int(c.card_week),n=int(c.weeks_total),head=c.headline,kr=float(c.waste_sek),kg=float(c.waste_kg),co2=float(c.waste_co2e),
                    share=float(c.share_of_spend),base=float(c.base_kg),goal=float(c.goal_kg),run=float(c.running_kept_sek),
                    cats=c.waste_categories if isinstance(c.waste_categories,str) else '',act=c.action,mins=int(c.action_minutes),acat=c.action_category,hist=c.history)
            rows.append(w)
        out_rows.append(dict(id=h.household_id,arm=h.arm,size=int(h.size),type=TYPES[int(h.household_type)],motive=h.motive,
            entry=dict(freq=e.how_often_food_in_bin,comp=e.compared_with_similar_households,why=e.main_reason),
            exit=None if x is None else dict(less=x.threw_away_less,read=x.read_the_card if isinstance(x.read_the_card,str) else '',useful=None if pd.isna(x.usefulness_1_to_5) else int(x.usefulness_1_to_5),keep=x.keep_the_card if isinstance(x.keep_the_card,str) else ''),
            weeks=rows))
    effj=[dict(m=r.measure,e=round(r.effect_pct,1),lo=round(r.lo_pct,1),hi=round(r.hi_pct,1),p=round(r.p,3)) for r in eff.itertuples()]
    nb = int((thw['phase'] == 'baseline').groupby(thw['household_id']).sum().max())
    nc = int((thw['phase'] == 'card').groupby(thw['household_id']).sum().max())
    meta = dict(nb=nb, nc=nc, lines=int(sum(1 for _ in open(D + 'receipts/synthetic_receipts.csv')) - 1),
                meanred=round(float(thw[(thw.arm == 'card') & (thw.phase == 'card')].reduction.mean()) * 100, 1))
    data = json.dumps(dict(hh=out_rows, eff=effj, meta=meta), ensure_ascii=False, separators=(',', ':'))
    tpl = open(os.path.join(os.path.dirname(__file__), 'viewer_template.html'), encoding='utf-8').read()
    path = os.path.join(D, 'experiment', 'trial_viewer.html')
    open(path, 'w', encoding='utf-8').write(tpl.replace('/*DATA*/', data))
    return path

#!/usr/bin/env python3
"""Accuracy audit: compare what the app was showing (decrypted published blob) with a fresh engine build from live bank
data. Writes a Markdown report into private/ (never commit it).
  tools/audit.py --before private/data_published_before_nov21.json --after private/data.json --out private/audit_2026-11-21.md"""
import argparse, json, statistics, sys, os, datetime as dt
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mm_engine as E

ap = argparse.ArgumentParser(); ap.add_argument('--before', required=True); ap.add_argument('--after', required=True); ap.add_argument('--out', required=True)
a = ap.parse_args()
B, A = json.load(open(a.before)), json.load(open(a.after))
m = lambda v: f'${v:,.2f}'
reserve = A['bills'].get('weekly_reserve', 0)
sav_plan = (A.get('savings_transfer') or {}).get('per_payday', 0)
rent_amt = A.get('rent', {}).get('amount', 0); rent_pp = A.get('rent', {}).get('per_payday', 0); rent_wk = rent_amt * 12 / 52
goal_name = (A.get('goals') or [{}])[0].get('name', 'Savings goal')
sav_name = next((x['name'] for x in A['accounts'] if x['kind'] == 'savings'), 'Savings')
_since = (dt.date.fromisoformat(A['generated_at'][:10]) - dt.timedelta(days=56)).isoformat()
_sav_mask = next((x['mask'] for x in A['accounts'] if x['kind'] == 'savings'), None)
L = []; add = L.append
tx = A['transactions']
pulled_tx = sorted([t for t in tx if t.get('account') == _sav_mask and t['amount'] < 0 and t['date'] >= _since], key=lambda t: t['date'])
btx = {t['id']: t for t in B['transactions']}
add(f"# MoneyMan accuracy audit — {A['generated_at'][:10]}\n")
add(f"Live bank pull: {len(tx)} transactions {min(t['date'] for t in tx)} → {max(t['date'] for t in tx)}, "
    f"{sum(1 for t in tx if t.get('pending'))} pending. Bank (Plaid) last synced {A.get('bank_synced_at') or 'unknown'} (UTC). "
    f"Published app data before this audit was generated {B['generated_at']}.\n")

add('## 1. Balances')
for acc in A['accounts']:
    ob = next((x for x in B['accounts'] if x['mask'] == acc['mask']), {})
    same = ob.get('available') == acc['available'] and ob.get('current') == acc['current']
    add(f"- {acc['name']} ••{acc['mask']}: available {m(acc['available'])}, current {m(acc['current'])} — app showed "
        f"{m(ob.get('available', 0))} / {m(ob.get('current', 0))} ({'matches' if same else 'DIFFERENT'}).")
for h in A['holds']:
    add(f"- Gap current − available on ••{h['account']}: {m(h['gap'])}; pending debits listed by the bank {m(h['pending'])} → {h['why']}.")
add("- **Bug:** the old app showed only available on Home and never explained the gap; the new Home shows available as the headline balance and the hold reason.\n")

add('## 2. Freshness')
add("- **Bug:** the app showed only when *we* published (\"Updated 9:10 AM\"), not when the bank last synced. New: \"Bank synced …\" from the Plaid connection time, and a stale banner when data is over 14 hours old.")
add("- **Bug:** the app said \"Next update around 4:14 PM PT\" but the 4:14 PM daily check-in routine is paused, so that update never comes. Schedule is now 9:02 AM / 9:02 PM PT only.")
add(f"- Pending transactions right now: {sum(1 for t in tx if t.get('pending'))}. The builder now keeps pending rows (tagged PENDING) from the newest snapshot instead of waiting a day for them to post.")
add("- **Root cause of the day lag:** every refresh, the routine hand-edited `build_data.py` (balances, week dates, paycheck, notes). Any slip left stale numbers (e.g. the paycheck stayed at the old week's value or a $590 placeholder). Now `tools/ingest_finance.py` saves the raw connector output and `build_data.py` computes everything; nothing is hand-edited.\n")

add('## 3. This week (Wed→Tue) budget math')
w, bw = A['week'], B['week']
add(f"- Week {w['start']} → {w['end']}: paycheck {m(w['paycheck'])} ({'estimate' if w['estimate'] else 'posted ' + str(w['paycheck_date'])}) − {m(sav_plan)} savings transfer − {m(reserve)} bills = **{m(w['budget'])}** "
    f"(one Spending budget). App had {m(bw['budget'])} ({'matches' if abs(bw['budget'] - w['budget']) < 0.01 else 'DIFFERENT'}).")
cur = next(x for x in A['weeks'] if x['current'])
add(f"- Spent: eating out {m(cur['spent']['eating_out'])} + groceries/snacks {m(cur['spent']['groceries'])} = food {m(cur['spent']['food'])} ; "
    f"fun {m(cur['spent']['fun'])} + shopping {m(cur['spent']['shopping'])} = {m(cur['spent']['fun_total'])}; gas {m(cur['spent']['gas'])} → Spending {m(cur['spent']['spending'])} (left {m(cur['left']['spending'])}).")
est = A['paycheck']['estimate']; ph = A['paycheck']['history']
add(f"- **Bug:** before Wednesday's paycheck posts, the routine used a $590 placeholder. Last {len(ph[-6:])} real paychecks: "
    + ', '.join(f"{p['date'][5:]} {m(p['amount'])}" for p in ph[-6:]) + f" → average {m(est)}. New: the average is used and the week is labeled *estimate* until the real paycheck posts.")
add("- Paychecks sometimes land Thursday (Nov 12 after Veterans Day); the week logic now accepts a paycheck posted Wed–Fri.")
add('- Past weeks (new week switcher in the app):')
for x in A['weeks']:
    add(f"  - {x['start']}: paycheck {m(x['paycheck'])}{' (est)' if x['estimate'] else ''}, budget {m(x['budget'])}, spending {m(x['spent']['spending'])}/{m(x['budgets']['spending'])} (food {m(x['spent']['food'])}, fun {m(x['spent']['fun_total'])}, gas {m(x['spent']['gas'])})")
add('')

add('## 4. Bills (auto-detected from the bank)')
add('| Bill | Due (nominal) | Usually posts | Last amount | This month |')
add('|---|---|---|---|---|')
for b in A['bills']['items']:
    if b['id'] == 'rent': continue
    add(f"| {b['name']} | {b['due_day']} | {b['expected_post'][8:]} (offset {b.get('post_offset', 0):+d}d) | {m(b['amount'])} | {'paid ' + b['paid_date'] + ' ' + m(b['paid_amount']) if b.get('paid') else 'not yet'} |")
r = A['rent']
add(f"\n- Rent {r['month']}: {m(r['amount'])} cash due {r['due']}; set-aside paydays {', '.join(r['paydays'])}; withdrawn so far {m(r['withdrawn'])} "
    f"({', '.join(x['date'] + ' ' + m(x['amount']) for x in r['withdrawals']) or 'none'}); still owed from paydays so far {m(r['owed_now'])}; left to set aside {m(r['left_to_set_aside'])}.")
add("- **Fixes:** each bill's usual posting day is learned from real bank history (a bill due the 1st may usually post on the 3rd), and merchant-name quirks (e.g. a BNPL payment posting under a store name) are handled by the bill match rules in private/config.json. Paid ticks now come from the bank match (one payment per bill per month).")
for b in A['bills']['items']:
    if b['id'] != 'rent' and b.get('post_offset'):
        add(f"  - {b['name']}: due day {b['due_day']}, usually posts {b['expected_post'][8:]} (offset {b['post_offset']:+d}d)")
ld = A['bills']['load']
add(f"\n### Is the {m(reserve)}/week reserve right?\n- Recurring bills (learned amounts): {m(ld['monthly'])}/month = {m(ld['weekly'])}/week. Rent {m(rent_amt)}/month = {m(rent_wk)}/week. Total **{m(ld['weekly'] + rent_wk)}/week** vs the {m(reserve)} reserve.")
add(f"- So {m(reserve)} is about right **only if it also covers rent** (it does: the {m(rent_pp)} rent cash on the last two paydays comes out of the reserve, not on top of it). Keep {m(reserve)}. Gas (~{m(statistics.mean([x['spent']['gas'] for x in A['weeks'][:-1]]))}/week lately) is in neither the reserve nor the food/fun budget — worth deciding where it lives.")
add(f"- The month-end cluster is the problem, not the weekly amount: in the week of {A['cashflow']['cushion_weeks'][0]['payday']} about {m(A['cashflow']['cushion_weeks'][0]['bills_out'])} goes out ({', '.join(i['name'] for i in A['cashflow']['cushion_weeks'][0]['items'])}) vs {m(reserve)} coming in. The app now holds back a cushion ({m(A['cashflow']['cushion'])}) for that.\n")

add(f"## 5. {goal_name}")
g = A['goals'][0]['projection']
add(f"- {sav_name} {m(g['saved'])} of {m(g['target'])} → {m(g['to_go'])} to go (no hard deadline).")
add(f"- At {m(sav_plan)}/payday the goal lands **{g['eta_plan']}**. At the amount actually transferred each week: **{g.get('eta_actual')}**. Net pace over 8 weeks is {m(g['net_weekly_8w'])}/week because {m(-A['savings_pulled_8w'])} was pulled back out, ETA **{g.get('eta_net') or 'not at this pace'}**. "
    + (', '.join(f"{x['date'][5:]} {m(-x['amount'])} {x['merchant']}" for x in pulled_tx) and '(' + ', '.join(f"{x['date'][5:]} {m(-x['amount'])} {x['merchant']}" for x in pulled_tx) + ').'))
add("- **Bug:** overdraft-protection transfers from savings were labeled \"Bank fee\" on the savings side ($199.39 on Nov 3), inflating \"Money out\" and the Bills filter. Now labeled *Overdraft protection* transfers and flagged.\n")

add('## 6. Categories')
moved = Counter()
for t in tx:
    o = btx.get(t['id'])
    if o and (o['category'] != t['category'] or o['merchant'] != t['merchant']):
        moved[(o['merchant'], o['category'], t['merchant'], t['category'])] += 1
for (om, oc, nm, nc), n in sorted(moved.items()):
    add(f"- {om} [{oc}] → {nm} [{nc}] ×{n}")
add("- Food is now split into eating out vs groceries/snacks; gas-station charges in round dollars are Gas, odd-cent ones are snacks.\n")

add('## 7. Subscriptions & flags')
s = A['subscriptions']
add(f"- Active: {', '.join(x['name'] + ' ' + m(x['amount']) for x in s['active'])} = {m(s['monthly_total'])}/month.")
for c in A['bills']['cancelled']:
    if c.get('charged_after'):
        add(f"- **{c['name']} charged after cancel:** " + ', '.join(f"{x['date']} {m(x['amount'])}" for x in c['charged_after']))
for al in A['alerts']:
    add(f"- Alert shown in app: **{al['title']}** — {al['text']}")
add('')

add('## 8. Safe to spend (new headline number)')
c, sf = A['cashflow'], A['safe']
add(f"- Checking available {m(c['available'])} − bills before payday {m(c['bills_before_payday_total'])} ({', '.join(b['name'] + ' ' + b['date'][5:] for b in c['bills_before_payday']) or 'none'}) − rent cash still owed {m(c['rent_owed'])} − savings transfer still owed {m(c['savings_owed'])} − cushion for upcoming bill weeks {m(c['cushion'])} = **{m(c['safe_cashflow'])}**.")
add(f"- Food + fun budget left: {m(sf['budget_left'])}. Safe to spend = the smaller = **{m(sf['amount'])}** ({m(sf['per_day'])}/day for {sf['days_left']} days).\n")

add(f"## 9. For {A.get('name') or 'the owner'} to decide")
add(f"1. **Savings goal.** The target is {m(g['target'])} in {sav_name} with no hard deadline. At {m(sav_plan)}/payday that lands ~{g.get('eta_plan')}; at the current net pace: {g.get('eta_net') or 'not at this pace'}.")
add(f"2. **Keep the {m(reserve)} reserve** (bills + rent ≈ {m(ld['weekly'] + rent_wk)}/wk) but stop pulling rent from savings: savings pulls in the last 8 weeks wiped most of the goal.")
gas = statistics.mean([x["spent"]["gas"] for x in A["weeks"][:-1]])
add(f"3. **Gas** (~{m(gas)}/week over the last 5 weeks) has no home in the budget. Either take it from Fun or add ~${round(gas/5)*5:.0f} to the reserve.")
n_ = 4
for b in A['bills']['items']:
    if b.get('includes'):
        add(f"{n_}. **{b['name']}** ({m(b['amount'])}, {b['includes']}): paying less in a month-end crunch week frees cash (interest cost vs overdraft risk)."); n_ += 1
for c in A['bills'].get('cancelled', []):
    if c.get('charged_after'):
        add(f"{n_}. **{c['name']}**: " + ', '.join(f"{m(x['amount'])} ({x['date']})" for x in c['charged_after']) + " after cancelling — check the subscription settings and ask for a refund."); n_ += 1
open(a.out, 'w').write('\n'.join(L) + '\n')
print(f'wrote {a.out} ({len(L)} lines)')

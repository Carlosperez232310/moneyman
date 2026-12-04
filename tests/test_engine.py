#!/usr/bin/env python3
"""Unit tests for tools/mm_engine.py and the categorizer, on synthetic EXAMPLE data (no private data needed).
Bill names, amounts and masks here are made-up examples (the real personal settings live in the gitignored
private/config.json and are never needed by the tests).
Run: python3 tests/test_engine.py"""
import os, sys, datetime as dt, copy
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import mm_engine as E, finance_csv_to_tx as C
D = dt.date.fromisoformat
fails = []
def eq(a, b, msg):
    if (abs(a - b) > 0.005) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else a != b:
        fails.append(f'{msg}: got {a!r}, want {b!r}'); print('  FAIL', msg, a, b)
n = [0]
CHK, SAV = '1234', '5678'
def T(date, amount, merchant, cat, acct=CHK, **kw):
    n[0] += 1; return {'id': f't{n[0]}', 'date': date, 'amount': amount, 'merchant': merchant, 'category': cat, 'account': acct, 'pending': False, **kw}

CFG = copy.deepcopy(E.DEFAULT_CONFIG)
PLAN, RESERVE = CFG['savings_per_payday'], CFG['bills_reserve']
# --- history: paychecks every Wednesday (one on a Thursday), bills, transfers
tx = []
for d, a in [('2026-10-14', 700), ('2026-10-21', 690), ('2026-10-28', 710), ('2026-11-04', 560), ('2026-11-12', 700), ('2026-11-18', 702.40)]:
    tx.append(T(d, a, 'Employer paycheck', 'income'))
tx += [T('2026-10-03', -85.10, 'Phone Co', 'bills'), T('2026-11-03', -85.10, 'Phone Co', 'bills'),
       T('2026-10-19', -120.40, 'Insurance Co', 'bills'), T('2026-11-18', -120.40, 'Insurance Co', 'bills'),
       T('2026-11-02', -18.25, 'Insurance Co', 'bills'), T('2026-10-01', -18.25, 'Insurance Co', 'bills'),
       T('2026-11-15', -45.20, 'PayLater', 'bills', desc='Big Store'), T('2026-10-23', -60, 'Internet Co', 'bills'),
       T('2026-10-28', -75, 'Credit Card Co', 'bills'), T('2026-09-25', -75, 'Credit Card Co', 'bills'),
       T('2026-10-26', -10.99, 'Music Stream', 'subs'), T('2026-10-30', -2.99, 'Cloud storage', 'subs'),
       T('2026-11-18', -5.99, 'E-books', 'subs'),
       T('2026-10-18', -9.99, 'Game Studio', 'subs', desc='GAME STUDIO *SUB'),
       T('2026-11-15', -9.99, 'Game Studio', 'subs', desc='GAME STUDIO *SUB'),
       T('2026-10-05', -49.99, 'Game Studio', 'fun', desc='Game Studio one-time purchase'),
       T('2026-11-19', -30, f'To Savings ••{SAV}', 'transfer'), T('2026-11-19', 30, f'From Checking ••{CHK}', 'transfer', acct=SAV),
       T('2026-11-20', -300, 'ATM withdrawal', 'cash'),
       T('2026-11-19', -18.35, 'Burger Place', 'food'), T('2026-11-20', -28.48, 'Grocery Store', 'groceries'), T('2026-11-19', -9.50, 'Cinema', 'fun'),
       T('2026-11-19', -12.00, 'Gas Station', 'gas'),
       T('2026-10-21', -1.99, 'Video Stream', 'subs'), T('2026-10-29', -15.99, 'Video Stream', 'subs'),
       T('2026-10-08', -43.57, 'Hardware Store', 'shopping'), T('2026-10-10', -43.57, 'Hardware Store', 'shopping'),
       T('2026-11-03', -85.10, 'Overdraft protection to Checking', 'transfer', acct=SAV, od=True),
       T('2026-11-03', 85.10, 'Overdraft protection from Savings', 'transfer', od=True)]
ACC = [{'id': 'checking', 'kind': 'checking', 'name': 'Chk', 'mask': CHK, 'available': 412.50, 'current': 421.07},
       {'id': 'savings', 'kind': 'savings', 'name': 'Sav', 'mask': SAV, 'available': 90.40, 'current': 95.40}]
today = D('2026-11-21'); now = dt.datetime(2026, 11, 21, 9, 2)

# week boundaries
eq(E.week_start(D('2026-11-18')).isoformat(), '2026-11-18', 'Wednesday starts its own week')
eq(E.week_start(D('2026-11-24')).isoformat(), '2026-11-18', 'Tuesday belongs to previous Wednesday')
eq(E.week_start(D('2026-11-25')).isoformat(), '2026-11-25', 'next Wednesday')
# paycheck on Thursday counts for the week
eq(E.week_paycheck(tx, D('2026-11-11'))['amount'], 700, 'Thursday paycheck (holiday) counts')
# estimate = mean of the last 6 paychecks before the week
w_next = E.week_summary(tx, D('2026-11-25'), CFG, D('2026-11-25'))
eq(w_next['estimate'], True, 'no paycheck yet -> estimate')
eq(w_next['paycheck'], round((700 + 690 + 710 + 560 + 700 + 702.40) / 6, 2), 'estimate = average of last 6')
# one weekly Spending budget (food + groceries + fun + shopping + gas all count)
w = E.week_summary(tx, D('2026-11-18'), CFG, today)
eq(w['budget'], 702.40 - PLAN - RESERVE, 'budget = paycheck - savings transfer - bills reserve')
eq(w['budgets'], {'spending': round(702.40 - PLAN - RESERVE, 2)}, 'one Spending budget = whole weekly budget (no Food/Fun split)')
eq('split' in CFG, False, 'no food/fun split in config')
eq(w['spent']['eating_out'], 18.35, 'eating out tag'); eq(w['spent']['groceries'], 28.48, 'groceries tag'); eq(w['spent']['gas'], 12, 'gas tag')
eq(w['spent']['spending'], 18.35 + 28.48 + 9.50 + 12, 'spending = eating out + groceries + fun + gas')
eq(w['left'], {'spending': round(w['budget'] - 68.33, 2)}, 'spending left')
for c in ('food', 'groceries', 'fun', 'shopping', 'gas'): eq(E.bucket_of(c), 'spending', f'{c} counts toward Spending')
for c in ('bills', 'subs', 'transfer', 'cash', 'income', 'fees'): eq(E.bucket_of(c), None, f'{c} is not Spending')
# bills: learned posting day + paid detection
mb = {b['id']: b for b in E.bills_for_month(CFG['bills'], today, tx)}
eq(mb['phone']['expected_post'], '2026-11-03', 'Phone Co posts the 3rd (learned)')
eq(mb['phone'].get('paid'), True, 'Phone Co paid from bank')
eq(mb['installments'].get('paid'), True, 'PayLater matched even when bank says a store name (merchant normalised)')
eq(mb['insurance-main']['paid_amount'], 120.40, 'Insurance main matched by amount window')
eq(mb['insurance-small']['paid_date'], '2026-11-02', 'Insurance small matched separately')
eq(mb['internet'].get('paid'), None, 'Internet Co not yet paid')
eq(mb['game-sub'].get('paid'), True, 'Game subscription November charge matched on Nov 21 fixture')
eq(mb['game-sub'].get('unseen_note'), None, 'no missing-cycle note when November is paid')
eq(mb['game-sub']['paid_amount'], 9.99, 'Game subscription paid amount')
eq(mb['card-payment'].get('paid'), None, 'Credit Card Co not yet paid in Nov')
# early payment for a bill due on the 1st counts for next month
eq(E._period_of({'due_day': 1}, D('2026-10-30')), '2026-11', 'early payment -> next month')
eq(E._period_of({'due_day': 27}, D('2026-12-02')), '2026-11', 'late payment -> previous month')
# rent
r = E.rent_status(tx, today, CFG, CHK)
eq(r['paydays'], ['2026-11-18', '2026-11-25'], 'last two Wednesdays of Nov')
eq(r['withdrawn'], 300, 'ATM cash counts toward rent'); eq(r['owed_now'], 100, '$400 - $300 still owed')
eq(r['left_to_set_aside'], 500, 'left to set aside')
eq(E.rent_status(tx, D('2026-11-10'), CFG, CHK)['owed_now'], 0, 'nothing owed before the first set-aside payday')
# safe to spend
res = E.build(ACC, tx, CFG, today, now)
eq(res['savings_owed'], PLAN - 30, 'savings transfer owed = plan - transferred this week')
cf = res['cashflow']
eq([b['id'] for b in cf['bills_before_payday']], ['internet'], 'only Internet Co posts before Nov 25')
week1 = cf['cushion_weeks'][0]
eq(sorted(i['id'] for i in week1['items']), sorted(['music', 'card-payment', 'cloud', 'insurance-small', 'rent']), 'month-end cluster week items')
eq(cf['cushion'], round(-min(w['running'] for w in cf['cushion_weeks']), 2), 'cushion = worst running shortfall across upcoming weeks')
cfg_smallrent = copy.deepcopy(CFG); cfg_smallrent['rent']['per_payday'] = 100
cf2 = E.build(ACC, tx, cfg_smallrent, today, now)['cashflow']
eq(cf2['cushion'], round(sum(i['amount'] for i in cf2['cushion_weeks'][0]['items']) - RESERVE, 2), 'with small rent set-aside the month-end cluster week drives the cushion')
eq(cf['safe_cashflow'], round(412.50 - 60 - 100 - (PLAN - 30) - cf['cushion'], 2), 'safe cashflow formula')
eq(res['safe']['amount'], max(0.0, min(cf['safe_cashflow'], res['safe']['budget_left'])), 'safe = min(cashflow, budget left), floored at 0')
eq(res['safe']['limited_by'], 'bills', 'limited by bills')
eq(res['safe']['budget_left'], res['week']['left']['spending'], 'safe uses Spending budget left')
# goal — savings target, no hard deadline; progress + ETAs at plan and current pace
g = res['goal']
eq(g['saved'], 95.40, 'goal saved = savings balance')
eq(g['target'], CFG['goal']['target'], 'target from config')
eq(g['to_go'], round(CFG['goal']['target'] - 95.40, 2), 'to go')
eq(g.get('due'), None, 'no hard deadline')
eq('paydays_left' in g, False, 'no paydays-left without a due date')
eq(g['eta_plan'], E.goal_projection(95.40, CFG['goal']['target'], None, today, D('2026-11-25'), PLAN, 0, 0)['eta_plan'], 'ETA at plan per payday')
eq(E.goal_projection(1000, 1000, None, today, D('2026-11-25'), 50, 30, 0)['to_go'], 0, 'funded goal')
eq(E.goal_projection(100, 1000, None, today, D('2026-11-25'), 50, 0, -5)['eta_actual'], None, 'no pace -> no ETA')
eq(CFG['goal']['name'], 'Savings goal: $1,000', 'example goal name')
eq(CFG['goal']['id'], 'savings-goal', 'example goal id')
# holds
h = {x['kind']: x for x in res['holds']}
eq(h['checking']['gap'], 8.57, 'checking hold'); eq('membership' in h['savings']['why'], True, '$5 savings share explained')
# flags
eq([a['dates'] for a in res['duplicates']], [['2026-10-08', '2026-10-10']], 'Hardware Store double charge')
vs = next(c for c in res['subscriptions']['cancelled'] if c['name'] == 'Video Stream')
eq([x['amount'] for x in vs['charged_after']], [1.99, 15.99], 'Video Stream charged after cancel')
eq(any('Overdraft' in a['title'] for a in res['alerts']), True, 'overdraft alert')
dup_alert = next(a for a in res['alerts'] if a['title'].startswith('Possible double charge'))
eq('your bank' in dup_alert['text'], True, 'duplicate alert uses the configured bank name (example: your bank)')
eq(res['insights']['this_week']['gas'], 12, 'insight gas this week')
eq(res['insights']['this_week']['spending'], 68.33, 'insight spending this week')
# categorizer (generic rules; personal converter rules come from private/config.json)
saved_rules = copy.deepcopy(C.RULES)
C.RULES['category_rules'] = [{'category_eq': 'LOAN_PAYMENTS_BNPL', 'result': 'bills'},
                             {'merchant_eq': 'paylater', 'result': 'bills'},
                             {'text_contains': 'game studio', 'amount_abs_min': 5, 'amount_abs_max': 15, 'result': 'subs'}]
C.RULES['rename_rules'] = [{'category_eq': 'LOAN_PAYMENTS_BNPL', 'merchant_in': ['big store', 'paylater', ''], 'to': 'PayLater'}]
eq(C.category('BANK_FEES_OVERDRAFT_FEES', 'Overdraft protection to Checking', -35.99, 'Overdraft Protection Withdraw'), 'transfer', 'OD is a transfer')
eq(C.category('LOAN_PAYMENTS_BNPL', 'PayLater', -45.20, 'Big Store'), 'bills', 'BNPL is a bill')
eq(C.clean('Big Store', 'Big Store', 'LOAN_PAYMENTS_BNPL', -45.20, CHK), 'PayLater', 'store-named BNPL renamed PayLater')
eq(C.category('GENERAL_MERCHANDISE_CONVENIENCE_STORES', 'Marathon', -10.0), 'gas', 'round gas-station charge = gas')
eq(C.category('GENERAL_MERCHANDISE_CONVENIENCE_STORES', 'Marathon', -12.39), 'groceries', 'odd-cent gas-station = snacks')
eq(C.category('GENERAL_SERVICES_EDUCATION', 'Craft Studio', -101.2), 'other', 'unknown education charge = other')
eq(C.category('GENERAL_MERCHANDISE_ONLINE_MARKETPLACES', 'Amazon Prime refund', 14.99), 'refund', 'refund')
eq(C.clean('Point Of Sale Withdrawal FOREST GROVE 793 BMFOREST GROVE ORUS', '', 'GENERAL_MERCHANDISE_OTHER_GENERAL_MERCHANDISE', -43.57, ''), 'Bi-Mart', 'Bi-Mart')
eq(C.short_desc(f'Withdrawal Internet Transfer to XXXXXXX{SAV} - Funds Transfer'), 'Internet Transfer to - Funds Transfer', 'desc strips account numbers')
eq(C.category('ENTERTAINMENT_VIDEO_GAMES', 'Game Studio', -9.99, 'GAME STUDIO *SUB'), 'subs', 'monthly game charge is a subscription')
eq(C.category('ENTERTAINMENT_VIDEO_GAMES', 'Game Studio', -49.99, 'Game Studio one-time purchase'), 'fun', 'one-time game purchase is fun, not the subscription')
# subscription bill + credit-card-only subscription: Dec 4 fixture where November's charge never posted
tx_g = [t for t in tx if not (t['merchant'] == 'Game Studio' and t['date'].startswith('2026-11'))]
today_dec = D('2026-12-04'); now_dec = dt.datetime(2026, 12, 4, 9, 2)
mbd = {b['id']: b for b in E.bills_for_month(CFG['bills'], today_dec, tx_g)}
eq('game-sub' in mbd, True, 'game subscription is a checking bill')
eq(mbd['game-sub'].get('paid'), None, 'game subscription unpaid in December (no Nov/Dec charge)')
eq(mbd['game-sub']['amount'], 9.99, 'game subscription amount')
eq(mbd['game-sub']['unseen_note'], "November's charge hasn't posted yet", 'data-driven note while current cycle unmatched')
eq(any(abs(h['amount'] - 49.99) < 0.005 for h in mbd['game-sub']['history']), False, 'one-time purchase is not a subscription payment')
eq([h['date'] for h in mbd['game-sub']['history']], ['2026-10-18'], 'only the monthly charge matches')
eq('ai-assistant' in mbd, False, 'credit-card subscription is not on the checking bills list')
eq(mbd['card-payment'].get('includes'), 'includes AI assistant $20', 'credit-card bill lists the credit-card subscription')
load0 = E.monthly_bill_load([b for b in CFG['bills'] if b['id'] != 'game-sub'], tx_g)
load1 = E.monthly_bill_load(CFG['bills'], tx_g)
eq(round(load1['monthly'] - load0['monthly'], 2), 9.99, 'game subscription is in weekly reserve / bill-load math')
eq(20 in [round(E.learn_bill(b, tx_g).get('amount_last', b['amount']), 2) for b in CFG['bills']], False, 'credit-card subscription amount is not a checking bill')
# credit-card subs must not change checking cashflow vs a config with no credit-card subs
res_dec = E.build(ACC, tx_g, CFG, today_dec, now_dec)
sg = next(s for s in res_dec['subscriptions']['active'] if s['name'] == 'AI assistant')
eq(sg['amount'], 20.0, 'credit-card subscription in Subscriptions')
eq(sg.get('note'), 'On credit card (•9012)', 'credit-card subscription marked with card mask')
eq(sg.get('source'), 'credit_card', 'credit-card subscription source')
cfg_nocredit = copy.deepcopy(CFG); cfg_nocredit['subscriptions_credit'] = []
eq(E.build(ACC, tx_g, cfg_nocredit, today_dec, now_dec)['cashflow'], res_dec['cashflow'], 'credit-card subs do not change checking cashflow')
eq(any(b['id'] == 'game-sub' for b in res_dec['month_bills']), True, 'game subscription in month bills')
eq(any(b.get('name') == 'AI assistant' or b.get('id') == 'ai-assistant' for b in res_dec['month_bills']), False, 'credit-card subscription not in month bills')
cf_ids = [i['id'] for w in res_dec['cashflow']['cushion_weeks'] for i in w['items']]
eq('ai-assistant' in cf_ids, False, 'credit-card subscription not in cashflow cushion weeks')
eq(any(i['id'] == 'game-sub' for w in res_dec['cashflow']['cushion_weeks'] for i in w['items']), True, 'unpaid game subscription is in a future cushion week')
eq(any(o['id'] == 'game-sub' for o in res_dec['cashflow']['bills_before_payday']), False, 'game subscription posts after Dec 9 payday so it is not in bills-before-payday')
# note hides once the current cycle is matched
tx_paid = tx_g + [T('2026-12-18', -9.99, 'Game Studio', 'subs')]
mbp = {b['id']: b for b in E.bills_for_month(CFG['bills'], D('2026-12-20'), tx_paid)}
eq(mbp['game-sub'].get('paid'), True, 'December game subscription charge marks the bill paid')
eq(mbp['game-sub'].get('unseen_note'), None, 'November note hides once the current cycle matches')
C.RULES.clear(); C.RULES.update(saved_rules)
print(f"\nRESULT: {len(fails)} failure(s)"); sys.exit(1 if fails else 0)

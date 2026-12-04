#!/usr/bin/env python3
"""Convert bank transactions CSV (Finance connector `finance_query_account_transactions` CSV, or the compact
id,date,acct,amount,name,merchant,cat,pending format) into MoneyMan `transactions` JSON (stdout).

  tools/finance_csv_to_tx.py tx.csv [more.csv ...] --acct <account_id_or_code>=<last4> ... [--label <last4>=Savings] [--since 2026-09-01]

Merchant names are cleaned, card/account numbers are reduced to last-4, and each row gets a MoneyMan category:
food, groceries, fun, subs, shopping, gas, bills, income, refund, transfer, cash, fees, other
(the app has ONE weekly Spending budget: food + groceries + fun + shopping + gas; categories are informational tags).
Output is sorted newest first and de-duplicated by id. Never commit the CSV inputs."""
import csv, json, os, sys, re, argparse, hashlib

LABELS = {}  # last4 -> friendly account label, filled from --label
# Generic merchant keywords only. Personal/extra merchant rules (an employer that is also a store, specific billers,
# BNPL renames...) live in the gitignored private/config.json under "converter" and are merged in by load_rules().
SUBS = ('spotify', 'paramount', 'apple', 'microsoft', 'youtube', 'amazon prime', 'netflix', 'hulu', 'disney')
GROCERS = ('fred meyer', 'winco', 'kroger', 'albertsons', 'trader joe', 'grocery outlet', 'costco', 'whole foods', 'qfc')
DIGITAL = ('google', 'xbox', 'playstation', 'nintendo', 'epic games', 'roblox', 'itunes', 'fandango', 'cinema', 'theater', 'regal', 'amc')

FUN_MERCHANTS = ('color me mine', 'superhive', 'crossroads gaming', 'movies on tv', 'cinema', 'roblox')
GAS_STATIONS = ('marathon', 'chevron', 'shell', 'arco', 'space age', 'pacific pride', '76 ')

# ---------------------------------------------------------------- private rules (gitignored private/config.json)
RULES = {'extra_subs': [], 'extra_grocers': [], 'extra_digital': [], 'extra_fun_merchants': [], 'extra_gas_stations': [],
         'category_rules': [], 'rename_rules': []}
PRIVATE_CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'private', 'config.json')


def load_private_config(path=PRIVATE_CONFIG):
    """The gitignored personal config, or {} when it doesn't exist (then only generic rules apply)."""
    if path and os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    return {}


def set_rules(conv):
    """Merge converter rules from private/config.json: keyword lists are appended, rule lists replace the defaults."""
    global SUBS, GROCERS, DIGITAL, FUN_MERCHANTS, GAS_STATIONS
    conv = conv or {}
    SUBS = tuple(SUBS) + tuple(conv.get('extra_subs', []))
    GROCERS = tuple(GROCERS) + tuple(conv.get('extra_grocers', []))
    DIGITAL = tuple(DIGITAL) + tuple(conv.get('extra_digital', []))
    FUN_MERCHANTS = tuple(FUN_MERCHANTS) + tuple(conv.get('extra_fun_merchants', []))
    GAS_STATIONS = tuple(GAS_STATIONS) + tuple(conv.get('extra_gas_stations', []))
    RULES['category_rules'] = list(conv.get('category_rules', []))
    RULES['rename_rules'] = list(conv.get('rename_rules', []))


def _rule_matches(rule, c, m, amount, raw):
    """Rule conditions (all present ones must hold): category_eq, merchant_eq, merchant_in, text_contains (merchant + raw),
    raw_contains, raw_contains_any, amount_abs_min/max, amount_abs_eq; 'any_of' = list of sub-rules, one must hold."""
    if 'any_of' in rule:
        return any(_rule_matches(r, c, m, amount, raw) for r in rule['any_of'])
    text = (m + ' ' + (raw or '')).lower(); a = abs(amount)
    if 'category_eq' in rule and c != rule['category_eq']: return False
    if 'merchant_eq' in rule and m.lower() != rule['merchant_eq'].lower(): return False
    if 'merchant_in' in rule and m.lower() not in [x.lower() for x in rule['merchant_in']]: return False
    if 'text_contains' in rule and rule['text_contains'].lower() not in text: return False
    if 'raw_contains' in rule and rule['raw_contains'].upper() not in (raw or '').upper(): return False
    if 'raw_contains_any' in rule and not any(k.upper() in (raw or '').upper() for k in rule['raw_contains_any']): return False
    if 'amount_abs_min' in rule and a < rule['amount_abs_min']: return False
    if 'amount_abs_max' in rule and a > rule['amount_abs_max']: return False
    if 'amount_abs_eq' in rule and abs(a - rule['amount_abs_eq']) > 0.004: return False
    return True


set_rules(load_private_config().get('converter'))


def category(cat, merchant, amount, raw=''):
    """MoneyMan categories (informational). food, groceries, fun, shopping and gas all count toward the weekly Spending budget."""
    c = (cat or '').upper(); m = merchant.lower(); r = (raw or '').upper()
    if r.startswith('OVERDRAFT PROTECTION'): return 'transfer'          # savings -> checking auto-transfer, not a fee
    if c.startswith('INCOME'): return 'income'
    for rule in RULES['category_rules']:                                   # personal rules from private/config.json (first)
        if _rule_matches(rule, c, m, amount, raw): return rule['result']
    if amount > 0 and not c.startswith('TRANSFER'): return 'refund'
    if any(g in m for g in GAS_STATIONS):                                # gas-station rounds ($10/$20/$25) = fuel, odd cents = snacks
        return 'gas' if (c.startswith('TRANSPORTATION_GAS') or abs(amount - round(amount)) < 0.005) else 'groceries'
    if any(f in m for f in FUN_MERCHANTS): return 'fun'
    if c == 'TRANSFER_OUT_WITHDRAWAL': return 'cash'
    if c.startswith('TRANSFER'): return 'transfer'
    if c.startswith('BANK_FEES'): return 'fees'
    if any(s in m for s in SUBS): return 'subs'
    if c.startswith(('RENT_AND_UTILITIES', 'LOAN_PAYMENTS', 'GENERAL_SERVICES_INSURANCE')): return 'bills'
    if c.startswith('TRANSPORTATION_GAS'): return 'gas'
    if c == 'FOOD_AND_DRINK_GROCERIES' or any(g in m for g in GROCERS): return 'groceries'
    if c == 'GENERAL_MERCHANDISE_CONVENIENCE_STORES': return 'groceries'      # convenience-store snacks/food
    if c.startswith('FOOD_AND_DRINK') or 'doordash' in m: return 'food'
    if c.startswith('ENTERTAINMENT') or any(g in m for g in DIGITAL): return 'fun'
    if c.startswith('GENERAL_MERCHANDISE'): return 'shopping'                # other discretionary -> Spending
    return 'other' if amount < 0 else 'income'

def clean(name, merchant, cat, amount, last4):
    n = (name or '').strip(); m = (merchant or '').strip(); c = (cat or '').upper()
    if 'DOORDASH' in n.upper(): return 'DoorDash'
    if c.startswith('INCOME_SALARY') and m: return f'{m} paycheck'
    if n.startswith('ATM Withdrawal'): return 'ATM withdrawal'
    if n.startswith('ATM Deposit'): return 'ATM deposit'
    if n == 'Credit Interest': return 'Interest'
    if n.startswith('Overdraft - Item Paid'): return 'Overdraft fee'
    if n.startswith('Overdraft Protection'):
        return 'Overdraft protection to Checking' if amount < 0 else 'Overdraft protection from Savings'
    if 'BMFOREST' in n.upper() or 'BI-MART' in n.upper(): return 'Bi-Mart'
    if 'SUPERHIVE' in n.upper(): return 'Superhive'
    if 'CROSSROADS GAMI' in n.upper(): return 'Crossroads Gaming'
    if m.lower().startswith('movies on tv'): return 'Movies On TV'
    if m == 'Amazon' and amount > 0 and 'PRIME' in n.upper(): return 'Amazon Prime refund'
    if 'AMAZON PRIME' in n.upper() and amount > 0: return 'Amazon Prime refund'
    t = re.search(r'Transfer (to|from) X+(\d{4})', n)
    if t:
        other = t.group(2); lbl = LABELS.get(other, 'account')
        return f"{'To' if t.group(1) == 'to' else 'From'} {lbl} ••{other}"
    for rule in RULES['rename_rules']:                                   # personal renames from private/config.json
        if _rule_matches(rule, c, m, amount, n): return rule['to']
    if m: return m
    n = re.sub(r'^(Point Of Sale Withdrawal|External Withdrawal|Withdrawal|Deposit)\s+', '', n)
    n = re.sub(r'\d{5,}', '', n)
    return n.strip().title()[:40] or 'Transaction'

def short_desc(raw):
    """Bank description without account/card numbers (kept for matching + the detail sheet)."""
    s = re.sub(r'X{2,}\d{4}', '', raw or ''); s = re.sub(r'\d{5,}', '', s); s = re.sub(r'\s{2,}', ' ', s)
    s = re.sub(r'^(Point Of Sale Withdrawal|External Withdrawal|Withdrawal|Deposit)\s+', '', s.strip())
    return s.strip()[:60]

def convert(paths, amap, since=''):
    out = {}
    for path in paths:
        for r in csv.DictReader(open(path, newline='')):
            acct = r.get('account_id') or r.get('acct') or ''
            cat = r.get('cat') or ''
            if not cat and r.get('category'):
                try: cat = json.loads(r['category']).get('detailed', '')
                except Exception: cat = ''
            merchant = r.get('merchant_name', r.get('merchant', '')) or ''
            amt = round(float(r['amount']), 2)
            if r['date'] < since: continue
            last4 = amap.get(acct, acct[-4:] if acct.isdigit() else '')
            name = clean(r.get('name', ''), merchant, cat, amt, last4)
            tid = hashlib.sha1(r['id'].encode()).hexdigest()[:10]
            raw = r.get('name', '') or ''
            row = {'id': tid, 'date': r['date'], 'merchant': name, 'amount': amt,
                   'category': category(cat, name, amt, raw), 'account': last4,
                   'pending': str(r.get('pending', 'false')).lower() == 'true', 'desc': short_desc(raw)}
            if raw.upper().startswith('OVERDRAFT PROTECTION'): row['od'] = True
            out[tid] = row
    return sorted(out.values(), key=lambda x: (x['date'], x['id']), reverse=True)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('csv', nargs='+')
    ap.add_argument('--acct', action='append', default=[], help='map account id/code to last4, e.g. CHK=1234')
    ap.add_argument('--since', default='')
    ap.add_argument('--label', action='append', default=[], help='friendly name for a last4 in transfer text, e.g. 1234=Savings')
    a = ap.parse_args()
    LABELS.update(dict(x.split('=', 1) for x in a.label))
    json.dump(convert(a.csv, dict(x.split('=', 1) for x in a.acct), a.since), sys.stdout, indent=1, ensure_ascii=False)

if __name__ == '__main__': main()

#!/usr/bin/env python3
"""Fail if any git-tracked/staged file (or the built public/ output that goes to gh-pages) contains the passcode,
exact account balances from private/data.json, plain data files, or anything on the personal-details deny-list.

  tools/check_secrets.py            # tracked + untracked-but-not-ignored files, plus public/ if it exists
  tools/check_secrets.py --public   # only the built public/ output
  tools/check_secrets.py --history  # every blob in every local git ref (used before/after the history wipe)

The deny-list lives in the gitignored private/config.json ("deny_list": {"patterns": [regex...], "allow": [regex...],
"skip_files": [...]}) so the list itself is never published. Allowed exceptions (e.g. the GitHub username in the site
URL) are removed from the text before matching. Run before every commit/push."""
import json, os, re, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
CFG = os.path.join(ROOT, 'private', 'config.json')


def deny():
    if not os.path.exists(CFG):
        sys.exit('SECRET CHECK FAILED: private/config.json (deny-list) is missing')
    d = json.load(open(CFG)).get('deny_list') or {}
    if not d.get('patterns'):
        sys.exit('SECRET CHECK FAILED: private/config.json has no deny_list.patterns')
    return ([re.compile(p, re.I) for p in d['patterns']], [re.compile(p, re.I) for p in d.get('allow', [])],
            set(d.get('skip_files', [])))


def secret_needles():
    needles = []
    if os.path.exists('.passcode'):
        pc = open('.passcode').readline().strip(); needles += [pc, pc.replace('-', ' ')]
    if os.path.exists('private/data.json'):
        d = json.load(open('private/data.json'))
        needles += [f"{a[k]:.2f}" for a in d.get('accounts', []) for k in ('available', 'current') if isinstance(a.get(k), (int, float)) and abs(a[k]) >= 0.005]
        pc_ = d.get('paycheck', {}).get('last_amount'); needles += [f"{pc_:.2f}"] if pc_ else []
    return [n for n in needles if n]


def scan_bytes(label, data, pats, allows, needles, bad):
    s = data.decode('utf-8', errors='ignore')
    for a in allows:
        s = a.sub(' ', s)
    for n in needles:
        if n in s:
            bad.append(f'{label}: contains secret/plain value'); break
    hits = sorted({m.group(0) for p in pats for m in p.finditer(s)})
    if hits:
        bad.append(f'{label}: personal-details deny-list match: {hits[:8]}')


def scan_tree(root, pats, allows, needles, skip, bad, forbidden_names=True):
    for dirpath, _, files in os.walk(root):
        for f in files:
            p = os.path.join(dirpath, f); rel = os.path.relpath(p, root)
            if forbidden_names and (f.endswith(('.csv', '.passcode')) or f in ('data.json', 'kdf.json')):
                bad.append(f'{rel}: forbidden file'); continue
            scan_bytes(rel, open(p, 'rb').read(), pats, allows, needles, bad)


def main():
    args = sys.argv[1:]
    pats, allows, skip = deny(); needles = secret_needles(); bad = []
    if '--history' in args:
        objs = subprocess.run(['git', 'rev-list', '--all', '--objects'], capture_output=True, text=True, check=True).stdout.splitlines()
        seen = set(); n = 0
        for line in objs:
            sha, _, path = line.partition(' ')
            if sha in seen or not path: continue
            seen.add(sha)
            if subprocess.run(['git', 'cat-file', '-t', sha], capture_output=True, text=True).stdout.strip() != 'blob': continue
            if os.path.basename(path) in skip: 
                # still scan it, but ignore wordlist words? keep strict: scan anyway except listed skip files
                continue
            n += 1
            scan_bytes(f'{sha[:8]}:{path}', subprocess.run(['git', 'cat-file', 'blob', sha], capture_output=True).stdout, pats, allows, needles, bad)
        print(f'history: scanned {n} blobs')
    else:
        if '--public' not in args:
            files = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard'], capture_output=True, text=True, check=True).stdout.split()
            for f in files:
                if f.endswith('.csv') or f.startswith(('private/', 'public/')) or f in ('.passcode', 'data.json'): bad.append(f'{f}: forbidden file'); continue
                if f in skip or not os.path.isfile(f): continue
                scan_bytes(f, open(f, 'rb').read(), pats, allows, needles, bad)
        if os.path.isdir('public'):
            pb = []
            scan_tree('public', pats, allows, needles, skip, pb)
            bad += [f'public/{b}' if not b.startswith('public') else b for b in pb]
    if bad:
        sys.exit('SECRET CHECK FAILED:\n  ' + '\n  '.join(sorted(set(bad))))
    print('secret check ok')


if __name__ == '__main__':
    main()

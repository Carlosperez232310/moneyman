#!/usr/bin/env bash
# Build and publish public/ to the gh-pages branch -> https://carlosperez232310.github.io/moneyman/
# Only the static shell + the ENCRYPTED data.enc.json are published. Refuses to publish anything that looks plain
# or anything on the personal-details deny-list (private/config.json).
# gh-pages is ALWAYS a single fresh orphan commit (git init in a temp dir + force-push), so old encrypted blobs and
# old shells never pile up in its history.
set -euo pipefail
cd "$(dirname "$0")/.."
./tools/build.sh
[ -f public/data.enc.json ] || { echo "missing public/data.enc.json — run tools/update_data.py first" >&2; exit 1; }
python3 - <<'PY'
import json, os, sys, re
env = json.load(open('public/data.enc.json'))
assert set(env) == {'v', 'kdf', 'cipher', 'ct'} and env['kdf']['iterations'] >= 600000 and env['cipher']['name'] == 'AES-GCM', 'data.enc.json is not an encrypted envelope'
pc = open('.passcode').readline().strip() if os.path.exists('.passcode') else None
secrets_ = []  # exact balances from the private plain JSON must never appear in shipped files
if os.path.exists('private/data.json'):
    d = json.load(open('private/data.json'))
    secrets_ = [f"{a[k]:.2f}" for a in d.get('accounts', []) for k in ('available', 'current') if isinstance(a.get(k), (int, float)) and abs(a[k]) >= 0.005]
for root, _, files in os.walk('public'):
    for f in files:
        p = os.path.join(root, f)
        if f.endswith(('.csv', '.passcode')) or f in ('data.json', 'kdf.json'): sys.exit(f'refusing to publish {p}')
        if f.endswith(('.html', '.js', '.json', '.css')):
            s = open(p, encoding='utf-8', errors='ignore').read()
            if pc and pc in s: sys.exit(f'passcode found in {p}')
            if f != 'data.enc.json' and ('"transactions"' in s or '"accounts"' in s or any(v and v in s for v in secrets_)):
                sys.exit(f'plain data found in {p}')
print('publish check ok')
PY
python3 tools/check_secrets.py --public
STAGE=$(mktemp -d /tmp/moneyman-pages.XXXX)
cp -r public/. "$STAGE/" && touch "$STAGE/.nojekyll"
cd "$STAGE"
git init -q -b gh-pages   # fresh repo -> the pushed gh-pages has exactly one orphan commit
# commit identity: repo-local git config if set, else the identity of the latest main commit (no name stored in this script)
AN=$(git -C "$OLDPWD" config user.name || git -C "$OLDPWD" log -1 --format=%an main)
AE=$(git -C "$OLDPWD" config user.email || git -C "$OLDPWD" log -1 --format=%ae main)
git add -A
git -c user.name="$AN" -c user.email="$AE" commit -qm "Deploy MoneyMan $(date +%Y-%m-%dT%H:%M)"
git push -qf "https://github.com/Carlosperez232310/moneyman.git" gh-pages
cd / && rm -rf "$STAGE"
echo "published -> https://carlosperez232310.github.io/moneyman/"

#!/usr/bin/env python3
"""
Monthly watch for Brockley Beat, his asks of 28 November 2026. It mails him
when something new turns up and changes nothing in the bot:

1. Outlets. Has an outlet the bot links to, and does not yet tag, gained a
   Bluesky account? A handle on the outlet's own domain is certain; a
   profile the outlet's homepage links to is confirmed; a profile whose bio
   names the domain is a candidate for him to check. Only confirmed
   accounts belong in OUTLET_ACCOUNTS, and only he adds them.
2. Cameras. Is there a new webcam near Brockley that is not a TfL traffic
   camera? Asks Windy's webcam API (free key, Keychain service
   `windy-webcams-api`). On 28 November 2026 every camera Windy listed
   within 4 km of SE4 was TfL's, and the only live sky camera near was
   "Ministry Way Weather", about 6 km east in SE9.

A check that cannot be made is reported NOT CHECKED and never advances the
remembered state, so a month offline cannot swallow a find. The first run
reports everything it sees as a baseline rather than seeding silently.

    python3 brockley_watch.py            # check, mail anything new, remember it
    python3 brockley_watch.py --stdout   # check and print; mail nothing, remember nothing

Exit 0 nothing new, 1 something new, 2 something NOT CHECKED.
"""

import argparse
import json
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

import brockley_post as bp

STATE = Path(__file__).resolve().parent / 'data' / 'watch_state.json'
ESTATE_MAIL = Path.home() / 'Scripts' / 'estate_mail.py'
BSKY = 'https://public.api.bsky.app/xrpc/'
WINDY = 'https://api.windy.com/webcams/api/v3/webcams'
CENTRE = (51.462, -0.035)        # Brockley station, near enough
RADIUS_KM = 7                    # takes in Ministry Way, about 6 km east
KEYCHAIN = 'windy-webcams-api'
# Where a feed lives somewhere other than the outlet's own site.
DOMAIN_FOR = {'BBC News': 'bbc.co.uk'}
# Not the outlet's own account, whatever the bio says: RSS mirrors calling
# themselves unofficial, and Bridgy Fed copies of a website. Seen on the
# first run, 28 November 2026: three unofficial BBC bots and The
# Standard's bridged site.
NOT_THE_OUTLET = re.compile(r'\bun-?official\b|\bnot official\b|não oficial|\bbridged from\b', re.I)


def get_json(url, headers=()):
    cmd = ['curl', '-s', '-f', '--max-time', '30']
    for h in headers:
        cmd += ['-H', h]
    try:
        r = subprocess.run(cmd + [url], capture_output=True, text=True, timeout=40)
        return json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def outlets():
    """{outlet: domain} for every outlet the bot reads and does not yet tag."""
    out = {}
    for name, url in bp.FEEDS:
        host = urllib.parse.urlsplit(url).netloc.lower().removeprefix('www.')
        if name not in bp.OUTLET_ACCOUNTS:
            out.setdefault(name, DOMAIN_FOR.get(name, host))
    return out


def homepage_profiles(domain, fetcher=bp.fetch):
    page = fetcher(f'https://{domain}/') or fetcher(f'https://www.{domain}/')
    if page is None:
        return None
    return sorted(set(re.findall(r'bsky\.app/profile/([a-z0-9.\-]+)', page, re.I)))


def check_outlets(get=get_json, home=homepage_profiles):
    """([finding dict], [not-checked reason])."""
    found, failed = [], []
    for name, domain in outlets().items():
        for handle in (domain, 'www.' + domain):
            d = get(BSKY + 'com.atproto.identity.resolveHandle?handle=' + handle)
            if d and d.get('did'):
                found.append({'key': f'outlet:{handle}', 'what': f'{name}: handle @{handle} '
                              f'(on its own domain, certain), {d["did"]}'})
        linked = home(domain)
        if linked is None:
            failed.append(f'{name}: homepage unreadable')
        else:
            for handle in linked:
                found.append({'key': f'outlet:{handle}', 'what': f'{name}: its homepage links '
                              f'@{handle} (confirmed)'})
        s = get(BSKY + 'app.bsky.actor.searchActors?limit=10&q=' + urllib.parse.quote(name))
        if s is None:
            failed.append(f'{name}: Bluesky search failed')
            continue
        for a in s.get('actors', []):
            bio = a.get('description') or ''
            if a['handle'].endswith('.brid.gy') or NOT_THE_OUTLET.search(bio):
                continue
            if domain in bio.lower():
                found.append({'key': f'outlet:{a["handle"]}', 'what': f'{name}: @{a["handle"]} '
                              f'("{a.get("displayName", "")}") names {domain} in its bio (candidate: check it)'})
    return found, failed


def windy_key():
    r = subprocess.run(['security', 'find-generic-password', '-s', KEYCHAIN, '-w'],
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ''


def is_traffic(cam):
    """TfL JamCams, which fill Windy's map of this area: by category, by
    title, or by the 15084... id run they were seen under on 28 November."""
    cats = ' '.join(str(c.get('id', '')) + ' ' + str(c.get('name', ''))
                    for c in cam.get('categories') or []).lower()
    return ('traffic' in cats or 'tfl' in (cam.get('title') or '').lower()
            or str(cam.get('webcamId', '')).startswith('15084'))


def check_cameras(get=get_json, key=windy_key):
    k = key()
    if not k:
        return [], [f'cameras: no Windy API key in the Keychain ({KEYCHAIN})']
    lat, lon = CENTRE
    # Windy pages 50 at a time, nearest first. On 29 November 2026 it listed
    # 239 cameras within 7 km and the first 50 were all TfL's, so reading one
    # page never reached Ministry Way. The free key's offset stops at 1000.
    cams, offset, total = [], 0, None
    while offset <= 1000 and (total is None or offset < total):
        d = get(f'{WINDY}?nearby={lat},{lon},{RADIUS_KM}&limit=50&offset={offset}'
                '&include=categories,location,urls', headers=(f'x-windy-api-key: {k}',))
        if d is None or 'webcams' not in d:
            return [], ['cameras: Windy did not answer']
        cams += d['webcams']
        total = d.get('total', len(cams))
        if not d['webcams']:
            break
        offset += 50
    if total > len(cams):
        return [], [f'cameras: Windy listed {total} but only {len(cams)} could be read']
    found = []
    for cam in cams:
        if is_traffic(cam):
            continue
        loc = cam.get('location') or {}
        found.append({'key': f'camera:{cam.get("webcamId")}',
                      'what': f'camera {cam.get("webcamId")}: {cam.get("title", "")} '
                              f'({loc.get("city", "")}), https://www.windy.com/webcams/{cam.get("webcamId")}'})
    return found, []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stdout', action='store_true')
    args = ap.parse_args()
    try:
        state = json.loads(STATE.read_text())
    except (FileNotFoundError, ValueError):
        state = None
    seen = set((state or {}).get('seen', []))
    o_found, o_failed = check_outlets()
    c_found, c_failed = check_cameras()
    failed = o_failed + c_failed
    new = [f for f in o_found + c_found if f['key'] not in seen]
    first = state is None
    lines = []
    if first and o_failed and not o_found:
        first = False
    if new:
        lines += [('Baseline, first run: everything currently there.' if first else 'New since last month:'), '']
        lines += [f'- {f["what"]}' for f in new]
    if failed:
        lines += ['', 'NOT CHECKED:'] + [f'- {x}' for x in failed]
    report = '\n'.join(lines).strip()
    print(report or 'nothing new')
    if args.stdout:
        return 2 if failed else (1 if new else 0)
    if new:
        lines.append('\nOutlet accounts are only tagged once he adds them to OUTLET_ACCOUNTS in '
                     'brockley_post.py; a camera needs its owner\'s permission before any use.')
        subprocess.run([sys.executable, str(ESTATE_MAIL), f'[brockley beat] watch: {len(new)} new',
                        '--plain'], input='\n'.join(lines), text=True, capture_output=True, timeout=120)
    # Each half is remembered only if it ran cleanly: a check that failed
    # must not mark anything seen, and a missing Windy key must not make the
    # outlet findings come round again every month.
    keep = set(seen)
    if not o_failed:
        keep |= {f['key'] for f in o_found}
    if not c_failed:
        keep |= {f['key'] for f in c_found}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({'seen': sorted(keep)}, indent=1))
    return 2 if failed else (1 if new else 0)


if __name__ == '__main__':
    sys.exit(main())

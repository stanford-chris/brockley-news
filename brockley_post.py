#!/usr/bin/env python3
"""
Brockley headlines for Bluesky, a public service.

Two lanes, each post a headline or a line of text above a link card:

1. News. Headlines from local outlets' own RSS feeds, each posted once,
   when the headline or the outlet's summary names a place in the Brockley
   area (PLACES). Lewisham as a whole is deliberately not enough (his call,
   28 November 2026: "confine it to [Brockley] as much as possible"). Only
   these outlets are read, so a content farm whose headline happens to name
   the place never gets in (one did in the daily digest, 28 November 2026,
   through Google News). The full article text is not searched: a Bakerloo
   extension story mentioned Brockley only in passing in its body.
2. Openings. Premises in SE4 that are new on the Food Standards Agency's
   hygiene register (Lewisham is local authority 110). The register has no
   "registered on" date, so "new" means an FHRSID this bot has not seen.

Sources were chosen 28 November 2026 after checking each live. Google News
is left out: its links go through news.google.com, and turning one into the
outlet's own link needs an undocumented Google call. So News Shopper and
London Now, which have no feed this Mac can read (403), are missing for now.

The first run records everything currently in the feeds and the register
and posts nothing, so launch day is not a dump of the back catalogue.
Posting happens only in London daytime (POST_HOURS), at most MAX_PER_RUN
posts a run, oldest first; the rest wait for the next hourly run.

Requires the app password in the Keychain:
    security add-generic-password -a <HANDLE> -s brockleynews-bluesky -w

Usage:
    python3 brockley_post.py             # post what is new
    python3 brockley_post.py --dry-run   # print it, post nothing, write no state
"""

import argparse
import email.utils
import html
import json
import re
import subprocess
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HANDLE = ''                      # set once the account exists
KEYCHAIN_SERVICE = 'brockleynews-bluesky'
STATE_FILE = Path(__file__).resolve().parent / 'data' / 'state.json'
UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 '
      '(KHTML, like Gecko) Version/18.0 Safari/605.1.15')
LONDON = ZoneInfo('Europe/London')
POST_HOURS = range(7, 23)        # 7:00 to 22:59 London time
MAX_PER_RUN = 3
WINDOW_HOURS = 48                # a story older than this is never posted
KEEP_DAYS = 14                   # how long a posted story is remembered
MAX_IMAGE_BYTES = 950_000
POST_LIMIT = 300                 # Bluesky's limit, in graphemes

# (outlet, feed). All checked live 28 November 2026; every one is filtered
# by PLACES.
FEEDS = (
    ('The Lewisham Letter', 'https://lewishamletter.co.uk/feed/'),
    ('Ladywell Live', 'https://ladywell-live.org/feed/'),
    ('Eastlondonlines', 'https://www.eastlondonlines.co.uk/category/lewisham/feed/'),
    ('My London', 'https://www.mylondon.news/all-about/lewisham?service=rss'),
    ('My London', 'https://www.mylondon.news/all-about/brockley?service=rss'),
    ('Southwark News', 'https://southwarknews.co.uk/feed/'),
    ('Greenwich Wire', 'https://greenwichwire.co.uk/feed/'),
    ('BBC News', 'https://feeds.bbci.co.uk/news/england/london/rss.xml'),
    ('The Standard', 'https://www.standard.co.uk/news/london/rss'),
)
# The Brockley area, his choice 28 November 2026. Ladywell is mostly SE13
# but stays in: Ladywell Live was the best source of nearby stories when
# measured. Lewisham, Catford, Deptford, New Cross, Sydenham, Forest Hill,
# Blackheath and Lee Green were dropped that day.
PLACES = ('Brockley', 'Crofton Park', 'Hilly Fields', 'Honor Oak', 'Ladywell',
          'Telegraph Hill', 'SE4')
PLACE_RE = re.compile(r'\b(?:' + '|'.join(re.escape(p) for p in PLACES) + r')\b', re.I)

FSA_URL = ('https://api.ratings.food.gov.uk/Establishments'
           '?localAuthorityId=110&pageSize=5000')
FSA_DISTRICT = 'SE4'
# Places someone could walk into, with how a post names them. Home caterers,
# schools and care homes register too, and are left out.
FSA_TYPES = {
    'Restaurant/Cafe/Canteen': 'restaurant or café',
    'Takeaway/sandwich shop': 'takeaway',
    'Pub/bar/nightclub': 'pub or bar',
    'Retailers - other': 'shop',
    'Retailers - supermarkets/hypermarkets': 'supermarket',
    'Hotel/bed & breakfast/guest house': 'hotel or B&B',
}
# More new IDs than this at once is the register being reloaded, not a
# wave of openings: record them, post none.
FSA_MAX_NEW = 15


# -- fetching -----------------------------------------------------------------

def fetch(url, headers=(), binary=False):
    """curl -sL with a browser user agent; the body, or None."""
    cmd = ['curl', '-sL', '-f', '--max-time', '30', '-A', UA]
    for h in headers:
        cmd += ['-H', h]
    try:
        r = subprocess.run(cmd + [url], capture_output=True, text=not binary, timeout=40)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0 or not r.stdout:
        return None
    return r.stdout


def parse_rss(text):
    """[{title, link, published, summary}] from RSS 2.0 text; ValueError if
    unreadable. The summary is the item's description with tags removed."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ValueError(str(e)) from e
    items = []
    for item in root.iter('item'):
        title = ' '.join(html.unescape(item.findtext('title') or '').split())
        link = (item.findtext('link') or '').strip()
        if not title or not link:
            continue
        try:
            published = email.utils.parsedate_to_datetime(item.findtext('pubDate') or '')
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue        # undated items cannot be held to the window
        summary = re.sub(r'<[^>]+>', ' ', item.findtext('description') or '')
        summary = ' '.join(html.unescape(summary).split())
        # WordPress ends every summary "The post X appeared first on Ladywell
        # Live.", which would make every Ladywell Live story local.
        summary = re.sub(r'\s*The post .* appeared first on .*$', '', summary)
        items.append({'title': title, 'link': clean_link(link), 'published': published,
                      'summary': summary})
    return items


def clean_link(url):
    """The link without utm_ tracking parameters."""
    p = urllib.parse.urlsplit(html.unescape(url))
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
         if not k.lower().startswith('utm_')]
    return urllib.parse.urlunsplit(p._replace(query=urllib.parse.urlencode(q)))


def title_key(title):
    return 't:' + re.sub(r'[^a-z0-9]+', ' ', title.lower()).strip()


def link_key(link):
    p = urllib.parse.urlsplit(link)
    return 'u:' + p.netloc.lower().removeprefix('www.') + p.path.rstrip('/')


def is_local(title, summary=''):
    """A Brockley-area place in the headline or summary. "Obituary" aside:
    Brockley is also a surname (an Albany, NY one reached Google News)."""
    if 'obituary' in title.lower():
        return False
    return bool(PLACE_RE.search(title) or PLACE_RE.search(summary))


def collect_news(now, fetcher=fetch):
    """(stories newest-last within the window, outlets that failed)."""
    cutoff = now - timedelta(hours=WINDOW_HOURS)
    stories, failed, seen = [], [], set()
    for outlet, url in FEEDS:
        text = fetcher(url)
        try:
            items = parse_rss(text) if text else None
        except ValueError:
            items = None
        if items is None:
            failed.append(f'{outlet} ({url})')
            continue
        for it in items:
            if it['published'] < cutoff or it['published'] > now + timedelta(hours=1):
                continue
            if not is_local(it['title'], it['summary']):
                continue
            keys = {title_key(it['title']), link_key(it['link'])}
            if keys & seen:
                continue
            seen |= keys
            stories.append(dict(it, outlet=outlet, keys=sorted(keys)))
    stories.sort(key=lambda s: s['published'])
    return stories, failed


def current_premises(fetcher=fetch):
    """{FHRSID: establishment} for walk-in premises in SE4, or None if the
    register could not be read or came back implausibly empty."""
    text = fetcher(FSA_URL, headers=('x-api-version: 2', 'Accept: application/json'))
    if not text:
        return None
    try:
        establishments = json.loads(text)['establishments']
    except (ValueError, KeyError, TypeError):
        return None
    out = {}
    for e in establishments:
        try:
            if not (e.get('PostCode') or '').upper().strip().startswith(FSA_DISTRICT + ' '):
                continue
            if e.get('BusinessType') not in FSA_TYPES or not (e.get('AddressLine1') or '').strip():
                continue
            out[int(e['FHRSID'])] = e
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out or None


# -- composing ----------------------------------------------------------------

def opening_text(e):
    name = ' '.join((e.get('BusinessName') or '').split())
    address = ', '.join(p.strip() for p in (e.get('AddressLine1'), e.get('AddressLine2'))
                        if p and p.strip() and p.strip().lower() != 'london')
    kind = FSA_TYPES[e['BusinessType']]
    return f'New on the food hygiene register in SE4: {name}, {kind}, {address}.'


def opening_url(fhrsid):
    return f'https://ratings.food.gov.uk/business/{fhrsid}'


def fit(text, limit=POST_LIMIT):
    return text if len(text) <= limit else text[: limit - 1].rstrip() + '…'


def og_tags(page):
    """{og:title, og:description, og:image} from an HTML page, either
    attribute order."""
    tags = {}
    for m in re.finditer(r'<meta\s[^>]*>', page, re.I):
        tag = m.group(0)
        prop = re.search(r'(?:property|name)=["\'](og:(?:title|description|image))["\']', tag, re.I)
        content = re.search(r'content=["\']([^"\']*)["\']', tag, re.I)
        if prop and content and prop.group(1).lower() not in tags:
            tags[prop.group(1).lower()] = html.unescape(content.group(1)).strip()
    return tags


# -- state --------------------------------------------------------------------

def load_state(path=STATE_FILE):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None


def save_state(state, path=STATE_FILE):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True), encoding='utf-8')
    tmp.replace(path)


def plan(state, stories, premises, now):
    """What to post this run and the state to keep, without posting.
    Returns (queue, state). queue items: {kind, text, url, keys|fhrsid}."""
    state = json.loads(json.dumps(state)) if state else None
    if state is None:
        state = {'posted': {}, 'fsa_seen': [], 'fsa_pending': [], 'seeded_at': now.isoformat()}
        for s in stories:
            for k in s['keys']:
                state['posted'][k] = now.isoformat()
        state['fsa_seen'] = sorted(premises or {})
        return [], state

    cutoff = (now - timedelta(days=KEEP_DAYS)).isoformat()
    state['posted'] = {k: v for k, v in state['posted'].items() if v >= cutoff}

    if premises:
        seen = set(state['fsa_seen'])
        if not seen:
            # The register failed on the seeding run: record, do not post.
            state['fsa_seen'] = sorted(premises)
        else:
            new = sorted(set(premises) - seen)
            if len(new) <= FSA_MAX_NEW:
                state['fsa_pending'] += [{'fhrsid': i, 'text': opening_text(premises[i]),
                                          'name': ' '.join(premises[i]['BusinessName'].split())}
                                         for i in new]
            else:
                print(f'register: {len(new)} new IDs at once, taken as a reload, none posted')
            state['fsa_seen'] = sorted(seen | set(premises))

    queue = [{'kind': 'news', 'text': fit(s['title']), 'url': s['link'], 'keys': s['keys'],
              'outlet': s['outlet'], 'title': s['title']}
             for s in stories if not any(k in state['posted'] for k in s['keys'])]
    queue += [{'kind': 'opening', 'text': fit(p['text']), 'url': opening_url(p['fhrsid']),
               'fhrsid': p['fhrsid'], 'name': p.get('name', '')} for p in state['fsa_pending']]
    return queue, state


def mark_posted(state, item, now):
    if item['kind'] == 'news':
        for k in item['keys']:
            state['posted'][k] = now.isoformat()
    else:
        state['fsa_pending'] = [p for p in state['fsa_pending'] if p['fhrsid'] != item['fhrsid']]


# -- posting ------------------------------------------------------------------

def keychain_password(account, service):
    r = subprocess.run(['security', 'find-generic-password', '-a', account, '-s', service, '-w'],
                       capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f'No Keychain password for {account} / {service}')
    return r.stdout.strip()


def login(retries=4):
    from atproto import Client, exceptions
    if not HANDLE:
        raise RuntimeError('HANDLE is not set: the account does not exist yet')
    password = keychain_password(HANDLE, KEYCHAIN_SERVICE)
    last = None
    for attempt in range(retries):
        try:
            c = Client()
            c.login(HANDLE, password)
            return c
        except exceptions.NetworkError as exc:
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f'Could not log in after {retries} attempts: {last}')


def card_fields(item, fetcher=fetch):
    """(title, description, image URL or '') for the link card. The page's
    own tags where it can be read; else the headline and the outlet."""
    tags = {}
    page = fetcher(item['url'])
    if page:
        tags = og_tags(page)
    if item['kind'] == 'news':
        title = tags.get('og:title') or item['title']
        description = tags.get('og:description') or item['outlet']
    else:
        # The register's pages carry no og tags (checked 28 November 2026).
        title = item.get('name') or 'Food hygiene rating'
        description = 'Food hygiene rating: Food Standards Agency'
    return title, description, tags.get('og:image', '')


def send(client, item):
    from atproto import models
    title, description, image = card_fields(item)
    thumb = None
    if image:
        data = fetch(urllib.parse.urljoin(item['url'], image), binary=True)
        if data and 2000 < len(data) <= MAX_IMAGE_BYTES:
            try:
                thumb = client.upload_blob(data).blob
            except Exception as exc:          # a card without a picture still posts
                print(f'  thumbnail upload failed: {exc}')
    embed = models.AppBskyEmbedExternal.Main(external=models.AppBskyEmbedExternal.External(
        uri=item['url'], title=title, description=description, thumb=thumb))
    return client.send_post(text=item['text'], embed=embed, langs=['en'])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    now = datetime.now(timezone.utc)

    stories, failed = collect_news(now)
    for f in failed:
        print(f'feed unreadable: {f}')
    premises = current_premises()
    if premises is None:
        print('food hygiene register unreadable')
    if len(failed) == len(FEEDS) and premises is None:
        print('nothing could be read; no heartbeat written')
        return 1

    state = load_state()
    seeding = state is None
    queue, state = plan(state, stories, premises, now)
    if seeding:
        print(f'first run: recorded {len(stories)} stories and {len(state["fsa_seen"])} '
              f'premises, posted nothing')
    hour = now.astimezone(LONDON).hour
    if hour not in POST_HOURS:
        print(f'{len(queue)} waiting; {hour}:00 in London is outside posting hours')
        queue_now = []
    else:
        queue_now = queue[:MAX_PER_RUN]
        if len(queue) > MAX_PER_RUN:
            print(f'{len(queue) - MAX_PER_RUN} more wait for the next run')

    if args.dry_run:
        for item in queue:
            mark = 'POST' if item in queue_now else 'wait'
            print(f'[{mark}] {item["text"]}\n        {item["url"]}')
        if not queue:
            print('nothing new')
        return 0

    client = login() if queue_now else None
    for item in queue_now:
        send(client, item)
        mark_posted(state, item, now)
        save_state(state)          # after each post, so a crash cannot repost
        print(f'posted: {item["text"]}')
    state['last_run_at'] = now.isoformat()
    save_state(state)
    return 0


if __name__ == '__main__':
    sys.exit(main())

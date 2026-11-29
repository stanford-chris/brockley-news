"""
Brockley Beat's first-week review, his call 28 November 2026 ("show me the
posts before they go out", then "first week only"). Until REVIEW_UNTIL,
nothing posts until he has seen it:

  1. Each hourly run drafts what it would post (Claude's line, tags, card),
     draws each draft as it would look in the feed, and mails every draft
     still undecided as a numbered list, but only when something new joined.
  2. He answers in Claude with "bb 2, 4" (REJECT those numbers, approve the
     rest, as with gip) or "bb none" (approve them all), which runs
     `brockley_post.py --decide "<numbers>"` against the latest mail.
  3. Approved drafts post on the next hourly run in posting hours, exactly
     as he saw them: the text is not written again.

From REVIEW_UNTIL the bot posts by itself. Drafts still undecided then stay
held until decided; nothing he has not seen posts.

Only REVIEWED_KINDS are held, his call 29 November 2026 (he goes to bed
early in London's day, so overnight drafts waited half a day): news, whose
line Claude writes; and food premises openings and ratings. Every other kind
is templated from its data and posts within posting hours as it would after
the review week. Reposts left the review on 30 November 2026, his call
("reposts should go out immediately during the review period"): a
Southeastern signalling fault at Lewisham sat in review for hours.
"""

import base64
import html
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

# Seven days from launch: posts are reviewed through 4 December, London time.
REVIEW_UNTIL = datetime(2026, 12, 5, tzinfo=ZoneInfo('Europe/London'))
ESTATE_MAIL = Path.home() / 'Scripts' / 'estate_mail.py'
SUBJECT = '[brockley beat] review'
MAX_DRAFTS = 15                  # per mail; the rest wait for the next one
REVIEWED_KINDS = ('news', 'opening', 'rating')   # the rest skip review
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'


def in_review(now):
    return now < REVIEW_UNTIL


def item_id(item):
    if item['kind'] == 'news':
        return 'news:' + item['keys'][0]
    import brockley_post
    if item['kind'] in brockley_post.KEYED_KINDS:
        return f'{item["kind"]}:{item["for"]}'
    return f'{item["kind"]}:{item["fhrsid"]}'


def review_state(state):
    return state.setdefault('review', {'held': {}, 'approved': [], 'last_mail': None})


def in_hand(state):
    """Ids already held for review or approved: the planner must not draft
    them again."""
    r = review_state(state)
    return set(r['held']) | {item_id(i) for i in r['approved']}


# -- the picture of a post ---------------------------------------------------

PREVIEW_CSS = """
html,body{margin:0;background:#FF00FF}
.post{width:560px;box-sizing:border-box;background:#fff;padding:14px 16px;display:flex;gap:10px;
      font:15px/1.4 -apple-system,BlinkMacSystemFont,"Helvetica Neue",sans-serif;color:#0b0f14}
.av{width:42px;height:42px;border-radius:50%;flex:none;background:#1d2433}
.body{flex:1;min-width:0}.meta{color:#6f869f}.meta b{color:#0b0f14}
.text{margin:2px 0 8px;white-space:pre-wrap}.tag,.lnk{color:#1083fe}
.card{border:1px solid #d4dbe2;border-radius:12px;overflow:hidden}
.card img{display:block;width:100%;aspect-ratio:1.91/1;object-fit:cover;border-bottom:1px solid #d4dbe2}
.ci{padding:10px 12px}.ct{font-weight:600}.cd{color:#42576c;font-size:13.5px;margin-top:2px}
.cu{color:#6f869f;font-size:12.5px;margin-top:6px;border-top:1px solid #e4e8ec;padding-top:6px}
"""


def preview_html(item, text, image, avatar=None):
    """The post as the feed would show it. text is the post's full text
    (line, coverage, tag line); image is the card's picture bytes or None."""
    e = html.escape
    lines = []
    for line in text.split('\n'):
        out = ' '.join(f'<span class="tag">{e(w)}</span>' if w.startswith('#') else e(w)
                       for w in line.split(' '))
        if line.startswith('Covered by ') and item.get('coverage'):
            out = 'Covered by <span class="lnk">' + e(item['coverage'][0]) + '</span>'
        lines.append(out)
    url = item.get('url') or ''
    title, desc = (item.get('card') or ('', ''))[:2]
    pic = (f'<img src="data:image/png;base64,{base64.b64encode(image).decode()}">' if image else '')
    host = re.sub(r'^www\.', '', url.split('/')[2]) if '//' in url else ''
    av = (f'<img class="av" src="data:image/png;base64,{base64.b64encode(avatar).decode()}">'
          if avatar else '<div class="av"></div>')
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{PREVIEW_CSS}</style></head>'
            f'<body><div class="post">{av}<div class="body">'
            f'<div class="meta"><b>Brockley Beat</b> @brockleybeat.bsky.social</div>'
            f'<div class="text">{"<br>".join(lines)}</div>'
            + (f'<div class="card">{pic}<div class="ci"><div class="ct">{e(title)}</div>'
               f'<div class="cd">{e(desc)}</div><div class="cu">{e(host)}</div></div></div>' if url and title else '')
            + '</div></div></body></html>')


def preview_png(page, runner=subprocess.run):
    """PNG bytes of the page cropped to the post, or None. The page sits on
    a magenta sentinel that is cropped away (reference_bsky_card_renderer)."""
    try:
        from PIL import Image, ImageChops
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / 'p.html', Path(d) / 'p.png'
            src.write_text(page, encoding='utf-8')
            runner([CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars',
                    f'--user-data-dir={d}/profile', '--force-device-scale-factor=2',
                    '--window-size=560,1400', '--default-background-color=FF00FFFF',
                    f'--screenshot={out}', src.as_uri()],
                   capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
            if not out.exists():
                return None
            img = Image.open(out).convert('RGB')
            box = ImageChops.difference(img, Image.new('RGB', img.size, (255, 0, 255))).getbbox()
            if not box:
                return None
            crop = Path(d) / 'c.png'
            img.crop(box).save(crop)
            return crop.read_bytes()
    except (OSError, subprocess.TimeoutExpired, ImportError, ValueError):
        return None


# -- the mail ------------------------------------------------------------------

def mail(drafts, previews, send=subprocess.run, log=print):
    """Mails the numbered drafts. drafts: [(id, item, text)]; previews:
    {id: png path}. True if the mail went."""
    # Only the bot itself mails: on 28 November 2026 a test that drove main()
    # without stubbing the scheduled posts sent him a real review mail.
    if send is subprocess.run and Path(sys.argv[0]).name != 'brockley_post.py':
        log('review mail NOT sent: not running as brockley_post.py')
        return False
    n = len(drafts)
    head = (f'{n} Brockley Beat post{"s" if n != 1 else ""} waiting. Nothing posts until you decide. '
            'Reply in Claude with the numbers to REJECT (“bb 2, 4”), or “bb none” to approve them all; '
            'approved posts go out on the next hourly run, 7:00 to 22:59 London time.')
    text, parts, images = [head, ''], [], []
    for i, (iid, item, body) in enumerate(drafts, 1):
        kind = {'news': f'News from {item.get("outlet", "")}', 'opening': 'New food place',
                'rating': 'First hygiene rating', 'weather': f'Weather for {item.get("for")}',
                'property': 'Monthly home sales', 'repost': f'Repost from {item.get("name", "Calico Libraries")}',
                'flood': 'Flood warning', 'metwarning': 'Met Office weather warning', 'planning': 'Weekly planning digest',
                'windrush': 'Windrush line status', 'roadworks': 'Road works', 'police': 'Brockley ward police', 'air': 'Air pollution at Honor Oak Park',
                'southern': 'Southern trains', 'thames': 'Thames Water storm overflow', 'buses': 'Bus disruption', 'rescue': 'Fire brigade animal rescue',
                'fixmystreet': 'Weekly FixMyStreet count', 'inaturalist': 'Weekly iNaturalist sighting',
                'geograph': 'Weekly Geograph photo'}[item['kind']]
        text += [f'{i}. {kind}', *['   ' + x for x in body.split('\n')], f'   {item.get("url") or "(no link)"}', '']
        pic = ''
        if previews.get(iid):
            images.append(previews[iid])
            pic = f'<p><img src="cid:{html.escape(Path(previews[iid]).name)}" style="max-width:560px;width:100%"></p>'
        link = (f'<p><a href="{html.escape(item["url"])}">{html.escape(item["url"])}</a></p>'
                if item.get('url') else '')
        parts.append(f'<h3>{i}. {html.escape(kind)}</h3>{pic}{link}')
    page = ('<html><body style="font-family:-apple-system,Helvetica,sans-serif">'
            f'<p>{html.escape(head)}</p>' + '<hr>'.join(parts) + '</body></html>')
    with tempfile.NamedTemporaryFile('w', suffix='.html', delete=False) as fh:
        fh.write(page)
        page_path = fh.name
    cmd = [sys.executable, str(ESTATE_MAIL), f'{SUBJECT}: {n} post{"s" if n != 1 else ""}',
           '--html', page_path]
    for img in images:
        cmd += ['--image', str(img)]
    try:
        r = send(cmd, input='\n'.join(text), text=True, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log(f'review mail not sent: {exc}')
        return False
    finally:
        Path(page_path).unlink(missing_ok=True)
    if r.returncode != 0:
        log(f'review mail not sent: {(r.stderr or "").strip()[-300:]}')
        return False
    log(f'review mail sent: {n} draft(s), {len(images)} picture(s)')
    return True


# -- deciding ------------------------------------------------------------------

def parse_rejects(spec, count):
    """Set of numbers to reject from "2, 4", "1-3", "1, 2 & 3" or "none".
    ValueError, before anything changes, for anything unreadable or a
    number the mail did not carry."""
    spec = (spec or '').strip().lower()
    if spec == 'none':
        return set()
    if not spec:
        raise ValueError('no numbers given')
    picks = set()
    for part in re.split(r'\s*(?:,|&|\band\b)\s*', spec):
        if not part:
            continue
        m = re.fullmatch(r'(\d+)(?:\s*-\s*(\d+))?', part)
        if not m:
            raise ValueError(f'cannot read {part!r}')
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if a > b or a < 1 or b > count:
            raise ValueError(f'{part!r} is not in the mail, which has {count} post(s)')
        picks |= set(range(a, b + 1))
    return picks


def decide(state, spec, now, reject, log=print):
    """Applies his answer to the latest mail. reject(state, item) records a
    rejected item so it never comes back. Returns [(n, item, 'approved' |
    'rejected' | 'already decided')]; raises ValueError with nothing changed."""
    r = review_state(state)
    last = r.get('last_mail')
    if not last:
        raise ValueError('no review mail on record')
    rejects = parse_rejects(spec, len(last['ids']))
    results = []
    for n, iid in enumerate(last['ids'], 1):
        item = r['held'].pop(iid, None)
        if item is None:
            results.append((n, None, 'already decided'))
            continue
        if n in rejects:
            reject(state, item)
            results.append((n, item, 'rejected'))
        else:
            item['approved_at'] = now.isoformat()
            r['approved'].append(item)
            results.append((n, item, 'approved'))
    return results

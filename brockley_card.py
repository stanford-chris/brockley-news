"""
Picture cards for Brockley Beat's food premises posts: the link card's
thumbnail, drawn in the avatar's style (a London street-name plate on navy,
Gill Sans, SE4 in red). His pick 28 November 2026, over plain text-only
posts: the register carries no photo, so the bot draws its own.

Three kinds: 'opening' (new on the register, usually awaiting inspection),
'rating' (its first food hygiene rating), and since 28 November 2026 (his
call) 'property' (home sales in SE4). The weather is a text post with no
card. Rendered by headless Chrome at 1200 x 628, the 1.91:1 shape Bluesky shows a link card's picture in.
render() returns PNG bytes or None; a post without its picture still goes.
"""

import html
import subprocess
import tempfile
from pathlib import Path

CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
WIDTH, HEIGHT = 1200, 628

CSS = """
html,body{margin:0;width:1200px;height:628px;overflow:hidden;background:#1d2433}
body{font-family:"Gill Sans","Gill Sans MT",sans-serif;color:#fbfaf6;position:relative}
.tag{position:absolute;left:72px;top:62px;font-size:30px;font-weight:600;letter-spacing:5px;color:#ff6b7d}
.name{position:absolute;left:72px;right:72px;top:118px;font-weight:600;line-height:1.05;font-size:104px;
      overflow-wrap:anywhere}
.kind{position:absolute;left:72px;top:var(--kind-top);font-size:38px;color:#c9cfdb}
.plate{position:absolute;left:72px;bottom:64px;background:#fbfaf6;border-radius:10px;padding:8px}
.plate div{border:5px solid #111;border-radius:6px;padding:14px 26px 10px;color:#111;font-size:46px;
           font-weight:600;letter-spacing:3px;white-space:nowrap}
.plate span{color:#c8102e}
.status{position:absolute;right:72px;bottom:82px;font-size:34px;color:#c9cfdb;text-align:right}
.score{position:absolute;right:72px;bottom:56px;text-align:center;color:#fbfaf6}
.score b{display:block;font-size:200px;line-height:.9;font-weight:600}
.score i{font-style:normal;font-size:34px;color:#c9cfdb}
"""

# Shrinks the name until it fits two lines and clears the plate, then sets
# the type line under it. Runs before the screenshot, in the engine that
# draws it, rather than guessing widths offline.
FIT = """<script>
const n=document.querySelector('.name');let s=104;
const lines=()=>Math.round(n.getBoundingClientRect().height/(s*1.05));
while(s>44&&(lines()>2||n.scrollWidth>n.clientWidth)){s-=4;n.style.fontSize=s+'px';}
document.body.style.setProperty('--kind-top',(n.getBoundingClientRect().bottom+14)+'px');
const p=document.querySelector('.plate div'),r=document.querySelector('.status,.score');let q=46;
while(q>22&&document.querySelector('.plate').getBoundingClientRect().right>r.getBoundingClientRect().left-32)
{q-=2;p.style.fontSize=q+'px';}
</script>"""


def card_html(info):
    """info: {mode, name, kind, street, rating}. street may be ''."""
    e = html.escape
    street = e((info.get('street') or '').upper())
    plate = f'{street} <span>SE4</span>' if street else '<span>SE4</span>'
    if info['mode'] == 'rating':
        tag = 'FIRST FOOD HYGIENE RATING'
        right = f'<div class="score"><b>{e(str(info["rating"]))}</b><i>out of 5</i></div>'
    else:
        tag = 'NEW IN SE4'
        # status: already-escaped HTML from the bot ("Food hygiene rating<br>5
        # out of 5") when a new place is rated before it is announced.
        right = f'<div class="status">{info.get("status") or "Awaiting its first<br>hygiene inspection"}</div>'
    kind = e(info['kind'][:1].upper() + info['kind'][1:])
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>'
            f'<div class="tag">{tag}</div><div class="name">{e(info["name"])}</div>'
            f'<div class="kind">{kind}</div><div class="plate"><div>{plate}</div></div>{right}'
            f'{FIT}</body></html>')


EXTRA_CSS = """
.big{position:absolute;left:72px;top:118px;font-size:150px;font-weight:600;line-height:1}
.big small{font-size:70px;color:#c9cfdb;font-weight:500}
.sub{position:absolute;left:72px;top:290px;font-size:44px;color:#fbfaf6}
.rows{position:absolute;left:72px;top:356px;font-size:32px;color:#c9cfdb;line-height:1.35}
.side{position:absolute;right:72px;bottom:72px;font-size:30px;color:#c9cfdb;text-align:right;line-height:1.35}
.side b{color:#fbfaf6;font-weight:600}
"""


def property_html(info):
    """info: {period, n, median, flats, houses, n0, median0} with flats and
    houses as (count, median or None)."""
    e = html.escape
    money = lambda v: f'£{v:,}' if v else '–'
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}{EXTRA_CSS}</style></head><body>'
            f'<div class="tag">HOME SALES IN SE4 · {e(info["period"].upper())}</div>'
            f'<div class="big" style="font-size:130px">{money(info["median"])}</div>'
            f'<div class="sub">median price, {info["n"]} sales</div>'
            f'<div class="rows">Flats: {info["flats"][0]} at {money(info["flats"][1])}<br>'
            f'Houses: {info["houses"][0]} at {money(info["houses"][1])}</div>'
            f'<div class="plate"><div><span>SE4</span></div></div>'
            f'<div class="side">A year earlier<br><b>{info["n0"]} sales at {money(info["median0"])}</b></div>'
            f'</body></html>')


def fixmystreet_html(info):
    """info: {n, kinds: [(name, count)] up to three, ward: (name, count)}.
    His call 29 November 2026: the weekly count gets a drawn card too."""
    e = html.escape
    # One line: a third row ran into the plate. Gill Sans sets its middle dot
    # off-centre, so the gap after it is widened to match the gap before.
    rows = '<span style="margin:0 .25em 0 -.1em"> ·</span> '.join(f'{e(k)} {c}' for k, c in info['kinds'])
    w, wc = info['ward']
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}{EXTRA_CSS}</style></head><body>'
            f'<div class="tag">FIXMYSTREET · THIS WEEK</div>'
            f'<div class="big">{info["n"]}</div>'
            f'<div class="sub">problem{"s" if info["n"] != 1 else ""} reported in the four SE4 wards</div>'
            f'<div class="rows">{rows}</div>'
            f'<div class="plate"><div><span>SE4</span></div></div>'
            f'<div class="side">Most reported in<br><b>{e(w)} ward: {wc}</b></div>'
            f'</body></html>')


def page_for(info):
    if info['mode'] == 'property':
        return property_html(info)
    if info['mode'] == 'fixmystreet':
        return fixmystreet_html(info)
    return card_html(info)


def render(info, runner=subprocess.run):
    """PNG bytes, or None if Chrome is missing or fails."""
    try:
        with tempfile.TemporaryDirectory() as d:
            page, out = Path(d) / 'card.html', Path(d) / 'card.png'
            page.write_text(page_for(info), encoding='utf-8')
            runner([CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars',
                    f'--user-data-dir={d}/profile', '--force-device-scale-factor=1',
                    f'--window-size={WIDTH},{HEIGHT}', f'--screenshot={out}', page.as_uri()],
                   capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
            data = out.read_bytes() if out.exists() else b''
    except (OSError, subprocess.TimeoutExpired):
        return None
    return data if data.startswith(b'\x89PNG') else None


if __name__ == '__main__':       # python3 brockley_card.py: writes two samples here
    for mode, rating in (('opening', None), ('rating', 5)):
        png = render({'mode': mode, 'name': 'LYS', 'kind': 'pub or bar',
                      'street': 'Turnham Road', 'rating': rating})
        Path(f'card-{mode}.png').write_bytes(png or b'')
        print(mode, len(png or b''), 'bytes')

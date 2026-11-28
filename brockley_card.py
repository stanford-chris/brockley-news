"""
Picture cards for Brockley Beat's food premises posts: the link card's
thumbnail, drawn in the avatar's style (a London street-name plate on navy,
Gill Sans, SE4 in red). His pick 28 November 2026, over plain text-only
posts: the register carries no photo, so the bot draws its own.

Two kinds: 'opening' (new on the register, usually awaiting inspection) and
'rating' (its first food hygiene rating). Rendered by headless Chrome at
1200 x 628, the 1.91:1 shape Bluesky shows a link card's picture in.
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


def render(info, runner=subprocess.run):
    """PNG bytes, or None if Chrome is missing or fails."""
    try:
        with tempfile.TemporaryDirectory() as d:
            page, out = Path(d) / 'card.html', Path(d) / 'card.png'
            page.write_text(card_html(info), encoding='utf-8')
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

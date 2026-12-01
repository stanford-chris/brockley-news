"""
The diversion map for a Brockley Beat bus post: the link card's picture,
his pick 1 December 2026 ("Build A") from these options:

  A  the usual route, the stops the notice says are missed crossed out, and
     the roads it says buses go via in a second color (this);
  B  route and missed stops only (says where buses don't go, not where they do);
  C  a routed diversion line through the named roads (could draw a path the
     buses don't take, and the public routing server is not for bots);
  D  a screenshot of TfL's own map (it draws only the usual route: checked);
  E  road shapes from Overpass (the public server refuses automated use:
     "intended for browser-based and human-operated tools", 1 December 2026).

TfL publishes a diversion only as words. Its disruption feed carries no
affected routes or stops for one (the 484's at Sprules Road, checked
1 December 2026), so the map is drawn from what the words name:
  - the usual route and its stops: TfL's Route/Sequence, both directions;
  - "missing the stops 'Endwell Road' and 'Sprules Road'": stops of those names;
  - "diverted via Shardeloes Road and Vesta Road": OpenStreetMap's roads of
    those names near the route, from Nominatim. A long road is many pieces
    and Nominatim gives one unless asked (dedupe=0).
A notice naming neither stops nor roads, or none of them found, gets no map,
and the post goes without a picture, as it did before.

Tiles and Nominatim are OpenStreetMap's: light use (a few posts a week) under
their usage policies, which want an honest User-Agent (a browser's is
refused), Nominatim at most one request a second, and the credit on the image.
"""

import io
import json
import math
import re
import subprocess
import time
import urllib.parse

WIDTH, HEIGHT = 1200, 628          # the link card's picture, as brockley_card draws
SCALE = 2                          # tiles one zoom deeper than the frame, so labels read at card size
UA = 'BrockleyBeat/1.0 (Bluesky bot @brockleybeat.bsky.social)'
TILE = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
NOMINATIM = 'https://nominatim.openstreetmap.org/search'
ROUTE_SEQ = 'https://api.tfl.gov.uk/Line/{route}/Route/Sequence/{direction}'
ROAD_KM = 3.0                      # a named road counts within this of the route
BUS_RED, VIA_BLUE = '#dc241f', '#1c5fd4'
FONT = '/System/Library/Fonts/Supplemental/Arial Bold.ttf'
FONT_REG = '/System/Library/Fonts/Supplemental/Arial.ttf'


def get(url, binary=False):
    """curl with the honest User-Agent; bytes or text, or None."""
    try:
        r = subprocess.run(['curl', '-sL', '-f', '--max-time', '30', '-A', UA, url],
                           capture_output=True, timeout=40)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode or not r.stdout:
        return None
    return r.stdout if binary else r.stdout.decode('utf-8', 'replace')


# -- What the notice names ------------------------------------------------------

QUOTED_RE = re.compile(r"['‘’\"“”]([^'‘’\"“”]{2,60})['‘’\"“”]")
MISSING_RE = re.compile(r"\bmissing (?:the )?(?:bus )?stops?\b([^.]*(?:\.(?=\w)[^.]*)*)", re.I)
VIA_RE = re.compile(r"\bvia\s+(.+?)(?=,?\s+(?:missing|then|before|returning|rejoining|and then|in both)\b|\.(?:\s|$)|$)",
                    re.I | re.S)
ROAD_NUMBER_RE = re.compile(r'^\(?[AB]\d{1,4}\)?\s+')


# "Bus stops between Lewisham Centre and Morley Road will be missed in both
# directions" (Lewisham High Street, 1 December 2026): a range, marked stop by
# stop along the route's own order, his call the same day. Only in a sentence
# that says the stops are missed, closed or not served.
RANGE_RE = re.compile(r"\bstops?\s+between\s+(?:the\s+)?([A-Z][^,.;]*?)\s+and\s+(?:the\s+)?([A-Z][^,.;]*?)"
                      r"(?=\s+(?:will|are|is|in|on|towards|due)\b|[.,;]|$)")
UNSERVED_RE = re.compile(r'\b(?:missed|missing|not (?:be )?served|closed|suspended)\b', re.I)


def named(reason):
    """{'missed': [stop names], 'ranges': [(first, last)], 'via': [road names]}
    from a TfL bus notice."""
    missed = []
    for m in MISSING_RE.finditer(reason):
        missed += [q.strip() for q in QUOTED_RE.findall(m[1])]
    ranges = []
    for sentence in re.split(r'(?<=\.)\s+', reason):
        if UNSERVED_RE.search(sentence):
            ranges += [(a.strip(), b.strip()) for a, b in RANGE_RE.findall(sentence)]
    via = []
    for m in VIA_RE.finditer(reason):
        for part in re.split(r',\s*|\s+and\s+|\s*&\s*', m[1]):
            part = ROAD_NUMBER_RE.sub('', part.strip(' .'))
            if part and part[0].isupper() and part not in via and len(part) < 50:
                via.append(part)
    return {'missed': list(dict.fromkeys(missed)), 'ranges': list(dict.fromkeys(ranges)), 'via': via}


# -- Geometry -----------------------------------------------------------------------

def km(a, b):
    """Distance in km between (lon, lat) points, flat-earth: fine at a few km."""
    dx = (a[0] - b[0]) * 111.32 * math.cos(math.radians((a[1] + b[1]) / 2))
    dy = (a[1] - b[1]) * 110.57
    return math.hypot(dx, dy)


def route_shape(routes, fetcher=get):
    """([lines of (lon, lat)], [[(stop name, lon, lat)] in route order]) for
    the routes, both ways: one list per TfL stop sequence."""
    lines, stops = [], []
    for route in routes:
        for direction in ('outbound', 'inbound'):
            try:
                d = json.loads(fetcher(ROUTE_SEQ.format(route=route.lower(), direction=direction)) or '')
            except ValueError:
                continue
            for s in d.get('lineStrings') or []:
                try:
                    for line in json.loads(s):
                        lines.append([tuple(p) for p in line])
                except (ValueError, TypeError):
                    pass
            for seq in d.get('stopPointSequences') or []:
                stops.append([(st.get('name', ''), st['lon'], st['lat'])
                              for st in seq.get('stopPoint') or [] if st.get('lat') and st.get('lon')])
    return lines, stops


def plain(name):
    """A road's name for matching: TfL writes "St Mildreds Road", OSM "St Mildred's Road"."""
    return re.sub(r"[.'’]", '', name).lower()


def road_shapes(road, near, fetcher=get, pause=1.1):
    """Pieces of the road named, each a list of (lon, lat), within ROAD_KM of
    any point in `near` (the route and the roads found before it). One
    Nominatim request."""
    lons, lats = [p[0] for p in near], [p[1] for p in near]
    pad = 0.05
    q = urllib.parse.urlencode({'q': f'{road}, London', 'format': 'jsonv2', 'polygon_geojson': 1,
                                'dedupe': 0, 'limit': 50, 'bounded': 1,
                                'viewbox': f'{min(lons) - pad},{max(lats) + pad},{max(lons) + pad},{min(lats) - pad}'})
    time.sleep(pause)                                    # Nominatim: at most one a second
    try:
        found = json.loads(fetcher(f'{NOMINATIM}?{q}') or '')
    except ValueError:
        return []
    want = plain(road)
    pieces = []
    sample = near[::max(1, len(near) // 400)]
    for e in found if isinstance(found, list) else []:
        g = e.get('geojson') or {}
        if e.get('category') != 'highway' or plain(e.get('name') or '') != want:
            continue
        if g.get('type') == 'LineString':
            parts = [g['coordinates']]
        elif g.get('type') == 'MultiLineString':
            parts = g['coordinates']
        else:
            continue
        for part in parts:
            part = [tuple(p) for p in part]
            if part and min(km(part[len(part) // 2], s) for s in sample) <= ROAD_KM:
                pieces.append(part)
    return pieces


def gather(routes, reason, fetcher=get, pause=1.1):
    """Everything the map draws, or None when the notice names nothing found."""
    names = named(reason)
    if not names['missed'] and not names['ranges'] and not names['via']:
        return None
    lines, stops = route_shape(routes, fetcher)
    if not lines:
        return None
    near = [p for line in lines for p in line]
    want = {n.lower() for n in names['missed']}
    unserved = [st for seq in stops for st in seq if st[0].lower() in want]
    for first, last in names['ranges']:                  # every stop from first to last, either way round
        for seq in stops:
            at = [i for i, st in enumerate(seq) if st[0].lower() in (first.lower(), last.lower())]
            if len({seq[i][0].lower() for i in at}) == 2:
                unserved += seq[min(at):max(at) + 1]
    missed = []
    for n, lo, la in unserved:                           # one mark for the stops either side of a road
        if all(km((lo, la), m) > 0.06 for m in missed):
            missed.append((lo, la))
    via = {}
    for road in names['via']:              # in the notice's order, each near the route or a road before it
        pieces = road_shapes(road, near, fetcher, pause)
        if pieces:
            via[road] = pieces
            near = near + [p for piece in pieces for p in piece]
    if not missed and not via:
        return None
    return {'lines': lines, 'missed': missed, 'via': clip_roads(via, lines)}


# -- The stretch of each road buses use ------------------------------------------------
# A named road used to be drawn its whole length: Shardeloes Road up to New
# Cross for a diversion round two streets, and for the Lewisham High Street
# notice (eleven roads) a tangle out to New Eltham and Catford. His call
# 1 December 2026 to tidy it. The notice lists the roads in the order buses
# take them, so each is cut to the stretch between where it meets the road
# before it (or, for the first, the usual route) and where it meets the road
# after it (or, for the last, the route again), walked along the road's own
# pieces. OSM's pieces of one road share their end points, so they join into
# one network. A road whose stretch can't be walked (a dual carriageway whose
# two sides don't join, or a gap in what Nominatim returned: Sidcup Road and
# Westhorne Avenue, 1 December 2026) keeps only the points lying between the
# two junctions (between), not its whole length.

def nearest_pair(a, b):
    """(i, j) of the closest point a[i] to b[j]; b thinned for speed."""
    step = max(1, len(b) // 400)
    best = None
    for i, p in enumerate(a):
        for j in range(0, len(b), step):
            d = km(p, b[j])
            if best is None or d < best[0]:
                best = (d, i, j)
    return best[1], best[2]


def walk(pieces, start, end):
    """Points along the road's pieces from start to end (both road points),
    the shortest way, or None when they don't join."""
    import heapq
    graph = {}
    for piece in pieces:
        for p, q in zip(piece, piece[1:]):
            d = km(p, q)
            graph.setdefault(p, []).append((q, d))
            graph.setdefault(q, []).append((p, d))
    if start not in graph or end not in graph:
        return None
    dist, prev, todo = {start: 0.0}, {}, [(0.0, start)]
    while todo:
        d, p = heapq.heappop(todo)
        if p == end:
            break
        if d > dist.get(p, float('inf')):
            continue
        for q, w in graph[p]:
            if d + w < dist.get(q, float('inf')):
                dist[q], prev[q] = d + w, p
                heapq.heappush(todo, (d + w, q))
    if end not in dist:
        return None
    path = [end]
    while path[-1] != start:
        path.append(prev[path[-1]])
    return path[::-1]


def clip_roads(via, lines):
    """{road: [stretch]} with each road cut to the part between its neighbours."""
    route = [p for line in lines for p in line]
    names = list(via)
    points = {r: [p for piece in via[r] for p in piece] for r in names}
    out = {}
    for k, road in enumerate(names):
        pts = points[road]
        before = points[names[k - 1]] if k else route
        after = points[names[k + 1]] if k + 1 < len(names) else route
        start = pts[nearest_pair(pts, before)[0]]
        end = pts[nearest_pair(pts, after)[0]]
        path = walk(via[road], start, end) if start != end else None
        out[road] = [path] if path and len(path) > 1 else between(via[road], start, end)
    return out


def between(pieces, start, end, slack=1.25):
    """The parts of pieces lying between start and end: points whose way
    round by start and end is at most `slack` times the straight line (an
    ellipse round the two), kept as runs so a piece isn't joined across a gap."""
    reach = km(start, end) * slack + 0.05
    out = []
    for piece in pieces:
        run = []
        for p in piece:
            if km(p, start) + km(p, end) <= reach:
                run.append(p)
            else:
                if len(run) > 1:
                    out.append(run)
                run = []
        if len(run) > 1:
            out.append(run)
    return out or pieces


# -- Drawing -------------------------------------------------------------------------

def tile_xy(lon, lat, z):
    """Global pixel position at zoom z (256-pixel Web Mercator tiles)."""
    n = 256 * 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def frame(points, pad=70):
    """The deepest zoom (12 to 17) at which the points fit the frame, and its centre."""
    fw, fh = WIDTH / SCALE, HEIGHT / SCALE
    for z in range(17, 11, -1):
        xs, ys = zip(*(tile_xy(lo, la, z) for lo, la in points))
        if max(xs) - min(xs) <= fw - 2 * pad / SCALE and max(ys) - min(ys) <= fh - 2 * pad / SCALE - 40:
            break
    lo = (min(p[0] for p in points) + max(p[0] for p in points)) / 2
    la = (min(p[1] for p in points) + max(p[1] for p in points)) / 2
    return z, (lo, la)


def draw(shapes, tiles=get):
    """JPEG bytes of the map, or None if a tile could not be had."""
    from PIL import Image, ImageDraw, ImageFont
    focus = list(shapes['missed']) + [p for pieces in shapes['via'].values() for piece in pieces for p in piece]
    z, (clo, cla) = frame(focus)
    z2 = z + 1                                            # tiles one zoom deeper, canvas at SCALE
    cx, cy = tile_xy(clo, cla, z2)
    left, top = cx - WIDTH / 2, cy - HEIGHT / 2 + 20       # a little room for the key at the top
    canvas = Image.new('RGB', (WIDTH, HEIGHT), '#eeeeee')
    for tx in range(int(left // 256), int((left + WIDTH) // 256) + 1):
        for ty in range(int(top // 256), int((top + HEIGHT) // 256) + 1):
            data = tiles(TILE.format(z=z2, x=tx, y=ty), binary=True)
            if not data or not data.startswith(b'\x89PNG'):
                return None
            canvas.paste(Image.open(io.BytesIO(data)).convert('RGB'), (int(tx * 256 - left), int(ty * 256 - top)))
    canvas = Image.blend(canvas, Image.new('RGB', canvas.size, 'white'), 0.25)   # quieter streets under the lines
    d = ImageDraw.Draw(canvas)

    def px(p):
        x, y = tile_xy(p[0], p[1], z2)
        return x - left, y - top

    # Every white edge first, then the colors over them: stroked one by one,
    # the overlapping pieces of a dual carriageway came out ragged.
    strokes = [(line, BUS_RED, 9) for line in shapes['lines']]
    strokes += [(piece, VIA_BLUE, 11) for pieces in shapes['via'].values() for piece in pieces]
    for points, _, width in strokes:
        d.line([px(p) for p in points], fill='white', width=width + 6, joint='curve')
    for points, color, width in strokes:
        d.line([px(p) for p in points], fill=color, width=width, joint='curve')
    for p in shapes['missed']:
        x, y = px(p)
        r = 17
        d.ellipse((x - r, y - r, x + r, y + r), fill='white', outline=BUS_RED, width=5)
        k = 8
        d.line((x - k, y - k, x + k, y + k), fill='#222', width=5)
        d.line((x - k, y + k, x + k, y - k), fill='#222', width=5)

    bold, reg = ImageFont.truetype(FONT, 26), ImageFont.truetype(FONT_REG, 18)
    key = [('line', BUS_RED, 'Usual route')]
    if shapes['via']:
        key.append(('line', VIA_BLUE, 'Diverted via'))
    if shapes['missed']:
        key.append(('stop', BUS_RED, 'Stop not served'))
    x = 24
    widths = [64 + d.textlength(t, font=bold) + 28 for _, _, t in key]
    d.rounded_rectangle((12, 12, 12 + sum(widths) + 12, 64), radius=10, fill='white', outline='#cccccc', width=2)
    for (kind, color, text), w in zip(key, widths):
        if kind == 'line':
            d.line((x, 38, x + 48, 38), fill=color, width=10)
        else:
            d.ellipse((x + 10, 24, x + 38, 52), fill='white', outline=color, width=4)
            d.line((x + 18, 32, x + 30, 44), fill='#222', width=4)
            d.line((x + 18, 44, x + 30, 32), fill='#222', width=4)
        d.text((x + 60, 38), text, font=bold, fill='#222', anchor='lm')
        x += w
    credit = '© OpenStreetMap contributors'
    tw = d.textlength(credit, font=reg)
    d.rectangle((WIDTH - tw - 20, HEIGHT - 30, WIDTH, HEIGHT), fill='white')
    d.text((WIDTH - tw - 10, HEIGHT - 15), credit, font=reg, fill='#333', anchor='lm')
    out = io.BytesIO()
    canvas.save(out, 'JPEG', quality=85, optimize=True)
    return out.getvalue()


def render(spec, fetcher=get, pause=1.1):
    """JPEG bytes of the diversion map for {'routes': [...], 'reason': text}, or
    None: no map is never an error, the post goes without one."""
    try:
        shapes = gather(spec['routes'], spec['reason'], fetcher, pause)
        return draw(shapes, fetcher) if shapes else None
    except Exception as exc:                              # a post without its map still goes
        print(f'  diversion map failed: {exc}')
        return None


if __name__ == '__main__':
    import sys
    data = render({'routes': sys.argv[1].split(','), 'reason': sys.argv[2]})
    if data:
        open(sys.argv[3], 'wb').write(data)
    print(len(data) if data else 'no map')

"""Draw an invented flat city map that is built around the route.

The route's shape is laid down first as a street. The land left over is then cut into blocks by smaller
streets, and the blocks into buildings or parks. So the route always runs along a street and can never
cross a building or a park.
"""
import math
import random

import numpy as np
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

SW, SH = 1080, 1920
ROUTE_STREET = 44      # width of the street the route runs along
THEMES = {
    "day": dict(road="#ffffff", block="#e9e4da", buildings=["#d9d1c3", "#d2c9ba", "#dfd8cc", "#cfc9c4"],
                park="#bfe0b0", tree="#8cc58a", water="#a5d5ee", card="#ffffff"),
    "night": dict(road="#2a3142", block="#36435a", buildings=["#4c5f80", "#546a8d", "#475877", "#5c6484"],
                  park="#1f5a55", tree="#2f7a6c", water="#27507e", card="#1a2130"),
}


def _polys(g):
    return [p for p in getattr(g, "geoms", [g]) if isinstance(p, Polygon) and not p.is_empty]


def _path(g):
    out = ""
    for p in _polys(g):
        for ring in (p.exterior, *p.interiors):
            out += "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in list(ring.coords)[:-1]) + "Z"
    return out


def _axes(p):
    """Centre, long direction, long side and short side of the tightest rectangle around p."""
    c = np.array(p.minimum_rotated_rectangle.exterior.coords)[:4]
    a, b = c[1] - c[0], c[2] - c[1]
    la, lb = np.hypot(*a), np.hypot(*b)
    if la < lb:
        a, la, lb = b, lb, la
    return c.mean(0), a / max(la, 1e-9), la, lb


def _cut(p, gap, r):
    """Split a polygon across its long side, leaving a gap."""
    mid, u, long, short = _axes(p)
    m = mid + u * long * r.uniform(-.12, .12)
    n = np.array([-u[1], u[0]]) * (long + short)
    return _polys(p.difference(LineString([m - n, m + n]).buffer(gap / 2, cap_style="flat")))


def _avenues(street, area):
    """Carry some straight sides of the shape on past its corners, so they read as ordinary city streets."""
    pts = np.array(street.simplify(9).coords)
    closed = np.hypot(*(pts[0] - pts[-1])) < 1
    n = len(pts)
    out = []
    for i in range(n - 1):
        a, b = pts[i], pts[i + 1]
        length = np.hypot(*(b - a))
        if length < 130:
            continue
        for end, d, nxt in ((b, (b - a) / length, i + 2), (a, (a - b) / length, i - 1)):
            if closed:
                nxt = nxt % (n - 1)
            if 0 <= nxt < n:
                e = pts[nxt] - end
                turn = math.degrees(math.acos(np.clip(np.dot(e, d) / max(np.hypot(*e), 1e-9), -1, 1)))
                if turn < 35:
                    continue
            ray = LineString([end + d * 4, end + d * 3000]).intersection(area)
            if ray.is_empty or ray.geom_type != "LineString":
                continue
            # stop at the first street it meets
            hits = ray.intersection(unary_union([street, *out]).buffer(1))
            far = [ray.project(Point(c)) for g in getattr(hits, "geoms", [hits]) if not g.is_empty for c in g.coords]
            far = [f for f in far if f > 30]
            if far:
                ray = LineString([ray.interpolate(0), ray.interpolate(min(far))])
            # skip it if it would run close beside another street
            if ray.length < 60 or ray.buffer(55).intersection(unary_union([street, *out])).length > 260:
                continue
            out.append(ray)
    return out


def city_svg(theme, street, seed):
    """Return SVG elements for a 1080x1920 map. `street` is the route's clean centre line."""
    c, r = THEMES[theme], random.Random(seed)
    street = LineString(street)
    area = box(-60, -60, SW + 60, SH + 60)

    pts = np.array([(-120, 480), (120, 520), (250, 390), (420, 250), (640, 170), (860, 135), (1200, -40)], float)
    if r.random() < .5:
        pts[:, 0] = SW - pts[:, 0]
    u, k = np.linspace(0, 1, 80), np.linspace(0, 1, len(pts))
    h = np.hanning(23)
    h /= h.sum()
    line = np.stack([np.convolve(np.pad(np.interp(u, k, pts[:, i]), 11, mode="edge"), h, "valid") for i in (0, 1)], 1)
    river = LineString(line).buffer(46)

    route_road = street.buffer(ROUTE_STREET / 2)
    roads = unary_union([route_road, *(a.buffer(14) for a in _avenues(street, area))])
    land = area.difference(unary_union([roads, river.buffer(12)]))

    blocks = []

    def split(p):
        if p.area < 60:
            return
        _, _, long, short = _axes(p)
        if long < r.uniform(150, 250):
            blocks.append(p)
            return
        for q in _cut(p, 24 if p.area > 260000 else 14, r):
            split(q)

    for p in _polys(land):
        split(p)

    o = [f'<rect width="{SW}" height="{SH}" fill="{c["road"]}"/>']
    trees = []

    def shape(g, fill):
        g = g.buffer(-3).buffer(3)      # round the corners without growing past the outline
        if not g.is_empty:
            o.append(f'<path d="{_path(g)}" fill="{fill}" fill-rule="evenodd"/>')

    def lots(p, limit):
        _, _, long, short = _axes(p)
        if long < limit:
            if p.area > 300 and short > 13:
                if r.random() < .22 and p.area > 1500:      # L-shaped building
                    mid, ux, lg, sh = _axes(p)
                    corner = affinity.rotate(box(mid[0], mid[1], mid[0] + lg, mid[1] + sh),
                                             math.degrees(math.atan2(ux[1], ux[0])), origin=tuple(mid))
                    p = p.difference(corner)
                if r.random() > .05:
                    shape(p, r.choice(c["buildings"]))
            return
        for q in _cut(p, 5, r):
            lots(q, limit)

    screen = box(-10, -10, SW + 10, SH + 10)
    for b in blocks:
        if not b.intersects(screen):
            continue
        _, _, long, short = _axes(b)
        park = r.random() < .13 or b.area < 2600 or short < 34
        shape(b, c["park"] if park else c["block"])
        if not park:
            for p in _polys(b.buffer(-6, join_style="mitre")):
                lots(p, r.uniform(58, 92))
            continue
        x0, y0, x1, y1 = b.bounds
        for _ in range(int(b.area / 1100)):
            s = r.uniform(6, 12)
            x, y = r.uniform(x0, x1), r.uniform(y0, y1)
            if b.contains(Point(x, y).buffer(s + 4)):
                trees.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{s:.0f}" fill="{c["tree"]}"/>')
    o += trees
    # the river, with the streets crossing it as bridges
    o.append(f'<path d="{_path(river.difference(roads))}" fill="{c["water"]}" fill-rule="evenodd"/>')
    o.append(f'<rect x="44" y="1378" width="992" height="172" rx="44" fill="{c["card"]}" fill-opacity=".93"/>')
    return "".join(o)


def fits_street(trail, street, half_width=7):
    """True if the drawn trail stays inside the route's street all the way."""
    return LineString(street).buffer(ROUTE_STREET / 2).covers(LineString(trail).buffer(half_width))

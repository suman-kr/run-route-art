"""Draw an invented flat city map (streets, buildings, parks, river) that makes room for the route."""
import math
import random

import numpy as np
from PIL import Image, ImageDraw

SW, SH = 1080, 1920
THEMES = {
    "day": dict(road="#ffffff", block="#e9e4da", buildings=["#d9d1c3", "#d2c9ba", "#dfd8cc", "#cfc9c4"],
                park="#bfe0b0", tree="#8cc58a", water="#a5d5ee", card="#ffffff"),
    "night": dict(road="#2a3142", block="#36435a", buildings=["#4c5f80", "#546a8d", "#475877", "#5c6484"],
                  park="#1f5a55", tree="#2f7a6c", water="#27507e", card="#1a2130"),
}


def _mask(pts, w):
    m = Image.new("L", (SW, SH))
    d = ImageDraw.Draw(m)
    d.line(pts, fill=255, width=w, joint="curve")
    for x, y in pts:
        d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=255)
    return m.load()


def _hit(m, pts):
    return any(0 <= x < SW and 0 <= y < SH and m[int(x), int(y)] for x, y in pts)


def _path(pts):
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts)


def city_svg(theme, route, seed):
    """Return SVG elements for a 1080x1920 map. `route` is the trail in the same coordinates."""
    c, r = THEMES[theme], random.Random(seed)
    a = math.radians(r.choice([-1, 1]) * r.uniform(12, 22))
    ca, sa = math.cos(a), math.sin(a)

    def rot(x, y):
        return SW / 2 + x * ca - y * sa, SH / 2 + x * sa + y * ca

    near, tree_near = _mask(route, 74), _mask(route, 58)

    # river across the top corner, mirrored for some seeds
    pts = np.array([(-60, 500), (120, 540), (250, 410), (420, 270), (640, 190), (860, 155), (1140, 0)], float)
    if r.random() < .5:
        pts[:, 0] = SW - pts[:, 0]
    u, k = np.linspace(0, 1, 80), np.linspace(0, 1, len(pts))
    h = np.hanning(23)
    h /= h.sum()
    river = list(zip(*(np.convolve(np.pad(np.interp(u, k, pts[:, i]), 11, mode="edge"), h, "valid") for i in (0, 1))))
    water = _mask(river, 120)

    blocks, mains = [], []

    def split(x0, y0, x1, y1, d):
        w, h = x1 - x0, y1 - y0
        if max(w, h) < r.uniform(170, 300):
            blocks.append((x0, y0, x1, y1))
            return
        g = [40, 34, 26][d] if d < 3 else 17
        f = r.uniform(.36, .64)
        if w > h:
            m = x0 + w * f
            if d < 3:
                mains.append(((m, y0), (m, y1), g))
            split(x0, y0, m - g / 2, y1, d + 1)
            split(m + g / 2, y0, x1, y1, d + 1)
        else:
            m = y0 + h * f
            if d < 3:
                mains.append(((x0, m), (x1, m), g))
            split(x0, y0, x1, m - g / 2, d + 1)
            split(x0, m + g / 2, x1, y1, d + 1)

    split(-1000, -1250, 1000, 1250, 0)
    o, trees = [f'<rect width="{SW}" height="{SH}" fill="{c["road"]}"/>'], []

    def shape(p, fill, sw):
        o.append(f'<path d="{_path(p)}Z" fill="{fill}" stroke="{fill}" stroke-width="{sw}" stroke-linejoin="round"/>')

    for x0, y0, x1, y1 in blocks:
        corners = [rot(x0, y0), rot(x1, y0), rot(x1, y1), rot(x0, y1)]
        xs, ys = zip(*corners)
        park = r.random() < .15
        if max(xs) < -10 or min(xs) > SW + 10 or max(ys) < -10 or min(ys) > SH + 10:
            continue
        shape(corners, c["park"] if park else c["block"], 8)
        if park:
            for _ in range(int((x1 - x0) * (y1 - y0) / 1700)):
                s = r.uniform(7, 13)
                x, y = rot(r.uniform(x0 + 15, x1 - 15), r.uniform(y0 + 15, y1 - 15))
                box = [(x + i, y + j) for i in (-s, 0, s) for j in (-s, 0, s)]
                if not _hit(tree_near, box) and not _hit(water, box):
                    trees.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{s:.0f}" fill="{c["tree"]}"/>')
            continue
        nx, ny = (max(1, round(v / r.uniform(58, 88))) for v in (x1 - x0, y1 - y0))
        cw, ch = (x1 - x0) / nx, (y1 - y0) / ny
        for i in range(nx):
            for j in range(ny):
                if r.random() < .07:
                    continue
                bx, by = x0 + i * cw + 5, y0 + j * ch + 5
                ex, ey = bx + cw - 10, by + ch - 10
                if r.random() < .35:
                    ex -= cw * r.uniform(.1, .3)
                if r.random() < .35:
                    by += ch * r.uniform(.1, .3)
                p = [(bx, by), (ex, by), (ex, ey), (bx, ey)]
                if r.random() < .25:
                    mx, my = (bx + ex) / 2, (by + ey) / 2
                    p = [(bx, by), (ex, by), (ex, my), (mx, my), (mx, ey), (bx, ey)]
                fill = r.choice(c["buildings"])
                grid = [rot(bx + (ex - bx) * e, by + (ey - by) * f)
                        for e in (0, .25, .5, .75, 1) for f in (0, .25, .5, .75, 1)]
                if not _hit(near, grid) and not _hit(water, grid):
                    shape([rot(*z) for z in p], fill, 4)
    o.append(f'<path d="{_path(river)}" fill="none" stroke="{c["water"]}" stroke-width="96"/>')
    for p0, p1, g in mains:      # main streets cross the river as bridges
        o.append(f'<path d="{_path([rot(*p0), rot(*p1)])}" stroke="{c["road"]}" stroke-width="{g - 8}"/>')
    o.append(f'<path d="{_path(route)}" fill="none" stroke="{c["road"]}" stroke-width="46" '
             'stroke-linecap="round" stroke-linejoin="round"/>')
    o += trees
    o.append(f'<rect x="44" y="1378" width="992" height="172" rx="44" fill="{c["card"]}" fill-opacity=".93"/>')
    return "".join(o)

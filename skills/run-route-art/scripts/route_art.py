#!/usr/bin/env python3
"""Draw a custom-shaped, GPS-style trail with the recorded stats of a run or walk."""
import argparse, io, json, math, re, subprocess, sys
from pathlib import Path
import cairosvg
import numpy as np
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageOps, ImageStat
from city_map import THEMES, city_svg, fits_street
from verify_activity import StatsError, load_record, verify

ASSETS = Path(__file__).resolve().parent.parent / "assets"
W, H = 1080, 1380          # overlay
SW, SH = 1080, 1920        # story


def die(msg):
    sys.exit("ERROR: " + msg)


# ---------- shape ----------
def preset(name):
    if name == "tree":
        return [(259, 38), (357, 217), (285, 218), (284, 260), (227, 261), (226, 228), (164, 227)]
    if name == "heart":
        a = np.linspace(0, 2 * np.pi, 90, endpoint=False)
        return np.stack([16 * np.sin(a) ** 3,
                         -(13 * np.cos(a) - 5 * np.cos(2 * a) - 2 * np.cos(3 * a) - np.cos(4 * a))], 1)
    r = [1, .42] * 5
    return [(r[i] * math.sin(i * math.pi / 5), -r[i] * math.cos(i * math.pi / 5)) for i in range(10)]


def trace(path):
    import cv2
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
    im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("L")
    im.thumbnail((1000, 1000))
    g = np.array(im)
    if np.median(g) < 128:
        g = 255 - g
    _, b = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    k = max(3, max(g.shape) // 120) | 1
    b = cv2.morphologyEx(cv2.copyMakeBorder(b, k, k, k, k, cv2.BORDER_CONSTANT),
                         cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    cs, _ = cv2.findContours(b, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs:
        die("no outline found in the sketch")
    c = max(cs, key=lambda c: np.prod(cv2.boundingRect(c)[2:]))
    c = cv2.approxPolyDP(c, .004 * cv2.arcLength(c, True), True)[:, 0].astype(float)
    if len(c) < 3:
        die("the sketch outline is too simple; use --points")
    return c


def resample(v, step):
    seg = np.hypot(*np.diff(v, axis=0).T)
    s = np.r_[0, np.cumsum(seg)]
    n = max(30, int(s[-1] / step))
    u = np.linspace(0, s[-1], n)
    return np.stack([np.interp(u, s, v[:, i]) for i in (0, 1)], 1)


def build_route(v, closed, wobble, seed):
    v = np.asarray(v, float)
    if v.ndim != 2 or v.shape[1] != 2 or len(v) < 2 or not np.isfinite(v).all():
        die("points must be a list of [x, y] pairs")
    lo, size = v.min(0), np.ptp(v, axis=0)
    if size.max() <= 0:
        die("the shape has no size")
    k = min(860 / max(size[0], 1e-9), 1000 / max(size[1], 1e-9))
    v = (v - lo - size / 2) * k + [W / 2, 590]
    if closed and np.hypot(*(v[0] - v[-1])) < 1:
        v = v[:-1]
    corners = []
    m = len(v)
    for i in range(m) if closed else range(1, m - 1):
        a, b = v[i] - v[i - 1], v[(i + 1) % m] - v[i]
        turn = abs((math.atan2(b[1], b[0]) - math.atan2(a[1], a[0]) + math.pi) % (2 * math.pi) - math.pi)
        if turn > math.radians(35):
            corners.append(v[i])
    if closed:
        # start and finish side by side at the bottom middle
        r = resample(np.vstack([v, v[:1]]), 2)[:-1]
        i = int(np.argmin((r[:, 1].max() - r[:, 1]) * 2 + abs(r[:, 0] - W / 2)))
        r = np.roll(r, -i, 0)
        per = np.hypot(*np.diff(r, axis=0).T).sum()
        gap = max(1, int(42 / per * len(r)))
        pts = resample(r[:-gap], 9)
    else:
        pts = resample(v, 9)
    n = len(pts)
    rng = np.random.default_rng(seed)

    def smooth(x, w):
        h = np.hanning(w + 2)[1:-1]
        return np.convolve(np.pad(x, w // 2, mode="edge"), h / h.sum(), "valid")

    def noise(w, a):
        x = smooth(rng.normal(size=n + 60), w)[30:30 + n]
        return x / x.std() * a

    q = np.stack([smooth(pts[:, i], 7) + (noise(25, 6) + noise(7, 2.2)) * wobble for i in (0, 1)], 1)
    q[:, 0] = np.clip(q[:, 0], 25, W - 25)
    d = np.min([np.hypot(*(pts - c).T) for c in corners], 0) if corners else np.full(n, 1e3)
    t = np.clip(.72 + noise(21, .2) - .75 * np.exp(-(d / 42) ** 2), 0, 1)
    return q, t


# ---------- drawing ----------
STOPS = np.array([(255, 138, 31), (255, 204, 0), (140, 214, 60)])


def colour(v):
    return "#%02x%02x%02x" % tuple(int(np.interp(v, [0, .5, 1], STOPS[:, i])) for i in range(3))


def text_svg(stats, dark):
    fonts = {w: TTFont(ASSETS / f"inter-latin-{w}-normal.woff") for w in (500, 600)}

    def line(s, cx, y, size, w, fill):
        f = fonts[w]
        g, c, k = f.getGlyphSet(), f.getBestCmap(), size / f["head"].unitsPerEm
        width = sum(g[c[ord(h)]].width for h in s) * k
        k *= min(1, 330 / width)
        x, out = cx - min(width, 330) / 2, ""
        for h in s:
            pen = SVGPathPen(g)
            g[c[ord(h)]].draw(pen)
            if pen.getCommands():
                out += f'<path transform="translate({x:.1f} {y}) scale({k:.5f} {-k:.5f})" d="{pen.getCommands()}"/>'
            x += g[c[ord(h)]].width * k
        halo = ("#fff", .35) if dark else ("#000", .25)
        return (f'<g aria-label="{s}"><g fill="none" stroke="{halo[0]}" stroke-opacity="{halo[1]}" '
                f'stroke-width="{5 / k:.0f}" stroke-linejoin="round">{out}</g><g fill="{fill}">{out}</g></g>')

    vals = ["#14181f"] * 3 if dark else ["#0ab4ff", "#3fe8e0", "#ffe620"]
    return "".join(line(l, cx, 1240, 34, 500, "#2b313b" if dark else "#ffffff") + line(v, cx, 1316, 66, 600, c)
                   for cx, (l, v), c in zip((190, 540, 890), stats, vals))


def overlay(q, t, txt, dark, upto=None):
    n = len(q)
    upto = n - 1 if upto is None else min(upto, n - 1)
    i = int(upto)
    head = q[i] if i >= n - 1 else q[i] + (q[i + 1] - q[i]) * (upto - i)
    r = list(q[:i + 1]) + [head]
    d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in r)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
         f'<path d="{d}" fill="none" stroke="#000" stroke-opacity=".28" stroke-width="19" '
         'stroke-linecap="round" stroke-linejoin="round"/>',
         '<g fill="none" stroke-width="12" stroke-linecap="round">']
    for j in range(len(r) - 1):
        a, b = r[j], r[j + 1]
        o.append(f'<path d="M{a[0]:.1f} {a[1]:.1f}L{b[0]:.1f} {b[1]:.1f}" stroke="{colour(t[j])}"/>')
    o.append("</g>")
    ring = "#14181f" if dark else "#fff"
    for p, c in ((q[0], "#34d158"), (head, "#ff3b30")):
        o.append(f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="15" fill="{c}" stroke="{ring}" stroke-width="5"/>')
    return "\n".join(o + [txt, "</svg>"])


def raster(svg, w):
    return Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=w,
                                                  output_height=round(w * H / W)))).convert("RGBA")


def load_background(b):
    if re.fullmatch(r"#[0-9a-fA-F]{6}", b):
        return Image.new("RGBA", (SW, SH), b)
    if not Path(b).is_file():
        die("background must be day, night, a #rrggbb colour or an image file")
    return ImageOps.fit(ImageOps.exif_transpose(Image.open(b)).convert("RGB"), (SW, SH)).convert("RGBA")


def story_svg(inner):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SW} {SH}" width="{SW}" height="{SH}">'
            f"{inner}</svg>")


def on_story(bg, im):
    f = bg.copy()
    f.alpha_composite(im, ((SW - im.width) // 2, 262))
    return f


def main():
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--strava-record", help="raw activity values from the Strava connector")
    src.add_argument("--activity-image", help="the uploaded Apple or Strava image; needs --stats")
    ap.add_argument("--stats", help="the values read from the activity image")
    ap.add_argument("--reviewed", action="store_true",
                    help="only after a REVIEW result was looked into and settled; can't override REJECT")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--shape", choices=["tree", "heart", "star"])
    g.add_argument("--points")
    g.add_argument("--trace")
    ap.add_argument("--formats", default="svg,png")
    ap.add_argument("--text", choices=["light", "dark"], help="default: chosen to suit the background")
    ap.add_argument("--background", help="day, night, #rrggbb or an image; default is transparent (white for mp4)")
    ap.add_argument("--wobble", type=float, default=1)
    ap.add_argument("--seed", type=int, default=25)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    fmts = a.formats.split(",")
    if set(fmts) - {"svg", "png", "gif", "mp4"}:
        die("formats can be svg, png, gif, mp4")

    if a.strava_record:
        try:
            st = load_record(a.strava_record)
        except StatsError as e:
            die(str(e))
    else:
        if not a.stats:
            die("--activity-image needs --stats")
        verdict, st, notes = verify(a.activity_image, a.stats)
        if verdict == "REJECT" or (verdict == "REVIEW" and not a.reviewed):
            die(f"{verdict}: " + "; ".join(notes))
    stats = st["shown"]
    closed = True
    if a.shape:
        v = preset(a.shape)
    elif a.trace:
        v = trace(a.trace)
    else:
        d = json.loads(Path(a.points).read_text())
        v, closed = d["points"], d.get("closed", True)
    q, t = build_route(v, closed, min(max(a.wobble, 0), 2), a.seed)
    k = .94
    city = None
    if a.background in THEMES:
        def place(p):
            return [(x * k + (SW - W * k) / 2, y * k + 262) for x, y in p]
        # the street follows the clean shape; the trail wobbles, but never off the street
        street = place(build_route(v, closed, 0, a.seed)[0])
        if closed:
            street.append(street[0])
        for w in (.6, .45, .3, .15, 0):
            q, t = build_route(v, closed, w * min(max(a.wobble, 0), 2), a.seed)
            if fits_street(place(q), street):
                break
        city = city_svg(a.background, street, a.seed)
        bg = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=story_svg(city).encode()))).convert("RGBA")
    else:
        bg = load_background(a.background) if a.background else None
    if a.text:
        dark = a.text == "dark"
    else:      # look at the area behind the stats
        dark = bg is None or ImageStat.Stat(bg.convert("L").crop((44, 1378, 1036, 1550))).mean[0] > 140
    txt = text_svg(stats, dark)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    full = overlay(q, t, txt, dark)
    sw = round(W * k)
    last = len(q) - 1

    if "svg" in fmts:
        out = full
        if city:
            out = story_svg(f'{city}<g transform="translate({(SW - W * k) / 2:.1f} 262) scale({k})">{full}</g>')
        Path(a.out + ".svg").write_text(out)
    if "png" in fmts:
        (on_story(bg, raster(full, sw)) if bg else raster(full, W * 2)).save(a.out + ".png")
    if "gif" in fmts:
        frames = []
        for i in range(90):
            s = overlay(q, t, txt, dark, last * i / 89)
            frames.append(on_story(bg, raster(s, sw)).resize((540, 960)) if bg else raster(s, 720))
        pal = frames[-1].convert("RGB").quantize(250, dither=0)
        # keep exact colours for the trail and dots; 255 is reserved for transparency
        keep = [(52, 209, 88), (255, 59, 48), *map(tuple, STOPS.tolist()), (255, 0, 255)]
        pal.putpalette((pal.getpalette() + [0] * 768)[:750] + [x for rgb in keep for x in rgb])
        out = []
        for f in frames:
            p = f.convert("RGB").quantize(palette=pal, dither=0)
            if not bg:
                p.paste(255, mask=f.getchannel("A").point(lambda x: 255 if x < 128 else 0))
            out.append(p)
        kw = {} if bg else {"transparency": 255, "disposal": 2}
        out[0].save(a.out + ".gif", save_all=True, append_images=out[1:],
                    duration=[50] * 89 + [2500], loop=0, optimize=False, **kw)
    if "mp4" in fmts:
        cmd = (f"ffmpeg -y -loglevel error -f rawvideo -pix_fmt rgb24 -s {SW}x{SH} -r 30 -i - "
               "-f lavfi -i anullsrc=r=44100:cl=stereo -shortest "
               "-vf scale=out_color_matrix=bt709:out_range=tv,format=yuv420p "
               "-c:v libx264 -crf 17 -preset veryfast -colorspace bt709 -color_primaries bt709 -color_trc bt709 "
               "-c:a aac -movflags +faststart").split() + [a.out + ".mp4"]
        vbg = bg or Image.new("RGBA", (SW, SH), "#ffffff")      # video can't be transparent
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for i in range(180):
            b = on_story(vbg, raster(overlay(q, t, txt, dark, last * i / 179), sw)).convert("RGB").tobytes()
            ff.stdin.write(b)
        for _ in range(90):
            ff.stdin.write(b)
        ff.stdin.close()
        if ff.wait():
            die("ffmpeg failed")
    print("Stats drawn:", "; ".join(f"{l} {v}" for l, v in stats))


if __name__ == "__main__":
    main()

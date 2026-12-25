#!/usr/bin/env python3
"""Check an Apple Fitness/Health or Strava activity image against the stats read from it.

Result: PASS (exit 0), REVIEW (exit 3) or REJECT (exit 2).
PASS means no sign of editing was found. It is not proof that the image is genuine.
"""
import argparse, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image, ImageChops, ImageOps

KM_PER_MI = 1.609344
EDITORS = ("photoshop", "lightroom", "gimp", "canva", "picsart", "snapseed", "pixelmator", "affinity",
           "paint.net", "photopea", "figma", "illustrator", "inkscape", "procreate", "facetune", "pixlr",
           "krita", "midjourney", "dall-e", "stable diffusion", "comfyui", "firefly", "openai", "matplotlib")


class StatsError(Exception):
    pass


def parse_time(s):
    """Return (seconds, precision in seconds). Accepts 47:55, 0:47:55, 56m 4s, 1h 5m."""
    s = s.strip()
    if re.fullmatch(r"\d+(:[0-5]\d){1,2}", s):
        v = 0
        for p in s.split(":"):
            v = v * 60 + int(p)
        return v, 1
    m = re.fullmatch(r"(?:(\d+) ?h)? ?(?:(\d+) ?m)? ?(?:(\d+) ?s)?", s)
    if m and any(m.groups()):
        h, mi, se = (int(x or 0) for x in m.groups())
        return h * 3600 + mi * 60 + se, 1 if m[3] or not m[1] else 60
    raise StatsError(f"can't read the time '{s}'")


def load_stats(path):
    d = json.loads(Path(path).read_text())
    for k in ("distance", "pace"):   # "miles" and "mile" are the same unit as "mi"
        if d.get(k):
            d[k] = re.sub(r"(?i)miles?\b", "mi", str(d[k]))
    if d.get("source") not in ("apple", "strava"):
        raise StatsError("source must be 'apple' or 'strava'")
    if d.get("activity") not in ("run", "walk", "unstated"):
        raise StatsError("activity must be 'run', 'walk' or 'unstated'")
    missing = [k for k in ("distance", "pace", "time") if not str(d.get(k) or "").strip()]
    if missing:
        raise StatsError("the activity image must show distance, pace and time. Missing: " + ", ".join(missing))
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?) ?(km|mi)", str(d["distance"]).strip(), re.I)
    if not m:
        raise StatsError("distance must look like '5.05 km' or '3.14 mi'")
    p = re.fullmatch(r"(\d+):([0-5]\d) ?/ ?(km|mi)", str(d["pace"]).strip(), re.I)
    if not p:
        raise StatsError("pace must look like '9:29 /km'")
    num, unit = m[1], m[2].lower()
    dist = float(num.replace(",", "."))
    total, prec = parse_time(str(d["time"]))
    pace = int(p[1]) * 60 + int(p[2])
    if min(dist, total, pace) <= 0:
        raise StatsError("distance, pace and time must be above zero")
    labels = ("Distance", "Pace", "Time") if d["source"] == "strava" else ("Distance", "Avg. Pace", "Workout Time")
    shown = (f"{num} {unit}", f"{p[1]}:{p[2]} /{p[3].lower()}", str(d["time"]).strip())
    return dict(activity=d["activity"], source=d["source"], num=num, unit=unit, dist=dist, total=total, prec=prec,
                pace=pace, pace_unit=p[3].lower(), time=shown[2], shown=list(zip(labels, shown)))


def check_numbers(s):
    """Each displayed value may be rounded or cut by one unit in its last place, and no more."""
    bad = []
    step = 10 ** -len(re.split(r"[.,]", s["num"])[1]) if re.search(r"[.,]", s["num"]) else 1
    f = {("km", "km"): 1, ("mi", "mi"): 1, ("km", "mi"): 1 / KM_PER_MI, ("mi", "km"): KM_PER_MI}[s["unit"], s["pace_unit"]]
    lo = (s["dist"] - step) * f * (s["pace"] - 1) - s["prec"]
    hi = (s["dist"] + step) * f * (s["pace"] + 1) + s["prec"]
    if not lo <= s["total"] <= hi:
        e = round(s["dist"] * f * s["pace"])
        bad.append(f"distance x pace gives about {e // 3600}:{e % 3600 // 60:02d}:{e % 60:02d}, not {s['time']}")
    per_km = s["pace"] / (KM_PER_MI if s["pace_unit"] == "mi" else 1)
    if per_km < (300 if s["activity"] == "walk" else 150):
        bad.append(f"the pace is not believable for this activity ({s['activity']})")
    return bad


def check_file(path):
    """Look for the names of image editors and AI generators in metadata. No metadata is normal."""
    im = Image.open(path)
    ex = im.getexif()
    meta = [str(ex.get(t, "")) for t in (270, 305, 315)]
    meta += [f"{k}={v[:4000]}" for k, v in im.info.items() if isinstance(v, str)]
    meta += [v[:20000].decode("utf8", "ignore") for k, v in im.info.items() if k in ("xmp", "comment") and isinstance(v, bytes)]
    text = " ".join(meta).lower()
    found = [e for e in EDITORS if e in text]
    if "trainedalgorithmicmedia" in text:
        found.append("AI-generated label")
    out = [f"the file's metadata names: {', '.join(found)}"] if found else []
    if min(im.size) < 400:
        out.append(f"the image is too small to inspect ({im.width}x{im.height}); ask for the original")
    return out


def flatten(path):
    """Strava stickers are white on transparent, so put them on a dark background."""
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
    return Image.alpha_composite(Image.new("RGBA", im.size, "#202028"), im).convert("RGB")


def ocr(im):
    if not shutil.which("tesseract"):
        return None
    r, g, b = im.split()
    hi, lo = ImageChops.lighter(ImageChops.lighter(r, g), b), ImageChops.darker(ImageChops.darker(r, g), b)
    views = [ImageOps.invert(hi), ImageOps.invert(hi).point(lambda v: 255 if v > 90 else 0),
             lo.point(lambda v: 0 if v > 200 else 255), im.convert("L")]
    text = ""
    with tempfile.TemporaryDirectory() as t:
        for i, v in enumerate(views):
            f = f"{t}/{i}.png"
            v.resize((v.width * 3 // 2, v.height * 3 // 2)).save(f)
            for psm in ("6", "11"):
                text += subprocess.run(["tesseract", f, "-", "--psm", psm], capture_output=True, text=True).stdout + "\n"
    return text


def check_image_text(s, im):
    text = ocr(im)
    if text is None:
        return ["tesseract is not installed, so the values were not read from the image independently"], []
    miss, wrong = [], []
    for (label, val), unit in zip(s["shown"], (s["unit"], s["pace_unit"], None)):
        gap = r"[.,]" if label == "Distance" else r"\s?[^\d\s]{1,3}\s?"
        num = r"(?<![\d.,:])" + gap.join(re.findall(r"\d+", val)) + r"(?!\d)"
        if not re.search(num, text):
            miss.append(f"{label} '{val}'")
        elif unit:
            # OCR often reads the I in MI as 1, l or |
            seen = {"km" if u[0] in "kK" else "mi"
                    for u in re.findall(num + r"[^\w\n]{0,5}(km|m[i1l|])", text, re.I)}
            if not seen:
                miss.append(f"the unit of {label} '{val}'")
            elif unit not in seen:
                wrong.append(f"{label} is in {seen.pop()} in the image, not {unit}")
    return (["could not independently find in the image: " + ", ".join(miss)] if miss else []), wrong


def load_record(path):
    """Stats from the Strava connector: raw metres and moving seconds, so nothing is typed or converted by hand."""
    d = json.loads(Path(path).read_text())
    kind = str(d.get("type", "")).lower()
    if not any(k in kind for k in ("run", "walk", "hike")):
        raise StatsError(f"the activity type is '{d.get('type')}', not a run or walk")
    if not d.get("id"):
        raise StatsError("the record needs the Strava activity id")
    if d.get("units") not in ("km", "mi"):
        raise StatsError("units must be 'km' or 'mi'")
    try:
        metres, total = float(d["distance_m"]), int(d["moving_time_s"])
    except (KeyError, TypeError, ValueError):
        raise StatsError("the record must have distance_m and moving_time_s")
    if not (metres > 0 and total > 0):
        raise StatsError("distance and time must be above zero")
    dist = metres / 1000 / (KM_PER_MI if d["units"] == "mi" else 1)
    if dist < .01:
        raise StatsError("the distance is too short to draw")
    pace = round(total / dist)
    h, m, s = total // 3600, total % 3600 // 60, total % 60
    time = f"{h}h {m}m" if h else f"{m}m {s}s"
    shown = [("Distance", f"{dist:.2f} {d['units']}"), ("Pace", f"{pace // 60}:{pace % 60:02d} /{d['units']}"), ("Time", time)]
    return dict(dist=dist, unit=d["units"], total=total, shown=shown)


def compare(s, r):
    """Compare stats read from an image with the connector record of the same activity."""
    k = {("km", "mi"): KM_PER_MI, ("mi", "km"): 1 / KM_PER_MI}.get((s["unit"], r["unit"]), 1)
    out = []
    if abs(s["dist"] - r["dist"] * k) > .0151:
        out.append(f"distance is {s['shown'][0][1]} in the image but {r['dist'] * k:.2f} {s['unit']} on Strava")
    if abs(s["total"] - r["total"]) > s["prec"]:
        out.append(f"time is {s['time']} in the image but {r['shown'][2][1]} on Strava")
    return out


def verify(image, stats_path):
    """Return (verdict, stats, reasons)."""
    try:
        s = load_stats(stats_path)
    except StatsError as e:
        return "REJECT", None, [str(e)]
    bad = check_numbers(s)
    if bad:
        return "REJECT", s, bad
    unread, wrong = check_image_text(s, flatten(image))
    if wrong:
        return "REJECT", s, wrong
    notes = check_file(image) + unread
    return ("REVIEW" if notes else "PASS"), s, notes


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--stats", help="leave out to only make the dark, enlarged view for reading")
    ap.add_argument("--record", help="Strava connector record to compare the image with")
    ap.add_argument("--view", help="write a flattened, enlarged copy to look at")
    a = ap.parse_args()
    if a.view:
        v = flatten(a.image)
        k = max(1, 1600 / v.width)
        v.resize((round(v.width * k), round(v.height * k)), Image.LANCZOS).save(a.view)
        print("view written:", a.view)
    if a.stats:
        verdict, s, notes = verify(a.image, a.stats)
        if a.record and s:
            try:
                diff = compare(s, load_record(a.record))
            except StatsError as e:
                sys.exit(f"ERROR: {e}")
            if diff:
                verdict, notes = "REJECT", notes + diff
            else:
                print("The image matches the Strava record.")
        print(verdict)
        for n in notes:
            print(" -", n)
        sys.exit({"PASS": 0, "REVIEW": 3, "REJECT": 2}[verdict])

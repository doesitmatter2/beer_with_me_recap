"""Yearly drink flashback as a single interactive HTML page.

Replaces the MP4/PNG recap of claude_plot.py with one self-contained page:
  * headline numbers (with change vs. the previous year)
  * highlights: biggest day, longest streak, longest break, busiest month,
    favourite drink, earliest/latest drink, your local, firsts of the year
  * travel: interactive map with a chronological replay, detected trips,
    countries and cities
  * time: calendar heatmap, months, weekdays, hours of the day, drink mix

A "drinking day" runs from 06:00 to 05:59 the next morning, so a beer at
01:30 counts towards the evening before (and New Year's Eve stays in the
old year).

Usage
  python flashback.py                 # most recent year in the data
  python flashback.py --year 2025
  python flashback.py --year 2025 --home Berlin --home Munich
  python flashback.py --all-years     # one page per year
  python flashback.py --offline       # shareable page that works without internet
"""

import argparse
import base64
import io
import json
import math
import re
from html import escape as html_escape
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

DAY_START_HOUR = 6          # drinking day boundary
HOME_MIN_SHARE = 0.15       # a city with >= this share of drink days is a home base
HOME_MIN_DAYS = 10
AWAY_KM = 60                # further than this from every home base = travelling
TRIP_GAP_DAYS = 3           # away check-ins this close together form one trip
TRIP_MIN_DRINKS = 2         # single-drink outings stay on the map but are not trips

HERE = Path(__file__).resolve().parent
EXPORT_DIR = HERE / "export"

ICON_FILES = {
    "Beer": "beer_level_6.webp", "BeerWheat": "wheat_beer_level_7.webp",
    "BeerMass": "mass_level_7.webp", "BeerStout": "stout_level_7.webp",
    "BeerKolsch": "kolsch_level_6.webp", "BeerCan": "beer_can_level_4.webp",
    "BeerGoassMass": "goassmass_level_7.webp", "Seltzer": "seltzer_level_6.webp",
    "WineRed": "wine_red_level_6.webp", "WineWhite": "wine_white_level_6.webp",
    "WineRose": "wine_rose_level_5.webp", "WineMulled": "wine_mulled_level_5.webp",
    "Champagne": "champagne_level_6.webp", "Cocktail": "cocktail_level_6.webp",
    "Shot": "shot_level_6.webp", "Whisky": "whisky_level_6.webp",
    "Rum": "rum_level_7.webp", "Cider": "cider_level_6.webp",
    "CiderRibbed": "cider_ribbed_level_7.webp", "Grog": "grogg_level_6.webp",
    "GrogCubaLibre": "cuba_libre_level_7.webp", "GrogGT": "gt_level_7.webp",
    "Cognac": "cognac_level_5.webp", "Spritzer": "wine_white_spritzer_level_6.webp",
    "Weinschorle": "schorle_level_6.webp",
}
DRINK_NAMES = {
    "Beer": "Beer", "BeerWheat": "Wheat beer", "BeerMass": "Maß",
    "BeerStout": "Stout", "BeerKolsch": "Kölsch", "BeerCan": "Can of beer",
    "BeerGoassMass": "Goaßmaß", "Seltzer": "Seltzer", "WineRed": "Red wine",
    "WineWhite": "White wine", "WineRose": "Rosé", "WineMulled": "Mulled wine",
    "Champagne": "Champagne", "Cocktail": "Cocktail", "Shot": "Shot",
    "Whisky": "Whisky", "Rum": "Rum", "Cider": "Cider", "CiderRibbed": "Cider (ribbed)",
    "Grog": "Longdrink", "GrogCubaLibre": "Cuba Libre", "GrogGT": "Gin Tonic",
    "Cognac": "Cognac", "Spritzer": "Spritzer", "Weinschorle": "Weinschorle",
}
COUNTRY_ALIASES = {"UK": "United Kingdom", "Czechia": "Czechia", "Macao": "Macao",
                   "Banjë": "Kosovo", "Bosnia and Herzegovina": "Bosnia and Herz."}


# ── Geography helpers ─────────────────────────────────────────────────────────

def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def flag(iso2):
    if not iso2 or len(iso2) != 2 or not iso2.isalpha():
        return "🏳️"
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in iso2.upper())


class Geo:
    """Country lookup from coordinates (Natural Earth) + city from address."""

    def __init__(self):
        self.countries = []
        self.places = None
        try:
            import cartopy.io.shapereader as shp
            from shapely.geometry import Point
            from shapely.prepared import prep
            self._Point = Point
            path = shp.natural_earth(resolution="50m", category="cultural",
                                     name="admin_0_countries")
            for rec in shp.Reader(path).records():
                a = rec.attributes
                iso = a.get("ISO_A2_EH") or a.get("ISO_A2")
                if not iso or iso == "-99":
                    iso = a.get("ISO_A2")
                self.countries.append((a.get("NAME"), iso, rec.geometry,
                                       prep(rec.geometry)))
            self._shp = shp
        except Exception as exc:  # pragma: no cover - offline fallback
            print(f"warning: country polygons unavailable ({exc}); using addresses only")
        self._cache = {}

    def country(self, lat, lon):
        key = (round(lat, 3), round(lon, 3))
        if key in self._cache:
            return self._cache[key]
        res = None
        if self.countries:
            pt = self._Point(lon, lat)
            for name, iso, geom, pg in self.countries:
                if pg.contains(pt):
                    res = (name, iso)
                    break
            if res is None:  # on the coast / in a harbour: nearest polygon
                best = min(self.countries, key=lambda c: c[2].distance(pt))
                if best[2].distance(pt) < 0.3:
                    res = (best[0], best[1])
        self._cache[key] = res
        return res

    def iso_for_name(self, name):
        for n, iso, *_ in self.countries:
            if n == name:
                return iso
        return None

    def nearest_place(self, lat, lon):
        if self.places is None:
            self.places = []
            try:
                path = self._shp.natural_earth(resolution="10m", category="cultural",
                                               name="populated_places")
                for r in self._shp.Reader(path).records():
                    a = r.attributes
                    self.places.append((a["NAME"], a["LATITUDE"], a["LONGITUDE"]))
            except Exception:
                pass
        best, best_d = None, 40.0
        for name, la, lo in self.places:
            if abs(la - lat) > 0.5 or abs(lo - lon) > 0.8:
                continue
            d = haversine_km(lat, lon, la, lo)
            if d < best_d:
                best, best_d = name, d
        return best


_POSTCODE = re.compile(r"\b\S*\d\S*\b")


def city_from_address(addr):
    if not addr or addr == "no_address":
        return None
    lines = [l.strip() for l in addr.split("\n") if l.strip()]
    if len(lines) < 2:
        return None
    city = _POSTCODE.sub("", lines[-2]).strip(" ,-")
    city = re.sub(r"\s{2,}", " ", city)
    if not city or not re.search(r"[A-Za-zÀ-ž]", city) or len(city) > 40:
        return None
    return city


def country_from_address(addr):
    if not addr or addr == "no_address":
        return None
    last = addr.split("\n")[-1].strip()
    if not re.search(r"[A-Za-z]", last) or re.search(r"\d", last):
        return None
    return COUNTRY_ALIASES.get(last, last)


def venue_from_address(addr):
    if not addr or addr == "no_address":
        return None
    lines = [l.strip() for l in addr.split("\n") if l.strip()]
    return lines[0] if len(lines) >= 3 else None


# ── Data loading ──────────────────────────────────────────────────────────────

def load(path, geo):
    raw = json.loads(Path(path).read_text())
    out = []
    for p in raw:
        ts = datetime.fromisoformat(p["timestamp"])
        local = ts.replace(tzinfo=None)           # wall-clock time where it was logged
        dday = (local - timedelta(hours=DAY_START_HOUR)).date()
        # Newer exports list check-ins without a fix as "latitude": null
        # instead of leaving the keys out, so test the values, not the keys.
        lat, lon = p.get("latitude"), p.get("longitude")
        has_gps = isinstance(lat, (int, float)) and isinstance(lon, (int, float))
        if not has_gps:
            lat = lon = None
        addr = p.get("address") or None
        cname = ciso = None
        if has_gps:
            c = geo.country(lat, lon)
            if c:
                cname, ciso = c
        if not cname:
            cname = country_from_address(addr)
            ciso = geo.iso_for_name(cname) if cname else None
        city = city_from_address(addr)
        if not city and has_gps:
            city = geo.nearest_place(lat, lon)
        out.append({
            "ts": local, "dday": dday, "glass": p.get("glassType") or "Beer",
            "lat": lat, "lon": lon, "addr": addr if addr != "no_address" else None,
            "country": cname, "iso": ciso, "city": city,
            "venue": venue_from_address(addr),
        })
    out.sort(key=lambda r: r["ts"])
    return out


# ── Statistics ────────────────────────────────────────────────────────────────

def longest_run(sorted_days):
    """Longest run of consecutive dates -> (length, start, end)."""
    if not sorted_days:
        return 0, None, None
    best = (1, sorted_days[0], sorted_days[0])
    start = prev = sorted_days[0]
    for d in sorted_days[1:]:
        if (d - prev).days != 1:
            start = d
        prev = d
        n = (d - start).days + 1
        if n > best[0]:
            best = (n, start, d)
    return best


def longest_gap(sorted_days, year):
    bounds = [date(year, 1, 1) - timedelta(days=1)] + sorted_days + [date(year, 12, 31) + timedelta(days=1)]
    best = (0, None, None)
    for a, b in zip(bounds, bounds[1:]):
        gap = (b - a).days - 1
        if gap > best[0]:
            best = (gap, a + timedelta(days=1), b - timedelta(days=1))
    return best


def home_bases(rows, forced):
    by_city_days = defaultdict(set)
    coords = defaultdict(list)
    for r in rows:
        if r["city"] and r["lat"] is not None:
            by_city_days[r["city"]].add(r["dday"])
            coords[r["city"]].append((r["lat"], r["lon"]))
    total_days = len({r["dday"] for r in rows}) or 1
    if forced:
        names = [c for c in forced if c in coords]
        missing = set(forced) - set(names)
        if missing:
            print(f"warning: --home city not found this year: {', '.join(sorted(missing))}")
    else:
        names = [c for c, ds in by_city_days.items()
                 if len(ds) >= HOME_MIN_DAYS and len(ds) / total_days >= HOME_MIN_SHARE]
        if not names and by_city_days:
            names = [max(by_city_days, key=lambda c: len(by_city_days[c]))]
    bases = []
    for c in names:
        la = sorted(x[0] for x in coords[c])
        lo = sorted(x[1] for x in coords[c])
        bases.append({"city": c, "lat": la[len(la) // 2], "lon": lo[len(lo) // 2],
                      "days": len(by_city_days[c])})
    return sorted(bases, key=lambda b: -b["days"])


def dist_home(r, bases):
    if r["lat"] is None or not bases:
        return None
    return min(haversine_km(r["lat"], r["lon"], b["lat"], b["lon"]) for b in bases)


def detect_trips(rows, bases):
    home_cities = {b["city"] for b in bases}
    home_countries = {r["country"] for r in rows if r["city"] in home_cities and r["country"]}
    trips, cur = [], None
    for i, r in enumerate(rows):
        d = dist_home(r, bases)
        if d is None:
            continue
        if d <= AWAY_KM:
            if cur:
                trips.append(cur)
                cur = None
            continue
        if cur and (r["dday"] - cur["last"]).days > TRIP_GAP_DAYS:
            trips.append(cur)
            cur = None
        if cur is None:
            cur = {"idx": [], "first": r["dday"], "last": r["dday"]}
        cur["idx"].append(i)
        cur["last"] = r["dday"]
    if cur:
        trips.append(cur)

    out = []
    for t in trips:
        if len(t["idx"]) < TRIP_MIN_DRINKS:
            continue
        pts = [rows[i] for i in t["idx"]]
        cities = Counter(p["city"] for p in pts if p["city"])
        abroad = Counter(p["country"] for p in pts if p["country"] and p["country"] not in home_countries)
        if abroad:  # name the trip after where it went abroad, not the stopover at home
            # the farthest country that still holds a fair share of the trip
            far_c = defaultdict(float)
            for p in pts:
                if p["country"] in abroad:
                    far_c[p["country"]] = max(far_c[p["country"]], dist_home(p, bases))
            share = [c for c, n in abroad.items() if n >= max(3, 0.2 * len(pts))]
            top_c = max(share, key=far_c.get) if share else abroad.most_common(1)[0][0]
            local = Counter(p["city"] for p in pts if p["country"] == top_c and p["city"])
            title = local.most_common(1)[0][0] if local else top_c
        else:
            title = cities.most_common(1)[0][0] if cities else "Somewhere"
        countries = []
        for p in pts:
            if p["country"] and (p["country"], p["iso"]) not in countries:
                countries.append((p["country"], p["iso"]))
        far = max(dist_home(p, bases) for p in pts)
        out.append({
            "start": t["first"].isoformat(), "end": t["last"].isoformat(),
            "days": (t["last"] - t["first"]).days + 1,
            "drinks": len(pts),
            "title": title,
            "cities": [c for c, _ in cities.most_common(6)],
            "countries": [{"name": n, "flag": flag(iso)} for n, iso in countries],
            "far_km": round(far),
            "idx": t["idx"],
        })
    return out


def year_stats(rows, year, all_rows, forced_home):
    days = Counter(r["dday"] for r in rows)
    sorted_days = sorted(days)
    bases = home_bases(rows, forced_home)
    gps_rows = [r for r in rows if r["lat"] is not None]

    # biggest days
    def day_detail(d):
        rs = [r for r in rows if r["dday"] == d]
        cities = Counter(r["city"] for r in rs if r["city"])
        return {"date": d.isoformat(), "count": len(rs),
                "city": cities.most_common(1)[0][0] if cities else None,
                "glasses": [r["glass"] for r in rs],
                "from": rs[0]["ts"].strftime("%H:%M"), "to": rs[-1]["ts"].strftime("%H:%M")}
    top_days = [day_detail(d) for d, _ in sorted(days.items(), key=lambda x: (-x[1], x[0]))[:5]]

    streak = longest_run(sorted_days)
    gap = longest_gap(sorted_days, year)
    months = Counter(r["dday"].month for r in rows)
    weekdays = Counter(r["dday"].weekday() for r in rows)
    hours = Counter(r["ts"].hour for r in rows)
    glasses = Counter(r["glass"] for r in rows)

    def clock_key(r):  # minutes since 06:00
        return ((r["ts"].hour - DAY_START_HOUR) % 24) * 60 + r["ts"].minute
    earliest = min(rows, key=clock_key)
    latest = max(rows, key=clock_key)

    venues = Counter((r["venue"], r["city"]) for r in rows if r["venue"])
    local = venues.most_common(1)[0] if venues else None

    countries = Counter()
    country_iso = {}
    for r in rows:
        if r["country"]:
            countries[r["country"]] += 1
            country_iso[r["country"]] = r["iso"]
    cities = Counter((r["city"], r["country"]) for r in rows if r["city"])

    before = [r for r in all_rows if r["dday"].year < year]
    seen_countries = {r["country"] for r in before}
    seen_glasses = {r["glass"] for r in before}
    seen_cities = {r["city"] for r in before}
    new_countries = [c for c in countries if c not in seen_countries]
    new_glasses = [g for g in glasses if g not in seen_glasses]
    new_cities = sorted({r["city"] for r in rows if r["city"] and r["city"] not in seen_cities})

    km = 0.0
    for a, b in zip(gps_rows, gps_rows[1:]):
        d = haversine_km(a["lat"], a["lon"], b["lat"], b["lon"])
        if d > 2:
            km += d
    farthest = max(gps_rows, key=lambda r: dist_home(r, bases) or 0) if gps_rows else None

    trips = detect_trips(rows, bases)
    away_days = len({rows[i]["dday"] for t in trips for i in t["idx"]})

    return {
        "year": year,
        "total": len(rows),
        "drink_days": len(days),
        "per_drink_day": round(len(rows) / max(1, len(days)), 2),
        "countries_n": len(countries), "cities_n": len(cities),
        "km": round(km),
        "top_days": top_days,
        "streak": {"n": streak[0], "start": str(streak[1]), "end": str(streak[2])},
        "gap": {"n": gap[0], "start": str(gap[1]), "end": str(gap[2])},
        "months": [months.get(m, 0) for m in range(1, 13)],
        "weekdays": [weekdays.get(w, 0) for w in range(7)],
        "hours": [hours.get((h + DAY_START_HOUR) % 24, 0) for h in range(24)],
        "calendar": {d.isoformat(): n for d, n in days.items()},
        "glasses": glasses.most_common(),
        "earliest": {"time": earliest["ts"].strftime("%H:%M"), "date": earliest["dday"].isoformat(),
                     "city": earliest["city"], "glass": earliest["glass"]},
        "latest": {"time": latest["ts"].strftime("%H:%M"), "date": latest["dday"].isoformat(),
                   "city": latest["city"], "glass": latest["glass"]},
        "first": {"date": rows[0]["ts"].strftime("%Y-%m-%d %H:%M"), "city": rows[0]["city"], "glass": rows[0]["glass"]},
        "last": {"date": rows[-1]["ts"].strftime("%Y-%m-%d %H:%M"), "city": rows[-1]["city"], "glass": rows[-1]["glass"]},
        "local": {"venue": local[0][0], "city": local[0][1], "n": local[1]} if local else None,
        "countries": [{"name": c, "flag": flag(country_iso.get(c)), "n": n,
                       "new": c in new_countries} for c, n in countries.most_common()],
        "cities": [{"name": c, "country": k, "n": n} for (c, k), n in cities.most_common(15)],
        "new_countries": new_countries, "new_glasses": new_glasses,
        "new_cities_n": len(new_cities),
        "home": [{"city": b["city"], "days": b["days"]} for b in bases],
        "farthest": {"city": farthest["city"], "country": farthest["country"],
                     "km": round(dist_home(farthest, bases) or 0)} if farthest else None,
        "trips": trips, "away_days": away_days,
        "no_gps": len(rows) - len(gps_rows),
    }


def compact_prev(rows):
    if not rows:
        return None
    days = {r["dday"] for r in rows}
    return {"total": len(rows), "drink_days": len(days),
            "per_drink_day": round(len(rows) / len(days), 2),
            "countries_n": len({r["country"] for r in rows if r["country"]}),
            "cities_n": len({r["city"] for r in rows if r["city"]})}


# ── Icons ─────────────────────────────────────────────────────────────────────

# Fallback when export/ holds no icon: a simple drawn glass (shape, liquid colour).
_FALLBACK = {
    "Beer": ("pint", "#f2a600"), "BeerWheat": ("tall", "#f5c542"), "BeerMass": ("mug", "#f2a600"),
    "BeerGoassMass": ("mug", "#7a3b12"), "BeerStout": ("pint", "#2a1608"), "BeerKolsch": ("tall", "#ffd95a"),
    "BeerCan": ("can", "#c9ced6"), "Seltzer": ("tall", "#d8f0ff"), "Cider": ("pint", "#e8c860"),
    "CiderRibbed": ("mug", "#e8c860"), "WineRed": ("stem", "#8b1a2b"), "WineWhite": ("stem", "#efe39a"),
    "WineRose": ("stem", "#f19cb4"), "WineMulled": ("mug", "#7b1e1e"), "Champagne": ("flute", "#f3e7a1"),
    "Spritzer": ("stem", "#f0e9b8"), "Weinschorle": ("tall", "#efe39a"), "Cocktail": ("cocktail", "#28c8c8"),
    "Shot": ("shot", "#d8432b"), "Whisky": ("short", "#b5651d"), "Cognac": ("short", "#9c4a12"),
    "Rum": ("short", "#a0522d"), "Grog": ("short", "#c98a3c"), "GrogCubaLibre": ("tall", "#4a2410"),
    "GrogGT": ("tall", "#e6f4f1"),
}
_SHAPES = {  # glass outline and liquid area on a 48 x 96 canvas
    "pint":     ("M10 30 L38 30 L35 90 L13 90 Z", "M11.5 42 L36.5 42 L35 90 L13 90 Z"),
    "tall":     ("M14 14 L34 14 L32 90 L16 90 Z", "M14.5 28 L33.5 28 L32 90 L16 90 Z"),
    "mug":      ("M8 30 L34 30 L34 90 L8 90 Z M34 44 Q46 44 46 60 Q46 76 34 76", "M9 40 L33 40 L33 89 L9 89 Z"),
    "can":      ("M12 26 L36 26 L36 90 L12 90 Z", "M12 26 L36 26 L36 90 L12 90 Z"),
    "stem":     ("M10 30 Q10 62 24 62 Q38 62 38 30 Z M24 62 L24 86 M14 88 L34 88", "M11 44 Q12 61 24 61 Q36 61 37 44 Z"),
    "flute":    ("M16 14 Q15 60 24 64 Q33 60 32 14 Z M24 64 L24 86 M15 88 L33 88", "M16.5 30 Q16 59 24 63 Q32 59 31.5 30 Z"),
    "cocktail": ("M6 34 L42 34 L24 60 Z M24 60 L24 86 M14 88 L34 88", "M11 40 L37 40 L24 58 Z"),
    "short":    ("M10 54 L38 54 L36 90 L12 90 Z", "M11 66 L37 66 L36 90 L12 90 Z"),
    "shot":     ("M15 62 L33 62 L31 90 L17 90 Z", "M15.6 70 L32.4 70 L31 90 L17 90 Z"),
}


def _fallback_icon(gtype):
    shape, colour = _FALLBACK.get(gtype, ("pint", "#f2a600"))
    outline, liquid = _SHAPES[shape]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 96">'
           f'<path d="{liquid}" fill="{colour}"/>'
           f'<path d="{outline}" fill="none" stroke="#f4f4f4" stroke-width="3" '
           f'stroke-linejoin="round" stroke-linecap="round"/></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def icon_uris(glasses):
    """Data URIs per drink type: the app icon from export/ if present, else a drawn glass."""
    uris = {}
    for g in set(glasses) | {"Beer"}:
        f = EXPORT_DIR / ICON_FILES.get(g, "")
        if not f.is_file():
            uris[g] = _fallback_icon(g)
            continue
        from PIL import Image
        im = Image.open(f).convert("RGBA")
        im.thumbnail((48, 96))
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=85)
        uris[g] = "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()
    return uris


# ── HTML ──────────────────────────────────────────────────────────────────────

LEAFLET_CDN = ('<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">\n'
               '<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>')


def render_template(name, payload, offline=False, **fields):
    """Fill an HTML template: shared CSS/JS, the JSON payload and __FIELD__ markers.

    offline=True embeds Leaflet and a Natural Earth vector basemap (built from the
    payload's points), so the page needs no internet connection at all.
    """
    if offline:
        from offline_map import build_basemap, leaflet_inline, own_labels
        pts = [p for p in payload["pts"] if p]
        payload = dict(payload, basemap=build_basemap(
            [(p["la"], p["lo"]) for p in pts], own_labels(pts)))
        leaflet = leaflet_inline()
    else:
        leaflet = LEAFLET_CDN
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = (HERE / name).read_text(encoding="utf-8")
    html = html.replace("<!--__LEAFLET__-->", leaflet)
    html = html.replace("/*__COMMON_CSS__*/", (HERE / "flashback_common.css").read_text(encoding="utf-8"))
    html = html.replace("/*__COMMON_JS__*/", (HERE / "flashback_common.js").read_text(encoding="utf-8"))
    for key, val in fields.items():
        html = html.replace(f"__{key.upper()}__", html_escape(str(val)))
    return html.replace("/*__DATA__*/null", data)


def map_points(rows):
    """Compact per-check-in records for the page; None for rows without GPS."""
    return [{"t": r["ts"].strftime("%Y-%m-%d %H:%M"), "g": r["glass"],
             "la": round(r["lat"], 5), "lo": round(r["lon"], 5),
             "c": r["city"], "a": (r["addr"] or "").replace("\n", ", ")}
            if r["lat"] is not None else None for r in rows]


def build_html(stats, prev, points, icons, offline=False):
    payload = {
        "s": stats, "prev": prev, "pts": points, "icons": icons,
        "names": DRINK_NAMES, "dayStart": DAY_START_HOUR, "awayKm": AWAY_KM,
    }
    return render_template("flashback_template.html", payload, offline=offline, year=stats["year"])


def render_year(all_rows, year, forced_home, out_dir, offline=False):
    rows = [r for r in all_rows if r["dday"].year == year]
    if not rows:
        print(f"{year}: no check-ins, skipped")
        return None
    stats = year_stats(rows, year, all_rows, forced_home)
    prev = compact_prev([r for r in all_rows if r["dday"].year == year - 1])
    points = map_points(rows)
    # trips refer to row indices; the page only needs the points
    html = build_html(stats, prev, points, icon_uris(stats_glasses(stats)), offline)
    out = Path(out_dir) / f"flashback_{year}{'_offline' if offline else ''}.html"
    out.write_text(html, encoding="utf-8")
    print(f"{year}: {stats['total']} drinks on {stats['drink_days']} days, "
          f"{len(stats['trips'])} trips, {stats['countries_n']} countries → {out}")
    return out


def stats_glasses(stats):
    return [g for g, _ in stats["glasses"]] + [g for d in stats["top_days"] for g in d["glasses"]]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--year", type=int, help="Year to look back on (default: latest in the data)")
    ap.add_argument("--all-years", action="store_true", help="Write one page per year")
    ap.add_argument("--home", action="append", metavar="CITY",
                    help="Home city (repeatable). Default: detected from where you drink most.")
    ap.add_argument("--data", default=str(HERE / "history_Total.json"))
    ap.add_argument("--out-dir", default=str(HERE))
    ap.add_argument("--offline", action="store_true",
                    help="Shareable page that works without internet (embedded map, "
                         "written as flashback_YYYY_offline.html)")
    args = ap.parse_args()

    geo = Geo()
    rows = load(args.data, geo)
    years = sorted({r["dday"].year for r in rows})
    targets = years if args.all_years else [args.year or years[-1]]
    for y in targets:
        render_year(rows, y, args.home, args.out_dir, args.offline)


if __name__ == "__main__":
    main()

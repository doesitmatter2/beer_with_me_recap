"""All-time drink overview of one city or GPS location, as a single HTML page.

Pick the place by city name (as it appears in the check-in addresses) or by a
GPS point and radius:

  python place_overview.py --city Berlin
  python place_overview.py --city Munich --radius 10       # Munich + 10 km around it
  python place_overview.py --center 52.520,13.405 --radius 2 --name "Berlin Mitte"
  python place_overview.py --city Berlin --offline        # works without internet
  python place_overview.py --list                          # cities with the most drinks

The page shows: headline numbers, every year side by side, visits (runs of
drinking days at the place), highlights (biggest day, longest streak, favourite
drink and spot, first and latest drink, ...), the most visited spots, a map with
a replay through all years, and month/weekday/hour charts.

Days follow the same rule as flashback.py: a drinking day runs 06:00–05:59.
"""

import argparse
import difflib
import re
from collections import Counter, defaultdict
from pathlib import Path

from flashback import (DAY_START_HOUR, DRINK_NAMES, HERE, Geo, flag, haversine_km,
                       icon_uris, load, longest_run, map_points, render_template)

VISIT_GAP_DAYS = 2   # drinking days at most this far apart belong to one visit


def spot_of(r):
    """A venue or street address, without the city/country lines."""
    if not r["addr"]:
        return None
    lines = [l.strip() for l in r["addr"].split("\n") if l.strip()]
    return lines[0] if len(lines) >= 2 else None


def select(rows, args, parser):
    """Return (selected rows, label, centre, radius_km)."""
    if args.center:
        try:
            lat, lon = (float(x) for x in args.center.split(","))
        except ValueError:
            parser.error("--center must look like 52.520,13.405")
        radius = args.radius or 2.0
        sel = [r for r in rows if r["lat"] is not None
               and haversine_km(lat, lon, r["lat"], r["lon"]) <= radius]
        label = args.name or f"{lat:.3f}, {lon:.3f}"
        return sel, label, (lat, lon), radius

    want = args.city.casefold()
    names = {r["city"] for r in rows if r["city"]}
    match = [n for n in names if n.casefold() == want]
    if not match:
        close = difflib.get_close_matches(args.city, sorted(names), n=6, cutoff=0.6)
        close += [n for n in sorted(names) if want in n.casefold() and n not in close][:6]
        hint = f" Did you mean: {', '.join(close)}?" if close else " Try --list."
        parser.error(f"No check-ins in a city called '{args.city}'.{hint}")
    city = match[0]
    in_city = [r for r in rows if r["city"] == city]
    gps = [r for r in in_city if r["lat"] is not None]
    lat = sorted(r["lat"] for r in gps)[len(gps) // 2] if gps else None
    lon = sorted(r["lon"] for r in gps)[len(gps) // 2] if gps else None
    if args.radius and lat is not None:
        sel = [r for r in rows if r["city"] == city or (
            r["lat"] is not None and haversine_km(lat, lon, r["lat"], r["lon"]) <= args.radius)]
        label = args.name or f"{city} +{args.radius:g} km"
        return sel, label, (lat, lon), args.radius
    return in_city, args.name or city, (lat, lon) if lat is not None else None, None


def visits(rows):
    days = sorted({r["dday"] for r in rows})
    groups, cur = [], []
    for d in days:
        if cur and (d - cur[-1]).days > VISIT_GAP_DAYS:
            groups.append(cur)
            cur = []
        cur.append(d)
    if cur:
        groups.append(cur)
    by_day = defaultdict(list)
    for i, r in enumerate(rows):
        by_day[r["dday"]].append(i)
    out = []
    for g in groups:
        idx = [i for d in g for i in by_day[d]]
        glasses = Counter(rows[i]["glass"] for i in idx)
        out.append({"start": g[0].isoformat(), "end": g[-1].isoformat(),
                    "days": (g[-1] - g[0]).days + 1, "drink_days": len(g),
                    "drinks": len(idx), "top": glasses.most_common(1)[0][0], "idx": idx})
    return out


def place_stats(rows, all_rows, label, centre, radius):
    days = Counter(r["dday"] for r in rows)
    years_all = list(range(min(r["dday"].year for r in all_rows),
                           max(r["dday"].year for r in all_rows) + 1))
    by_year = Counter(r["dday"].year for r in rows)
    days_by_year = Counter(d.year for d in days)
    all_by_year = Counter(r["dday"].year for r in all_rows)

    def day_detail(d):
        rs = [r for r in rows if r["dday"] == d]
        return {"date": d.isoformat(), "count": len(rs), "glasses": [r["glass"] for r in rs],
                "from": rs[0]["ts"].strftime("%H:%M"), "to": rs[-1]["ts"].strftime("%H:%M")}
    top_days = [day_detail(d) for d, _ in sorted(days.items(), key=lambda x: (-x[1], x[0]))[:5]]

    streak = longest_run(sorted(days))
    glasses = Counter(r["glass"] for r in rows)
    spots = Counter(s for s in (spot_of(r) for r in rows) if s)
    spot_days = defaultdict(set)
    spot_first = {}
    for r in rows:
        s = spot_of(r)
        if s:
            spot_days[s].add(r["dday"])
            spot_first.setdefault(s, r["dday"])

    def clock_key(r):
        return ((r["ts"].hour - DAY_START_HOUR) % 24) * 60 + r["ts"].minute
    earliest, latest = min(rows, key=clock_key), max(rows, key=clock_key)

    ym = Counter((r["dday"].year, r["dday"].month) for r in rows)
    (bym_y, bym_m), bym_n = max(ym.items(), key=lambda x: (x[1], x[0]))
    vs = visits(rows)
    longest_visit = max(vs, key=lambda v: (v["drink_days"], v["drinks"]))

    countries = Counter((r["country"], r["iso"]) for r in rows if r["country"])
    cities = Counter(r["city"] for r in rows if r["city"])

    def brief(r):
        return {"t": r["ts"].strftime("%Y-%m-%d %H:%M"), "glass": r["glass"], "spot": spot_of(r)}

    return {
        "label": label,
        "centre": centre, "radius": radius,
        "total": len(rows), "drink_days": len(days),
        "per_drink_day": round(len(rows) / len(days), 2),
        "share": round(100 * len(rows) / len(all_rows), 1),
        "years_n": len(by_year), "years_all": years_all,
        "by_year": [by_year.get(y, 0) for y in years_all],
        "days_by_year": [days_by_year.get(y, 0) for y in years_all],
        "share_by_year": [round(100 * by_year.get(y, 0) / all_by_year[y], 1) if all_by_year.get(y) else 0
                          for y in years_all],
        "year_month": {f"{y}-{m:02d}": n for (y, m), n in ym.items()},
        "busiest_month": {"key": f"{bym_y}-{bym_m:02d}", "n": bym_n},
        "first": brief(rows[0]), "last": brief(rows[-1]),
        "top_days": top_days,
        "streak": {"n": streak[0], "start": str(streak[1]), "end": str(streak[2])},
        "glasses": glasses.most_common(),
        "spots": [{"name": s, "n": n, "days": len(spot_days[s]), "first": spot_first[s].isoformat()}
                  for s, n in spots.most_common(12)],
        "spots_n": len(spots),
        "earliest": {"time": earliest["ts"].strftime("%H:%M"), "date": earliest["dday"].isoformat(), "glass": earliest["glass"]},
        "latest": {"time": latest["ts"].strftime("%H:%M"), "date": latest["dday"].isoformat(), "glass": latest["glass"]},
        "weekdays": [Counter(r["dday"].weekday() for r in rows).get(w, 0) for w in range(7)],
        "hours": [Counter(r["ts"].hour for r in rows).get((h + DAY_START_HOUR) % 24, 0) for h in range(24)],
        "months": [Counter(r["dday"].month for r in rows).get(m, 0) for m in range(1, 13)],
        "visits": vs, "longest_visit": {k: v for k, v in longest_visit.items() if k != "idx"},
        "countries": [{"name": c, "flag": flag(i), "n": n} for (c, i), n in countries.most_common()],
        "cities": cities.most_common(8),
        "no_gps": sum(1 for r in rows if r["lat"] is None),
    }


def slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_") or "place"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--city", help="City name as in the addresses (case-insensitive)")
    where.add_argument("--center", metavar="LAT,LON", help="GPS point, combine with --radius")
    where.add_argument("--list", action="store_true", help="List the cities with the most drinks")
    ap.add_argument("--radius", type=float, metavar="KM",
                    help="Radius in km around --center (default 2) or around the --city centre")
    ap.add_argument("--name", help="Title to show on the page (default: the city or coordinates)")
    ap.add_argument("--data", default=str(HERE / "history_Total.json"))
    ap.add_argument("--out", help="Output file (default: place_<name>.html)")
    ap.add_argument("--offline", action="store_true",
                    help="Shareable page that works without internet (embedded map, "
                         "written as place_<name>_offline.html)")
    args = ap.parse_args()

    rows = load(args.data, Geo())

    if args.list:
        c = Counter((r["city"], r["country"]) for r in rows if r["city"])
        for (city, country), n in c.most_common(40):
            print(f"{n:5d}  {city}  ({country})")
        return

    sel, label, centre, radius = select(rows, args, ap)
    if not sel:
        ap.error("No check-ins at that place.")
    stats = place_stats(sel, rows, label, centre, radius)
    payload = {"s": stats, "pts": map_points(sel), "names": DRINK_NAMES, "dayStart": DAY_START_HOUR,
               "icons": icon_uris([g for g, _ in stats["glasses"]]), "visitGap": VISIT_GAP_DAYS}
    suffix = "_offline" if args.offline else ""
    out = Path(args.out) if args.out else HERE / f"place_{slug(label)}{suffix}.html"
    out.write_text(render_template("place_template.html", payload, offline=args.offline, title=label),
                   encoding="utf-8")
    print(f"{label}: {stats['total']} drinks on {stats['drink_days']} days over {stats['years_n']} years, "
          f"{len(stats['visits'])} visits, {stats['spots_n']} spots → {out}")


if __name__ == "__main__":
    main()

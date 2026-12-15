"""Offline basemap for the HTML pages, built from Natural Earth (public domain).

Instead of loading map tiles from the internet, the page gets vector layers
embedded as GeoJSON:

* countries (borders and coastline) for the whole map, coarse (1:50m);
* around the check-ins ("detail areas"): detailed countries (1:10m), lakes,
  rivers, built-up areas, major roads and place names.

Detail areas are 0.5° grid cells that contain at least one check-in, padded and
merged, so the file stays small even when the year spans several continents.
"""

import math
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEAFLET_DIR = HERE / "vendor" / "leaflet"

CELL_DEG = 0.5          # grid used to find where the check-ins are
CELL_PAD_DEG = 0.3      # detail reaches this far beyond a cell
MAX_PLACES = 2500


@lru_cache(maxsize=None)
def _records(category, name, resolution):
    import cartopy.io.shapereader as shp
    path = shp.natural_earth(resolution=resolution, category=category, name=name)
    return [(r.geometry, r.attributes) for r in shp.Reader(path).records() if r.geometry is not None]


def _clip(records, area, tolerance, precision, keep=None):
    """Clip geometries to `area`, simplify, snap to a grid, return GeoJSON dicts."""
    import shapely
    from shapely.geometry import mapping
    out = []
    minx, miny, maxx, maxy = area.bounds
    for geom, attrs in records:
        if keep and not keep(attrs):
            continue
        b = geom.bounds
        if b[2] < minx or b[0] > maxx or b[3] < miny or b[1] > maxy:
            continue
        if not geom.intersects(area):
            continue
        g = geom.intersection(area)
        if tolerance:
            g = g.simplify(tolerance, preserve_topology=True)
        g = shapely.set_precision(g, precision)
        if g.is_empty:
            continue
        out.append(mapping(g))
    return out


def own_labels(points):
    """Labels from the check-ins themselves: cities, and venues/addresses up close.

    Natural Earth only knows larger places, so the names in your own data fill the
    gaps. Returns [name, lat, lon, rank] like the Natural Earth places.
    """
    def median(vals):
        vals = sorted(vals)
        return vals[len(vals) // 2]

    def group(key):
        g = {}
        for p in points:
            k = key(p)
            if k:
                g.setdefault(k, []).append(p)
        return g

    labels = []
    for city, ps in group(lambda p: p.get("c")).items():
        n = len(ps)
        rank = 2 if n >= 50 else 4 if n >= 10 else 6 if n >= 3 else 8
        labels.append([city, round(median(p["la"] for p in ps), 4),
                       round(median(p["lo"] for p in ps), 4), rank])
    for spot, ps in group(lambda p: (p.get("a") or "").split(", ")[0] if p.get("a", "").count(", ") >= 2 else None).items():
        labels.append([spot, round(median(p["la"] for p in ps), 5),
                       round(median(p["lo"] for p in ps), 5), 10])
    return labels


def build_basemap(latlons, extra_places=()):
    """Return the basemap payload for a list of (lat, lon) check-in positions.

    extra_places: [name, lat, lon, rank] labels to add (see own_labels)."""
    from shapely.geometry import box
    from shapely.ops import unary_union

    if not latlons:
        return None
    lats = [p[0] for p in latlons]
    lons = [p[1] for p in latlons]
    span = max(max(lats) - min(lats), max(lons) - min(lons), 0.05)
    pad = max(2.0, span * 0.6)
    extent = box(max(-180, min(lons) - pad), max(-85, min(lats) - pad),
                 min(180, max(lons) + pad), min(85, max(lats) + pad))

    cells = {(math.floor(la / CELL_DEG), math.floor(lo / CELL_DEG)) for la, lo in latlons}
    detail = unary_union([
        box(c[1] * CELL_DEG - CELL_PAD_DEG, c[0] * CELL_DEG - CELL_PAD_DEG,
            (c[1] + 1) * CELL_DEG + CELL_PAD_DEG, (c[0] + 1) * CELL_DEG + CELL_PAD_DEG)
        for c in cells
    ])
    coarse_area = extent.difference(detail)

    coarse_tol = max(0.01, (extent.bounds[2] - extent.bounds[0]) / 3000)
    layers = {
        "land": (_clip(_records("cultural", "admin_0_countries", "50m"), coarse_area, coarse_tol, 0.001)
                 + _clip(_records("cultural", "admin_0_countries", "10m"), detail, 0.0005, 0.0001)),
        "urban": _clip(_records("cultural", "urban_areas", "10m"), detail, 0.0005, 0.0001),
        "lakes": (_clip(_records("physical", "lakes", "50m"), coarse_area, coarse_tol, 0.001)
                  + _clip(_records("physical", "lakes", "10m"), detail, 0.0005, 0.0001)),
        "rivers": _clip(_records("physical", "rivers_lake_centerlines", "10m"), detail, 0.0005, 0.0001),
        "roads": _clip(_records("cultural", "roads", "10m"), detail, 0.0005, 0.0001,
                       keep=lambda a: a.get("type") != "Ferry Route"),
    }

    places = []
    for geom, a in _records("cultural", "populated_places", "10m"):
        lon, lat = a.get("LONGITUDE"), a.get("LATITUDE")
        if lon is None or lat is None:
            continue
        from shapely.geometry import Point
        pt = Point(lon, lat)
        rank = a.get("SCALERANK", 10)
        if detail.contains(pt) or (rank <= 3 and extent.contains(pt)):
            places.append([a.get("NAME"), round(lat, 4), round(lon, 4), rank])
    known = {p[0] for p in extra_places}
    places = [p for p in places if p[0] not in known] + list(extra_places)
    places.sort(key=lambda p: p[3])
    layers["places"] = places[:MAX_PLACES]
    layers["attribution"] = "Map data: Natural Earth (public domain)"
    return layers


def leaflet_inline():
    """Leaflet CSS and JS as inline <style>/<script> blocks."""
    css = (LEAFLET_DIR / "leaflet.css").read_text(encoding="utf-8")
    js = (LEAFLET_DIR / "leaflet.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    return f"<style>\n{css}\n</style>\n<script>\n{js}\n</script>"

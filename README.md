# Beer With Me – Flashback

Turn a Beer With Me check-in history into interactive HTML pages:

- **`flashback.py`**: a yearly flashback (your year in drinks)
- **`place_overview.py`**: an all-time overview of one city or GPS location

Each run writes one self-contained `.html` file. Open it in any browser, no server needed.

---

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# put your exported history next to the scripts
cp /path/to/history_Total.json .

python flashback.py                      # latest year  → flashback_2026.html
python flashback.py --year 2025          #              → flashback_2025.html
python place_overview.py --city Berlin   #              → place_Berlin.html

# shareable, works without internet
python flashback.py --year 2025 --offline         # → flashback_2025_offline.html
python place_overview.py --city Berlin --offline  # → place_Berlin_offline.html
```

The first run downloads the Natural Earth country and city shapefiles through
cartopy (a few MB, cached afterwards).

---

## Yearly flashback: `flashback.py`

```
python flashback.py [--year YYYY | --all-years] [--home CITY ...] [--offline] [--data FILE] [--out-dir DIR]
```

| Option | Meaning |
|---|---|
| `--year 2025` | Year to look back on. Default: the latest year in the data. |
| `--all-years` | Write one page per year. |
| `--home CITY` | Home city, can be repeated (`--home Berlin --home Munich`). Default: detected automatically. |
| `--data FILE` | History file. Default: `history_Total.json`. |
| `--out-dir DIR` | Where to write the pages. Default: next to the script. |
| `--offline` | Shareable page that works without internet (see [Offline pages](#offline-pages-for-sharing)). |

**What is on the page**

- **Headline numbers:** drinks, drinking days, drinks per drinking day, countries,
  cities and distance between check-ins, each compared with the year before.
- **Highlights:**
  - Biggest day, with its drinks shown as icons, plus the runner-up days.
  - Favourite drink, and drink types tried for the first time.
  - Longest streak and longest break.
  - Busiest month, favourite weekday and peak hour.
  - Earliest and latest drink.
  - Your local, the place farthest from home, and the first and last drink of the year.
- **On the road:**
  - A map of every check-in, switchable between dark and satellite tiles.
  - **Replay the year** adds the drinks to the map in chronological order.
  - Detected trips: click one to zoom in and replay it.
  - Countries (marked NEW for first visits), top cities and the drink mix.
- **When you drank:** a calendar of every day, plus drinks per month, weekday and hour,
  with a table view.

## Place overview: `place_overview.py`

```
python place_overview.py --list
python place_overview.py --city NAME [--radius KM] [--name TITLE]
python place_overview.py --center LAT,LON [--radius KM] [--name TITLE]
```

| Option                              | Meaning                                                                                       |
| ----------------------------------- | --------------------------------------------------------------------------------------------- |
| `--list`                            | Print the 40 cities with the most drinks (to find the exact city name).                       |
| `--city Berlin`                     | All check-ins whose address is in that city (case-insensitive; typos get suggestions).        |
| `--city Munich --radius 10`         | The city plus every check-in within 10 km of its centre (suburbs).                            |
| `--center 52.520,13.405 --radius 1` | Every check-in within 1 km of a GPS point (radius default: 2 km).                             |
| `--name "Berlin Mitte"`             | Title of the page and output file name.                                                       |
| `--out FILE`                        | Output path. Default: `place_<name>.html`.                                                    |
| `--offline`                         | Shareable page that works without internet (see [Offline pages](#offline-pages-for-sharing)). |

**What is on the page**

- **Headline numbers:** drinks, drinking days, share of all your drinks, visits,
  number of spots, and first and most recent drink.
- **Year by year:** drinks per year, the share of each year's drinks that happened here,
  and a month-by-year grid.
- **Highlights:**
  - Biggest day here, favourite drink and your local.
  - Longest streak, biggest visit and busiest month.
  - Earliest and latest drink, and the first and most recent drink here.
- **Map:** zoomed to the place, with **Replay all years** and a list of visits you can
  click to replay.
- **Also:** favourite spots by address, drink mix, and charts by weekday, calendar month
  and hour.

---

## Offline pages for sharing

Add `--offline` to either script to get a page that needs **no internet connection at
all**. You can send it by email or messenger, or open it on a plane. It is still a
single `.html` file:

| | Normal page | `--offline` page |
|---|---|---|
| Map library | Leaflet loaded from unpkg | Leaflet embedded (`vendor/leaflet/`) |
| Map background | Esri dark map or satellite tiles | Natural Earth vector map, embedded |
| Size | ~0.1 MB | ~0.3 MB for a city, ~1–2 MB for a busy year |
| Works offline | Everything except the map | Everything |

The embedded map shows:
- **Everywhere:** countries, borders and coastlines.
- **Around the places you drank:** detailed borders, lakes, rivers, built-up areas and
  major roads.
- **Place names** that appear as you zoom in. They come from Natural Earth plus the
  city names and venues or addresses in your own check-ins.

There are no streets: Natural Earth only goes down to major roads. Map tiles from
Esri or OpenStreetMap can't be used instead, because their terms don't allow
downloading tiles to bundle into a file. Natural Earth is public domain.

Building an offline page takes a few seconds longer. The first time, cartopy also
downloads the detailed Natural Earth layers (about 50 MB, cached afterwards).

---

## How things are counted

- **Drinking day:** runs from 06:00 to 05:59 the next morning. A beer at 01:30 counts
  for the evening before, and New Year's Eve stays in the old year.
- **Times:** local wall-clock time where the drink was logged.
- **Country:** taken from the GPS position (Natural Earth borders). If there is no GPS,
  the last line of the address is used.
- **City:** the second-to-last address line, with postcodes removed. If that is missing,
  the nearest Natural Earth populated place within 40 km is used.
- **Home base** (flashback): every city with at least 10 drinking days and at least
  15 % of the year's drinking days. If none qualifies, the city with the most drinking
  days is used. A year can have more than one home base, e.g. after a move. Override
  it with `--home`.
- **Trip** (flashback): a run of at least 2 check-ins more than 60 km from every home
  base, with gaps of at most 3 days. It is named after the farthest foreign country
  that holds a fair share of the drinks.
- **Visit** (place overview): drinking days at the place that are at most 2 days apart.
- **Distance:** straight lines between consecutive check-ins. Jumps under 2 km are
  ignored as GPS noise.

The thresholds are constants at the top of `flashback.py` and `place_overview.py`.

---

## Data format

`history_Total.json` is a JSON array of check-ins, as exported from the Beer With Me app:

```json
[
  {
    "id": 12345678,
    "timestamp": "2024-07-31T19:57:22.000+02:00",
    "glassType": "Beer",
    "latitude": 52.5219,
    "longitude": 13.4132,
    "accuracy": 15.0,
    "address": "Alexanderplatz 1\nBerlin\nGermany"
  }
]
```

`latitude`, `longitude` and `address` are optional. Check-ins without GPS count in all
statistics but are not shown on the map.

## Drink icons

The pages show an icon for every drink type. The original Beer With Me icons are in
`export/` and are embedded into the pages automatically. The file name for each drink
type is listed in `ICON_FILES` in `flashback.py`.

The icons are artwork from the Beer With Me app. Keep this repository private: if it
is ever made public, remove `export/` first. If an icon is missing, the pages draw a
simple glass in a colour per drink type instead.

---

## Notes

- **Privacy:** the generated pages contain the timestamp and GPS position of every
  drink. Share them deliberately. `.gitignore` keeps the history file and all generated
  pages out of the repository.
- **Offline:** on a normal page the map needs an internet connection (Leaflet from
  unpkg, Esri map tiles) and everything else works offline. Use `--offline` for a page
  that works without internet entirely.
- **Layout:** the page layout lives in `flashback_template.html` and
  `place_template.html`. Shared styles and chart/map code are in `flashback_common.css`
  and `flashback_common.js` and are inlined when a page is generated.
- **`analysis.py`** is the earlier matplotlib/cartopy animation (MP4). It is kept for
  reference, needs `pandas` and `matplotlib`, and reads the drink icons from `export/`.

## Files

| File | Purpose |
|---|---|
| `flashback.py` | Yearly flashback generator; also holds the shared loading and statistics code |
| `place_overview.py` | City / GPS location overview generator |
| `flashback_template.html`, `place_template.html` | Page layouts |
| `flashback_common.css`, `flashback_common.js` | Shared styles, charts, tooltip and map replay |
| `offline_map.py` | Embedded Natural Earth basemap and inline Leaflet for `--offline` |
| `vendor/leaflet/` | Leaflet 1.9.4 (BSD-2-Clause, see its `LICENSE`) for offline pages |
| `requirements.txt` | Python dependencies |
| `analysis.py` | Earlier animation script (legacy) |
| `export/` | Beer With Me drink icons (`.webp`) |

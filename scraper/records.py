"""NWU all-time Top 10 lists.

The official lists are Word documents ("All-Time Indoor/Outdoor Charts") linked
from the History and Records page on nwusports.com. NWU only refreshes them
occasionally, so marks that current athletes post on TFRRS after the document's
date are merged in and flagged as new.
"""
import datetime as dt
import html
import io
import re
import urllib.request
import zipfile

HISTORY_PAGE = "https://nwusports.com/sports/2013/10/23/MTRACK_1023134719.aspx"
CDN = "https://dxbhsrqyrr690.cloudfront.net/sidearm.nextgen.sites/nebrwesleyan.sidearmsports.com"
TOP = 10

# Record-board event name -> TFRRS event name, for merging new marks.
# Relays and the 10-lap-track 400 are kept as published but never merged.
TFRRS_EVENT = {
    "55 Meters": "55 Meters", "60 Meters": "60 Meters", "100 Meters": "100 Meters",
    "200 Meters": "200 Meters", "300 Meters": "300 Meters", "400 Meters": "400 Meters",
    "400 Meters (200 Track)": "400 Meters", "600 Meters": "600 Meters",
    "800 Meters": "800 Meters", "1,000 Meters": "1000 Meters", "1,500 Meters": "1500 Meters",
    "Mile": "Mile", "3,000 Meters": "3000 Meters", "5,000 Meters": "5000 Meters",
    "10,000 Meters": "10,000 Meters", "3,000 Meter Steeplechase": "3000 Steeplechase",
    "55 Meter High Hurdles": "55 Hurdles", "55 Meter Hurdles": "55 Hurdles",
    "60 Meter Hurdles": "60 Hurdles", "100 Meter Hurdles": "100 Hurdles",
    "110 Meter Hurdles": "110 Hurdles", "400 Meter Hurdles": "400 Hurdles",
    "High Jump": "High Jump", "Pole Vault": "Pole Vault", "Long Jump": "Long Jump",
    "Triple Jump": "Triple Jump", "Shot Put": "Shot Put", "Weight Throw": "Weight Throw",
    "Discus": "Discus", "Hammer Throw": "Hammer", "Javelin": "Javelin",
    "Javelin (New)": "Javelin", "Pentathlon": "Pentathlon", "Heptathlon": "Heptathlon",
    "Decathlon": "Decathlon",
}
FIELD = ("Jump", "Vault", "Put", "Throw", "Discus", "Javelin")
MULTI = ("athlon",)
# Outdoor board rule: wind-aided marks of 4.0 m/s and above are excluded.
BOARD_WIND_LIMIT = 4.0

HEADER = re.compile(r"^\s*(Men|Women)[’'`]s\s+(.+?)\s*$")
ROW = re.compile(
    r"^\s*(?:(?P<place>\d+)\s*\.)?\s*(?P<name>[^\d]+?)\s*"
    r"(?P<mark>\d+:\d{2}(?:\.\d{1,2})?|\d+,\d{3}|\d+(?:\.\d{1,2})?)\s*"
    r"(?:\((?P<alt>[^)]*)\))?\s*(?P<year>(?:19|20)\d{2})?\s*$")


def kind_of(event):
    if any(w in event for w in MULTI):
        return "points"
    if any(w in event for w in FIELD):
        return "distance"
    return "time"


def value_of(mark, kind):
    m = mark.replace(",", "")
    try:
        if kind == "time":
            secs = 0.0
            for part in m.split(":"):
                secs = secs * 60 + float(part)
            return round(secs, 3)
        return float(m)
    except ValueError:
        return None


def better(kind, a, b):
    return a < b if kind == "time" else a > b


def docx_lines(data):
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
    for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S):
        yield html.unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)))


def parse_board(data, season_type):
    events, cur, last_place = [], None, 0
    for line in docx_lines(data):
        line = line.replace(" ", " ").rstrip()
        h = HEADER.match(line)
        if h:
            name = re.sub(r"\s+", " ", h.group(2)).strip()
            name = re.sub(r"^(\d+) meters$", r"\1 Meters", name)
            name = {"4x400": "4x400 Relay", "4x800": "4x800 Relay", "4x100": "4x100 Relay",
                    "4x200": "4x200 Relay", "Sprint Medley": "Sprint Medley Relay",
                    "Distance Medley": "Distance Medley Relay"}.get(name, name)
            cur = {"event": name, "gender": "m" if h.group(1) == "Men" else "f",
                   "type": season_type, "kind": kind_of(name),
                   "relay": bool(re.search(r"4x|Relay|Medley", name)),
                   "tfrrs_event": TFRRS_EVENT.get(name), "entries": []}
            events.append(cur)
            last_place = 0
            continue
        if not cur or not line.strip():
            continue
        r = ROW.match(line)
        if not r:
            continue
        place = int(r.group("place")) if r.group("place") else last_place
        last_place = place or last_place
        mark = r.group("mark")
        cur["entries"].append({
            "place": place,
            "name": re.sub(r"\s+", " ", r.group("name")).strip(" .-"),
            "mark": mark,
            "alt": (r.group("alt") or "").strip(),
            "year": r.group("year") or "",
            "value": value_of(mark, cur["kind"]),
        })
    return [e for e in events if e["entries"]]


def find_board_urls(fetch):
    """Newest Indoor/Outdoor chart documents linked from the History page."""
    page = fetch(HISTORY_PAGE)
    urls = {}
    for path in re.findall(r'href="(/documents/(\d{4}/\d{1,2}/\d{1,2})/[^"]*?(Indoor|Outdoor)'
                           r'_Charts[^"]*?\.docx)"', page):
        href, date, kind = path
        kind = kind.lower()
        if kind not in urls or date > urls[kind][1]:
            urls[kind] = (href, date)
    return {k: (CDN + href, dt.datetime.strptime(d, "%Y/%m/%d").date().isoformat())
            for k, (href, d) in urls.items()}


def fetch_bytes(url, ua):
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def name_key(s):
    s = re.sub(r"[^a-z ]", "", s.lower().replace("-", " "))
    parts = s.split()
    return (parts[0][:3] if parts else "", parts[-1] if parts else "")


def insert_mark(entries, new, kind):
    """Slot a new mark in ahead of the first entry it beats. The board's own order
    is kept as published (it ranks a few old hand times by NWU's own rules)."""
    for i, e in enumerate(entries):
        if better(kind, new["value"], e["value"]):
            entries.insert(i, new)
            return
    entries.append(new)


def renumber(entries, kind):
    """Places with ties (equal marks share a place); keep the top 10 plus ties."""
    out = []
    for i, e in enumerate(entries):
        tied = i > 0 and e["value"] == entries[i - 1]["value"]
        e["place"] = out[-1]["place"] if tied and out else i + 1
        if e["place"] > TOP:
            break
        out.append(e)
    return out


def merge_new_marks(board, athletes, team="Nebraska Wesleyan"):
    """Add current athletes' NWU marks newer than the board document."""
    since = board["as_of"]
    for ev in board["events"]:
        if ev["relay"] or not ev["tfrrs_event"] or any(e["value"] is None for e in ev["entries"]):
            continue
        entries, changed = ev["entries"], False
        for a in athletes:
            if a["gender"] != ev["gender"]:
                continue
            best = None
            for r in a.get("results", []):
                if (r["type"] != ev["type"] or r["event"] != ev["tfrrs_event"] or r["relay"]
                        or r.get("team") != team or r["value"] is None or not r["date"]
                        or r["date"] <= since):
                    continue
                if ev["type"] == "outdoor" and r["wind"] is not None and r["wind"] >= BOARD_WIND_LIMIT:
                    continue
                if best is None or better(ev["kind"], r["value"], best["value"]):
                    best = r
            if not best:
                continue
            year = (int("20" + best["acad"][-2:]) if ev["type"] == "indoor"
                    else int(best["date"][:4]))
            new = {"name": a["name"], "mark": best["mark"].rstrip("m"), "alt": "", "year": str(year),
                   "value": best["value"], "new": True, "meet": best["meet"],
                   "date": best["date"], "result_url": best["result_url"]}
            same = [e for e in entries if name_key(e["name"]) == name_key(a["name"])]
            if same and not better(ev["kind"], best["value"], same[0]["value"]):
                continue
            if same:
                new["previous"] = same[0]["mark"]
                entries.remove(same[0])
            insert_mark(entries, new, ev["kind"])
            changed = True
        if changed:
            ev["entries"] = renumber(entries, ev["kind"])


def scrape_records(fetch, ua, athletes, saved):
    """Return {'indoor': board, 'outdoor': board}; falls back to saved boards."""
    boards = {}
    try:
        urls = find_board_urls(fetch)
    except Exception as e:  # noqa: BLE001
        print(f"  ! records page: {e}")
        urls = {}
    for kind in ("indoor", "outdoor"):
        board = None
        if kind in urls:
            url, as_of = urls[kind]
            try:
                board = {"source": url, "as_of": as_of,
                         "events": parse_board(fetch_bytes(url, ua), kind)}
                print(f"records ({kind}): {len(board['events'])} events, board dated {as_of}")
            except Exception as e:  # noqa: BLE001
                print(f"  ! records {kind}: {e}")
        if board is None and kind in saved:
            board = saved[kind]  # NWU page unreachable: reuse last run's copy
        if board is None:
            continue
        for ev in board["events"]:
            # "official" is the board exactly as published; "entries" adds new marks
            ev["official"] = ev.get("official") or [dict(e) for e in ev["entries"]]
            ev["entries"] = [dict(e) for e in ev["official"]]
        merge_new_marks(board, athletes)
        boards[kind] = board
    return boards

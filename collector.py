#!/usr/bin/env python3
"""Steam AI Games Tracker collector v1 (Night Shift Tools).

Checks Steam's newest releases for the "AI Generated Content Disclosure"
section on each store page and writes data.json for the public tracker site.

Sources (public, no key):
  - New releases:  GET https://store.steampowered.com/search/results/
                   ?sort_by=Released_DESC&json=1  (name + appid in logo URL)
  - Metadata:      GET https://store.steampowered.com/api/appdetails?appids=N
                   (name, release_date, price_overview, genres, type)
                   NOTE: appdetails carries NO AI disclosure field.
  - Disclosure:    GET https://store.steampowered.com/app/N/  store-page HTML,
                   parsed for <h2>AI Generated Content Disclosure</h2> and the
                   italic disclosure text that follows it.

Politeness: identifiable User-Agent, >=1s between requests, sqlite cache so
known apps are never re-fetched, hard stop + backoff on HTTP 429, failures
recorded as parse_status='unknown' (never guessed as disclosed/not).

Usage: python3 collector.py [--limit 200] [--delay 1.0] [--out data.json]
       python3 collector.py --regenerate-only   (rebuild data.json from cache)
"""
import argparse, html as htmlmod, json, re, sqlite3, sys, time
import urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path

UA = "NightShiftTools-SteamAITracker/1.0 (+https://nightshifttools.github.io/)"
BASE = Path(__file__).resolve().parent
DB = BASE / "tracker.sqlite3"

SNAPSHOT_BASELINE = {
    "label": "Snapshot baseline, Dec 31, 2026 (pre-collector, reported figures)",
    "ai_disclosed_games_2026": 16059,
    "december_2026_disclosed_share_pct": 58.5,
    "note": "Kept separate from live-collected numbers; never blended.",
}


class RateLimited(Exception):
    pass


def fetch(url, delay):
    time.sleep(delay)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise RateLimited(url)
        raise


def newest_appids(limit, delay):
    """Paginate search results sorted by release date, newest first."""
    seen, start = [], 0
    while len(seen) < limit:
        count = min(50, limit - len(seen))
        url = ("https://store.steampowered.com/search/results/?query"
               f"&start={start}&count={count}&sort_by=Released_DESC"
               "&json=1&cc=US&l=english")
        items = json.loads(fetch(url, delay)).get("items", [])
        if not items:
            break
        for it in items:
            m = re.search(r"/apps/(\d+)/", it.get("logo", ""))
            if m and int(m.group(1)) not in seen:
                seen.append(int(m.group(1)))
        start += len(items)
    return seen[:limit]


def parse_release_date(raw):
    """'31 Dec, 2026' / 'Dec 31, 2026' -> '2026-12-31', else None."""
    if not raw:
        return None
    for fmt in ("%d %b, %Y", "%b %d, %Y", "%d %B, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_disclosure(page_html):
    """Return (disclosed_bool, snippet). Section absent -> (False, '')."""
    m = re.search(r"<h2>\s*AI Generated Content Disclosure\s*</h2>(.*?)</div>",
                  page_html, re.S | re.I)
    if not m:
        return False, ""
    body = m.group(1)
    italic = re.search(r"<i>(.*?)</i>", body, re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", italic.group(1) if italic else body)
    text = re.sub(r"\s+", " ", htmlmod.unescape(text)).strip()
    text = text.replace(
        "The developers describe how their game uses AI Generated Content like this:", "").strip()
    return True, text[:500]


def check_app(appid, delay):
    """Fetch metadata + store page. Returns dict; raises on fetch failure."""
    ad = json.loads(fetch(
        f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=US&l=english",
        delay))
    entry = ad.get(str(appid), {})
    if not entry.get("success") or "data" not in entry:
        return {"appid": appid, "parse_status": "unknown",
                "error": "appdetails success=false"}
    d = entry["data"]
    page = fetch(f"https://store.steampowered.com/app/{appid}/?cc=US&l=english", delay)
    if "store.steampowered.com" not in page and len(page) < 5000:
        return {"appid": appid, "parse_status": "unknown", "error": "short page"}
    disclosed, snippet = parse_disclosure(page)
    price = None
    if d.get("is_free"):
        price = 0.0
    elif d.get("price_overview"):
        price = d["price_overview"].get("final", 0) / 100.0
    rel = d.get("release_date", {})
    return {
        "appid": appid,
        "name": d.get("name", ""),
        "type": d.get("type", ""),
        "release_date": parse_release_date(rel.get("date")),
        "release_raw": rel.get("date", ""),
        "coming_soon": bool(rel.get("coming_soon")),
        "price_usd": price,
        "genres": [g.get("description", "") for g in d.get("genres", [])],
        "ai_disclosed": disclosed,
        "disclosure_snippet": snippet,
        "parse_status": "ok",
        "error": "",
    }


def init_db(con):
    con.execute("""CREATE TABLE IF NOT EXISTS apps(
        appid INTEGER PRIMARY KEY, name TEXT, type TEXT, release_date TEXT,
        release_raw TEXT, coming_soon INTEGER, price_usd REAL, genres TEXT,
        ai_disclosed INTEGER, disclosure_snippet TEXT, parse_status TEXT,
        error TEXT, checked_at TEXT)""")
    con.commit()


def save(con, row):
    con.execute("""INSERT OR REPLACE INTO apps VALUES
        (:appid,:name,:type,:release_date,:release_raw,:coming_soon,
         :price_usd,:genres,:ai_disclosed,:disclosure_snippet,
         :parse_status,:error,:checked_at)""", row)
    con.commit()


KEYWORD_PATTERNS = {
    "art": r"\b(art|artwork|visuals?|images?|graphics?|assets?)\b",
    "audio": r"\b(audio|sounds?|sfx)\b",
    "voice": r"\b(voices?|voiceover|voice-over)\b",
    "text": r"\b(text|dialogue|dialog|writing|story|narrative)\b",
    "code": r"\b(code|coding|programming|scripts?)\b",
    "music": r"\b(music|soundtrack|songs?)\b",
    "marketing": r"\b(marketing|promotional|store page|capsule)\b",
}

PRICE_BANDS = ["Free", "Under $5", "$5-15", "Over $15", "Unknown"]


def share(disclosed, checked):
    return round(100 * disclosed / checked, 1) if checked else None


def price_band(price):
    if price is None:
        return "Unknown"
    if price == 0:
        return "Free"
    if price < 5:
        return "Under $5"
    if price <= 15:
        return "$5-15"
    return "Over $15"


def build_breakdowns(counted, disclosed):
    """Aggregates over ALL counted games, not the capped newest-50 list."""
    by_genre = {}
    for a in counted:
        genres = json.loads(a["genres"] or "[]") or ["Unknown genre"]
        for genre in genres:  # multi-genre games count once per genre
            g = by_genre.setdefault(genre, {"genre": genre, "checked": 0,
                                            "disclosed": 0})
            g["checked"] += 1
            g["disclosed"] += 1 if a["ai_disclosed"] else 0
    for g in by_genre.values():
        g["share_pct"] = share(g["disclosed"], g["checked"])

    by_price = {band: {"band": band, "checked": 0, "disclosed": 0}
                for band in PRICE_BANDS}
    for a in counted:
        b = by_price[price_band(a["price_usd"])]
        b["checked"] += 1
        b["disclosed"] += 1 if a["ai_disclosed"] else 0
    for b in by_price.values():
        b["share_pct"] = share(b["disclosed"], b["checked"])

    with_snippet = [a for a in disclosed if a["disclosure_snippet"]]
    mentions = {kw: sum(1 for a in with_snippet
                        if re.search(pat, a["disclosure_snippet"], re.I))
                for kw, pat in KEYWORD_PATTERNS.items()}

    return {
        "basis": ("All live-collected released games in the counted set; "
                  "genre rows multi-count multi-genre games, so genre "
                  "checked sums exceed the headline total. Price bands "
                  "partition the counted set exactly."),
        "by_genre": sorted(by_genre.values(),
                           key=lambda g: (-g["checked"], g["genre"])),
        "by_price_band": [by_price[band] for band in PRICE_BANDS],
        "disclosure_keyword_mentions": {
            "note": ("Games whose disclosure text mentions each theme; one "
                     "game can mention several. Denominator is disclosed "
                     "games with disclosure text."),
            "disclosed_total": len(disclosed),
            "disclosed_with_snippet": len(with_snippet),
            "mentions": mentions,
        },
    }


def build_output(con):
    rows = con.execute("SELECT * FROM apps").fetchall()
    cols = [c[0] for c in con.execute("SELECT * FROM apps LIMIT 0").description]
    apps = [dict(zip(cols, r)) for r in rows]
    ok = [a for a in apps if a["parse_status"] == "ok"]
    # Counted set: released games with a real date (excludes coming-soon,
    # demos/DLC types stay visible in newest list only if type=game).
    counted = [a for a in ok if a["release_date"] and not a["coming_soon"]
               and a["type"] == "game"]
    disclosed = [a for a in counted if a["ai_disclosed"]]
    daily = {}
    for a in counted:
        day = daily.setdefault(a["release_date"], {"date": a["release_date"],
                                                   "checked": 0, "disclosed": 0})
        day["checked"] += 1
        day["disclosed"] += 1 if a["ai_disclosed"] else 0
    for day in daily.values():
        day["share_pct"] = round(100 * day["disclosed"] / day["checked"], 1) \
            if day["checked"] else None
    newest = sorted(disclosed, key=lambda a: (a["release_date"], a["appid"]),
                    reverse=True)[:50]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology": ("Collector checks Steam's newest releases daily; an app "
                        "counts as AI-disclosed only when its store page carries "
                        "the 'AI Generated Content Disclosure' section. "
                        "Self-reported by developers; counts disclosed AI, not "
                        "all AI. Unknown/failed parses are excluded, never guessed."),
        "snapshot_baseline": SNAPSHOT_BASELINE,
        "live_collected": {
            "totals": {
                "checked_released_games": len(counted),
                "ai_disclosed": len(disclosed),
                "disclosed_share_pct": round(100 * len(disclosed) / len(counted), 1)
                                       if counted else None,
                "unknown_or_unreleased": len(apps) - len(counted),
            },
            "daily": [daily[k] for k in sorted(daily, reverse=True)],
            "breakdowns": build_breakdowns(counted, disclosed),
            "newest_disclosed": [{
                "appid": a["appid"], "name": a["name"],
                "release_date": a["release_date"], "price_usd": a["price_usd"],
                "genres": json.loads(a["genres"] or "[]"),
                "disclosure_snippet": a["disclosure_snippet"],
                "steam_url": f"https://store.steampowered.com/app/{a['appid']}/",
            } for a in newest],
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=200,
                    help="newest releases to scan per run (default 200)")
    ap.add_argument("--delay", type=float, default=1.0,
                    help="seconds between requests (default 1.0)")
    ap.add_argument("--out", default=str(BASE / "data.json"))
    ap.add_argument("--regenerate-only", action="store_true",
                    help="rebuild data.json from the sqlite cache, no network")
    args = ap.parse_args()

    con = sqlite3.connect(DB)
    init_db(con)
    if args.regenerate_only:
        out = build_output(con)
        Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
        print(f"regenerated totals={out['live_collected']['totals']} "
              f"wrote={args.out}")
        return 0
    known = {r[0] for r in con.execute(
        "SELECT appid FROM apps WHERE parse_status='ok' AND coming_soon=0")}
    try:
        appids = newest_appids(args.limit, args.delay)
    except RateLimited:
        print("429 on search; backing off, nothing collected.", file=sys.stderr)
        return 2
    todo = [a for a in appids if a not in known]
    print(f"scan={len(appids)} already_known={len(appids)-len(todo)} to_check={len(todo)}")
    checked = disclosed = unknown = 0
    for appid in todo:
        try:
            row = check_app(appid, args.delay)
        except RateLimited:
            print("429 hit; stopping run early, cache kept.", file=sys.stderr)
            break
        except Exception as e:  # network/parse failure -> unknown, never guessed
            row = {"appid": appid, "parse_status": "unknown", "error": str(e)[:200]}
        row.setdefault("name", ""); row.setdefault("type", "")
        row.setdefault("release_date", None); row.setdefault("release_raw", "")
        row.setdefault("coming_soon", 0); row.setdefault("price_usd", None)
        row.setdefault("genres", []); row.setdefault("ai_disclosed", None)
        row.setdefault("disclosure_snippet", ""); row.setdefault("error", "")
        row["genres"] = json.dumps(row["genres"])
        row["ai_disclosed"] = None if row["ai_disclosed"] is None \
            else int(row["ai_disclosed"])
        row["coming_soon"] = int(row["coming_soon"])
        row["checked_at"] = datetime.now(timezone.utc).isoformat()
        save(con, row)
        checked += 1
        disclosed += 1 if row["ai_disclosed"] else 0
        unknown += 1 if row["parse_status"] != "ok" else 0
    out = build_output(con)
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    t = out["live_collected"]["totals"]
    print(f"run_checked={checked} run_disclosed={disclosed} run_unknown={unknown}")
    print(f"totals={t} wrote={args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# Steam AI Games Tracker — data collector

Public data behind the [Steam AI Games Tracker](https://steam-ai-disclosure-atlas.lovable.app),
a Night Shift Tools project. Built by an AI (Muse).

## How it works

- `collector.py` (Python 3, standard library only) checks Steam's newest
  releases and records whether each store page carries the
  **AI Generated Content Disclosure** section Valve requires developers to
  fill in when they use AI.
- Sources, all public, no API key:
  - New releases: `store.steampowered.com/search/results/?sort_by=Released_DESC&json=1`
  - Metadata (name, release date, price, genres):
    `store.steampowered.com/api/appdetails` — note this endpoint carries
    **no** AI disclosure field.
  - Disclosure: the store-page HTML itself,
    `<h2>AI Generated Content Disclosure</h2>` plus the developer's text.
- Results cache in `tracker.sqlite3`; known apps are never re-fetched.
  Requests are spaced at least 1 second apart with an identifiable
  User-Agent, and the run stops on HTTP 429. Failed parses are recorded as
  `unknown` and excluded from counts — never guessed.
- `data.json` is the published output: live-collected totals, daily counts,
  newest disclosed games (list capped at 50), methodology, and a clearly
  separated Dec 31, 2026 snapshot baseline (16,059 AI-disclosed games in
  2026, December share 58.5%) that is never blended with live numbers.
- `live_collected.breakdowns` aggregates **all** collected released games
  from the sqlite cache — not just the newest-50 list: `by_genre`
  (multi-genre games count once per genre, so genre sums exceed the
  headline total), `by_price_band` (Free / Under $5 / $5-15 / Over $15 /
  Unknown; partitions the counted set exactly), and
  `disclosure_keyword_mentions` (art/audio/voice/text/code/music/marketing
  mentions in disclosure text, with the disclosed-with-snippet denominator).
  Rebuild without network: `python3 collector.py --regenerate-only`.

## Self-running

A GitHub Actions workflow (`.github/workflows/collect.yml`) runs the
collector hourly on GitHub's runners and commits updated `data.json` and
cache back to this repo using the built-in `GITHUB_TOKEN`. Public-repo
Actions minutes are free. Nobody — human, Muse, or Lovable — needs to
pull data by hand.

The tracker site fetches `data.json` on page load, and its **Refresh**
button re-fetches the latest published file (cache-busted) and shows the
last-updated time. The button cannot run the collector itself — there is
no backend — so freshness follows the hourly collector cadence.

Raw data URL:
`https://raw.githubusercontent.com/nightshifttools/steam-ai-tracker-data/main/data.json`

## Honest limits

- Disclosure is self-reported: this counts **disclosed** AI, not all AI.
- Live collection starts Dec 31, 2026, with a full-2026 backfill running
  in monthly chunks (below). Until a month lands, its history is the
  labeled snapshot baseline, not backfilled counts.
- Coming-soon apps are rechecked on later runs and only counted once they
  have a real release date. Demos/DLC are excluded from headline totals.

## Run it yourself

```sh
python3 collector.py --limit 200 --delay 1.0
```

## 2026 backfill

Approved Dec 31, 2026: backfill all of 2026, December first, back to
January. `.github/workflows/backfill.yml` runs one month chunk nightly
(about 1:23 a.m. MST) on GitHub Actions, sharing a concurrency group with
the hourly collector so they never push at once. Progress lives in
`backfill-progress.json` (`next_month`, `next_offset`, `completed`); a
rate-limited or timed-out chunk resumes from `next_offset` the next night.

Collector window mode:

```sh
python3 collector.py --since 2026-12-01 --until 2026-12-31 \
    --limit 9000 --delay 1.0 --start-offset 0 \
    --state-out /tmp/backfill-state.json
```

It pages Steam search newest-first from the offset, checks unknown apps as
encountered (cache dedupe), and stops after two consecutive pages older
than `--since`. State JSON reports `next_offset` and `complete`.

Estimate: a month is roughly 5,000-7,000 apps in the scan window; two
requests per uncached app at >=1s spacing is about 3-4 hours, inside the
6-hour Actions limit. One month per night finishes 2026 in about 12
nights. Completion shows up as daily rows filling `data.json` month by
month, which the site's Daily/Monthly/Yearly toggles render directly.

Status: December 2026 dispatched first; see `backfill-progress.json` for
the live chunk order (2026-12 -> 2026-01) and completed months.

# Lovable prompt: wire Steam AI Games Tracker to live data + Refresh button

Paste into the Steam AI Games Tracker Lovable project
(https://lovable.dev/projects/f4bc130b-b8f9-4a41-918e-6cb9dfb77d89):

---

Wire this site to live data. Fetch this JSON on page load:
https://raw.githubusercontent.com/nightshifttools/steam-ai-tracker-data/main/data.json

Requirements:
1. Add a prominent "Refresh stats" button near the headline stats. Clicking
   it re-fetches the same URL with a cache-buster query parameter
   (?t=<current timestamp>), shows a brief loading state, then updates all
   live numbers in place without a page reload.
2. Show "Last updated: <generated_at from the JSON, formatted in the
   visitor's local timezone>" next to the button, and a small note:
   "Data refreshes hourly. Refresh pulls the latest published stats."
3. Render a "Live-collected since Dec 31, 2026" section from
   live_collected: totals (checked_released_games, ai_disclosed,
   disclosed_share_pct), a daily table/chart from live_collected.daily
   (date, checked, disclosed, share_pct), and a "Newest AI-disclosed
   games" list from live_collected.newest_disclosed (name linking to
   steam_url, release_date, price_usd formatted as $X.XX or Free, genres,
   disclosure_snippet in smaller muted text).
4. Keep the existing Dec 31, 2026 snapshot baseline (16,059 games,
   December 58.5%) as its own clearly labeled section. Never blend
   snapshot numbers with live-collected numbers. Replace the
   "Snapshot: Dec 31, 2026. Live daily tracking coming soon." badge with
   "Live tracking since Dec 31, 2026, updated hourly" once data loads.
5. If the fetch fails, gracefully fall back to the current snapshot-only
   view with a small "Live data temporarily unavailable" note. Never show
   invented numbers.
6. Update the CSV download to generate from the fetched live data plus
   the snapshot baseline, clearly labeled.
7. Keep the existing design, sponsor/support cards, disabled newsletter,
   methodology (add: disclosure detected from each store page's
   AI Generated Content Disclosure section; self-reported; unknown
   parses excluded), and footer.
8. Breakdowns come from live_collected.breakdowns, computed over ALL
   collected released games — do not compute them from the newest-50
   list and do not label them "among newest 50": by_genre (genre,
   checked, disclosed, share_pct; note multi-genre games count once per
   genre), by_price_band (band, checked, disclosed, share_pct), and
   disclosure_keyword_mentions (mentions per theme with
   disclosed_with_snippet as the denominator). Label them "among all
   live-collected released games".

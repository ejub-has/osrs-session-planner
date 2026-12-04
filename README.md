# OSRS Session Planner 

A web app for planning an Old School RuneScape session. Look up a regular (non-ironman) account and it shows
XP and GP methods you can do right now, with XP/hr and GP/hr, full requirements, a best-in-slot gear table that
shows what the account can equip, and birdhouse and farm run timers.

It is advisory only. It reads public data (hiscores, wiki, Grand Exchange prices), never touches the game client,
and automates nothing. It does not use the WikiSync/RuneLite plugin API. Not affiliated with Jagex.

## What it does

| Tab | Contents |
| --- | --- |
| XP | Training methods per skill with XP/hr at the account's level, requirements and wiki links. Default skills: Slayer, Fishing, Woodcutting, Mining, Agility, Farming, Ranged, Magic. |
| GP | Money making guides with GP/hr, category, intensity, the kills/hr or trips/hr the figure assumes, and the boss strategy page. |
| Gear | Melee, ranged and magic ladders per slot. Usability is decided by skill levels only; quests and diaries appear as small notes. |
| Runs | Birdhouse and farm run timers with a "Ready at" time, optional browser notifications while a tab is open. |

Behaviour that matters:

- **No sign-in.** Type an RSN. Recent lookups are kept in the browser.
- **Qualified means skills.** Only skill levels gate a method. Quests, diaries, items and "other" are shown as notes
  you can tick off per account (stored in the browser).
- **Filters grey out, they do not hide**, unless you pick Hide. Filters: qualified only, "within the last N levels"
  (hides methods you have outgrown), minimum rate, skill or category. Search always hides non-matches and is scoped to the open tab.
- **Export** the visible table as CSV.

## Architecture

```
GitHub Actions (weekly + daily + manual)             Browser (on every open)
  tools/build_catalog.py  -- wiki API -->  data/catalog.json  ─┐
  tools/audit gear        -- wiki API -->  data/gear.json     ─┼─ GitHub Pages ──►  app
  tools/patches (curated)                  data/patches.json  ─┘                       │
                                                                                       ├─► hiscores  (account levels, live)
                                                                                       └─► never the wiki directly
```

**CI snapshot.** A scheduled job fetches and parses the wiki into JSON, commits it, and redeploys the site. The app
loads that file with `cache: no-cache`, so opening it always shows the latest published snapshot, and it fetches the
account's levels live from the hiscores each time. Wiki pages are fetched by CI, not by every visitor, which keeps load
on the wiki low. The job sends an identified User-Agent, waits one second between requests, uses `maxlag`, and
only refetches pages whose revision id changed.

| Mode | When | What |
| --- | --- | --- |
| `full` | Mondays, or manual | Money making guides, training pages, gear audit |
| `gp` | Tuesday to Saturday, or manual | Money making guide index only (GP/hr, category, intensity) |
| `gear` | manual | Audits gear requirements against item pages |

A build that finds fewer than 20 GP or 10 XP methods refuses to write, so a wiki layout change cannot publish an empty catalog.

## Deploy

1. Create a public repository (for example `osrs-session-planner`) and push this folder to `main`.
2. Settings > Pages > Build and deployment > Source: **GitHub Actions**.
3. Actions > **Probe upstreams** > Run workflow. It writes `report.json` and wiki page fixtures to the `probe-results` branch.
   `report.json` shows whether the hiscores answer a browser on your Pages origin (see below).
4. Actions > **Refresh data** > Run workflow with mode `full`. It commits `data/catalog.json` and redeploys.
5. Open `https://<user>.github.io/<repo>/`.

Until step 4 completes, the app shows a banner because `data/catalog.json` is a four-row sample.

### Hiscores access

The app calls `https://secure.runescape.com/m=hiscore_oldschool/index_lite.json` straight from the browser. If that
endpoint does not send CORS headers for your origin, the lookup fails with a "blocked" message. In that case:

1. Deploy `proxy/cloudflare-worker.js` as a Cloudflare Worker and set its `ALLOWED_ORIGIN` variable to your Pages origin.
2. Put the worker URL in `js/config.js` as `hiscoresProxyUrl` and push.

The worker accepts only `GET ?player=NAME` from that one origin, validates the name, and caches responses for 60 seconds.
The app tries the direct request first and uses the proxy only when it is configured and the direct call is blocked.

## Develop

```bash
npm test                                   # JavaScript unit tests (Node 20+)
python -m unittest discover -s . -t . -p "test_*.py"   # parser tests (Python 3.11+, beautifulsoup4)
python -m http.server 8080                 # serve the site locally
python -m tools.build_catalog --mode gp    # rebuild data from the wiki (needs network)
```

Layout: `js/` pure logic modules (`levels`, `hiscores`, `requirements`, `model`, `gear`, `timers`, `exporter`) plus
`app.js` for the UI; `tools/` the catalog builder and parsers; `data/` published JSON; `tests/` unit and
browser tests (`tests/e2e/run_e2e.py` needs Playwright).

## Known limits

- The wiki parsers were written against page structures inspected on 2026-12-03 and tested on synthetic fixtures.
  Run **Probe upstreams** to capture real pages; if a refresh logs warnings, the build report lists which pages did not parse.
- XP/hr comes from the wiki's training pages, whose tables vary. Methods without a clear XP/hr column are skipped.
- Gear requirements were curated by hand and are checked against item pages by the `full` and `gear` modes;
  `reqs_source` records whether an item was `curated`, `wiki-confirmed` or corrected from the `wiki`.
- GP/hr is the wiki's published figure for the day of the snapshot, not a live price calculation.
- Timers and ticked quests live in the browser's local storage, so they do not sync between devices.
- Sailing is included in the skill list; its hiscores position is assumed to follow Construction.

## Licence

Code: MIT (`LICENSE`). Data in `data/`: derived from the Old School RuneScape Wiki, CC BY-NC-SA 3.0 (`data/LICENSE.md`).

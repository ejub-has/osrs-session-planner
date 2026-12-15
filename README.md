# OSRS Session Planner

**Look up a regular OSRS account and see the XP methods, money makers and gear it can use right now, with farm and birdhouse timers.**

Live: <https://ejub-has.github.io/osrs-session-planner/>

## Contents
- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Deploy](#deploy)
- [Develop](#develop)
- [Known limits](#known-limits)
- [Licence](#licence)

A web app for planning an Old School RuneScape session. Look up a regular (non-ironman) account and it shows
XP and GP methods you can do right now, with XP/hr and GP/hr, full requirements, a best-in-slot gear table that
shows what the account can equip, and birdhouse and farm run timers.

> [!IMPORTANT]
> Advisory only. It reads public data (hiscores, wiki, Grand Exchange prices), never touches the game client,
> and automates nothing. It does not use the WikiSync/RuneLite plugin API. Not affiliated with Jagex.

## What it does

| Tab | Contents |
| --- | --- |
| XP | Training methods per skill with XP/hr at the account's level, the time to the next level (or a target level) from the account's current XP, requirements and wiki links. Default skills: Slayer, Fishing, Woodcutting, Mining, Agility, Farming, Ranged, Magic. |
| GP | Money making guides with GP/hr, category, intensity, the kills/hr or trips/hr the figure assumes, and the boss strategy page. |
| Gear | A best-in-slot table per style (best item the account can use, the closest upgrade and how many levels it is short), then the full melee, ranged and magic ladders per slot. Usability is decided by skill levels only; quests and diaries appear as small notes. |
| Runs | Birdhouse and farm run timers with a "Ready at" time, optional browser notifications while a tab is open. |

Every method column can be sorted (click a header; click again to reverse), and the XP and GP tabs open with the key
numbers for the account: how many methods it qualifies for, the best rate, and the quickest next level or best
low-intensity money maker.

Behaviour that matters:

- **No sign-in.** Type an RSN. Recent lookups are kept in the browser.
- **Qualified means skills.** Only skill levels gate a method. Quests, diaries, items and "other" are shown as notes
  you can tick off per account (stored in the browser).
- **Filters grey out, they do not hide**, unless you pick Hide. Filters: qualified only, "within the last N levels"
  (hides methods you have outgrown), minimum rate, skill or category. Search always hides non-matches and is scoped to the open tab.
- **Export** the visible table as CSV.

## Architecture

```mermaid
flowchart LR
  subgraph CI["GitHub Actions (weekly + daily + manual)"]
    build["tools/build_catalog.py"] -->|wiki API| catalog["data/catalog.json"]
    audit["gear audit"] -->|wiki API| gear["data/gear.json"]
    curated["patches (curated)"] --> patches["data/patches.json"]
  end
  catalog --> pages["GitHub Pages"]
  gear --> pages
  patches --> pages
  pages --> app["Browser app (on every open)"]
  app -->|"?player=NAME"| proxy["Cloudflare Worker proxy"]
  proxy --> hiscores["OSRS hiscores (live levels)"]
```

The browser never calls the wiki directly; only CI does.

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

### Hiscores access (a proxy is required)

> [!WARNING]
> Without a deployed proxy and `hiscoresProxyUrl` set in `js/config.js`, every lookup on the live site fails.

The probe run on 2026-12-04 showed that `https://secure.runescape.com/m=hiscore_oldschool/index_lite.json` answers
without an `Access-Control-Allow-Origin` header, so a browser on GitHub Pages cannot read it directly. (The Grand Exchange
price API and the wiki API do send `*`.) Account lookups therefore go through a small proxy that you host:

1. Add two repository secrets: `CLOUDFLARE_API_TOKEN` (Cloudflare API token from the "Edit Cloudflare Workers"
   template) and `CLOUDFLARE_ACCOUNT_ID`.
2. Actions > **Deploy hiscores proxy** > Run workflow. It deploys `proxy/cloudflare-worker.js` with the settings in
   `proxy/wrangler.toml` (`ALLOWED_ORIGIN=https://ejub-has.github.io`) and prints the worker URL in the run summary.
   Deploying by hand from the Cloudflare dashboard works too; set the `ALLOWED_ORIGIN` variable yourself.
3. Put the worker URL in `js/config.js` as `hiscoresProxyUrl` and push.

The deployed worker is `https://osrs-hiscores-proxy.ejub983.workers.dev` (first deployed 2026-12-15). The deploy
workflow ends with a smoke test: a lookup from the Pages origin must return 200 with the CORS header, and any other
origin must get 403. The Cloudflare API token is short-lived; renew the `CLOUDFLARE_API_TOKEN` secret before running
the workflow again. The deployed worker keeps running when the token expires.

To try a worker before committing it, open the app and paste the URL under **Connection** in the account panel;
it is saved in that browser only and wins over `js/config.js` until you press Reset.

The worker accepts only `GET ?player=NAME` from that one origin, validates the name, and caches responses for 60 seconds.
With a proxy configured the app asks it first and falls back to the direct request, so it keeps working if the
hiscores ever add CORS headers.

## Develop

```bash
npm test                                   # JavaScript unit tests (Node 20+)
python3 -I -m unittest discover -s . -t . -p "test_*.py"   # parser tests (Python 3.11+, beautifulsoup4)
python3 tests/e2e/run_e2e.py <output-dir>  # browser tests and screenshots (Playwright + Chrome)
python -m http.server 8080                 # serve the site locally
python -m tools.build_catalog --mode gp    # rebuild data from the wiki (needs network)
```

Layout: `js/` pure logic modules (`levels`, `hiscores`, `requirements`, `model`, `gear`, `timers`, `exporter`) plus
`app.js` for the UI; `tools/` the catalog builder and parsers; `data/` published JSON; `tests/` unit and
browser tests (`tests/e2e/run_e2e.py` needs Playwright).

## Known limits

- The parsers were checked against real pages captured on 2026-12-04: the Money making guide index (502 guides), one
  method page, the Fishing, Woodcutting, Mining, Agility, Ranged and Magic training pages and three item pages
  (`tools/tests/real/` holds trimmed copies). Other method pages share the same template but have not each been seen;
  a refresh that cannot parse a page logs a warning and the build report lists it.
- XP/hr comes from the wiki's training pages, whose tables vary. Each method keeps the column that belongs to the page's
  skill, and one entry per XP/h group (for example AFK and 3-tick). Sub-variants such as harpoon tiers are collapsed to the
  first column. Methods with no table are read from prose ("around 40,000 experience per hour"); those carry `rate_source: "prose"`.
- Slayer methods come from the Duradel task summary table on the Slayer training page (one row per task, with
  per-style rates such as Magic or Venator bow). Woodcutting log types without a "Levels" section come from the
  "Experience rates/profit at level 99" table and are labelled "at level 99". Farming has no per-hour rates (its
  experience is per run), so it yields few or no XP methods; the Runs tab covers farm runs.
- Prose rates that are worked examples ("For example, if a run took 5 minutes ...") are ignored.
- Time to level assumes the listed rate stays constant from your current XP, which understates progress for
  methods whose rate rises with level.
- Skill requirements on money making guides follow the wiki's wording: a skill group marked "recommended", or qualified
  by "for <thing>", is shown as recommended and does not block qualification.
- Gear requirements were curated by hand and are checked against item pages by the `full` and `gear` modes;
  `reqs_source` records whether an item is `curated` or `wiki-confirmed`. The audit only reports differences
  (`data/gear-audit.json`); it never overwrites the curated ladder. Items with no curated level whose lead states
  none are listed under `no_requirement_stated`; `unparsed` lists only curated levels the lead did not confirm.
- GP/hr is the wiki's published figure for the day of the snapshot, not a live price calculation.
- Timers and ticked quests live in the browser's local storage, so they do not sync between devices.
- Sailing is the 24th skill in the live hiscores JSON (after Construction), as the probe confirmed.

## Licence

Code: MIT (`LICENSE`). Data in `data/`: derived from the Old School RuneScape Wiki, CC BY-NC-SA 3.0 (`data/LICENSE.md`).

# Live Channels catalog

The channel catalog for the live-TV multi-screen app (iPhone, iPad, Mac, Vision Pro). The app plays
only broadcasters' **official live streams**: on YouTube through YouTube's official IFrame embed, and, for
some channels, on Dailymotion through Dailymotion's player.

The catalog is served from `docs/` at **https://getskywall.app/channels/**. A Vercel rewrite points
that path to `raw.githubusercontent.com/simpleproducts/live-channels/main/docs/`, so anything
committed to `main` is live within the cache window (`vercel.json`: 5 minutes, CORS `*` on JSON):

- `https://getskywall.app/channels/index.json`: the list of countries, plus the featured walls
- `https://getskywall.app/channels/countries/<CC>.json`: one file per country

## Countries

57 countries, 1080 published channels (channel counts as of the last build): AE United Arab Emirates (10), AL Albania (4), AR Argentina (68), AU Australia (5), AZ Azerbaijan (4), BD Bangladesh (23), BR Brazil (73), CA Canada (15), CH Switzerland (3), CL Chile (24), CN People's Republic of China (9), CO Colombia (30), DE Germany (16), EG Egypt (12), ES Spain (32), FR France (29), GB United Kingdom (27), GR Greece (4), HK Hong Kong (8), ID Indonesia (13), IL Israel (11), IN India (43), IT Italy (15), JP Japan (36), KE Kenya (11), KR South Korea (51), KZ Kazakhstan (4), MA Morocco (6), MX Mexico (33), MY Malaysia (10), NG Nigeria (11), NI Nicaragua (4), NL Kingdom of the Netherlands (6), PE Peru (19), PH Philippines (26), PK Pakistan (13), PL Poland (16), PT Portugal (8), PY Paraguay (10), QA Qatar (7), RO Romania (10), RU Russia (7), SA Saudi Arabia (8), SE Sweden (1), SG Singapore (3), SY Syria (4), TH Thailand (20), TR Turkey (47), TW Taiwan (28), TZ Tanzania (3), UA Ukraine (31), US United States (120), UY Uruguay (13), VA Vatican City (1), VE Venezuela (8), VN Vietnam (17), ZA South Africa (10).

## Layout

```
sources/<CC>.json          hand-edited source of truth, one file per country (ISO 3166-1 alpha-2)
sources/walls.json         featured / event walls (curated multi-country tile sets), published in index.json
scripts/build.py           sources/ -> docs/ (live pinning, Wikidata enrichment, validation)
scripts/refresh_live.py    refreshes pinned live video ids with the YouTube Data API (YT_API_KEY)
scripts/live.py            key-less live detection (scrapes /channel/<UC>/live), used by build.py
scripts/dailymotion.py     key-less Dailymotion live check, used by build.py and refresh_live.py
scripts/common.py          shared helpers (stable source-file formatting)
.github/workflows/build.yml  on push to main and every hour: refresh, build, commit docs/ if changed
docs/                      published output (do not edit by hand), served at https://getskywall.app/channels/
docs/live.json             what is live right now and since when (a few KB), for pages that need only that
```

## How the pipeline works

1. **Live pinning.** Many broadcasters block `embed/live_stream?channel=UC…` (YouTube error 150),
   but embedding the current live *video id* works. So every channel carries the id of its live
   broadcast in `youtubeVideoId`:
   - **With `YT_API_KEY`** (repo secret): `refresh_live.py` batches `videos.list` on all pinned ids
     (50 per call, 1 quota unit). For pins that ended, it reads each channel's RSS feed (free) and
     checks the recent ids with `videos.list`. Then it reads the channel's live-streams playlist
     (`UULV…`, `playlistItems.list`, 1 unit) for up to `LIVE_PLAYLIST_CAP` channels a run (default
     100), which finds a 24/7 stream that restarted under a new id. Only then does it call
     `search.list` (100 units), capped at `SEARCH_CAP` (default 2) per run. Channels whose stream just
     ended go first, then channels on an event wall from 3 days before its start, then an hourly
     rotation of the rest. Finished video ids are remembered in `.cache/` and not checked again. 24
     runs a day stay under the 10k daily quota, and a run that can't check the pinned ids changes
     nothing. The workflow then runs `build.py --no-scrape`.
   - **Without a key**: `build.py` fetches `https://www.youtube.com/channel/<UC>/live` for every
     channel. The channel counts as live now only when all of these hold:
     - the canonical URL is `watch?v=<id>`
     - `playabilityStatus.status == "OK"` (an upcoming scheduled event shows `LIVE_STREAM_OFFLINE`)
     - `videoDetails` has `"isLive":true`
     - the page has `"playableInEmbed":true`
     If `/live` shows something else, the previously pinned id is re-checked on its own watch page.
   - Before giving up on a channel, the 3 newest RSS feed entries are checked too, because `/live`
     sometimes shows an upcoming event while another broadcast is live.
   - In the API path, only `liveBroadcastContent == "live"` counts, never `"upcoming"`.
   - Every channel gets a managed `"live": true|false`, plus `"liveSince"` when the start time is known.
   - Offline or upcoming channels keep their previous id but are marked `"live": false`. The app
     falls back to `live_stream?channel=`.
   - **defaultTiles** in docs/ are recomputed on every build. They hold up to 9 channels that were
     live at the last check, ordered news first (a channel marked `blockedAtHome` last), then 24/7 streams (live for 20h or more), then the
     source's `defaultTiles` (a preference order only), then source order. When nothing in a country
     was live at the last check (night there, or broadcasters that only stream events), the list falls
     back to the source's `defaultTiles`, then its news channels, so it is never empty.
   - When a live video is not embeddable, the channel gets `"embeddable": false` and is **left out
     of docs/** until a later run finds an embeddable broadcast and sets it back to `true`.
   Pinned ids are written back into `sources/` (the build copies them), so they appear in git history.
   - **Dailymotion.** A channel with a `dailymotionId` (a Dailymotion live video id) is checked on every
     run, by `refresh_live.py` and by `build.py`'s full build (not with `--no-scrape`), through the key-less
     legacy API: `GET https://api.dailymotion.com/video/<id>?fields=onair,mode,access_error` with
     `Referer: https://getskywall.app/`. It is live when `mode == "live"`, `onair` is true and
     `access_error` is null; that goes into `"dailymotionLive"`. `access_error.code` DM003 means off air;
     DM016 (embedding refused) and DM007 (geo-blocked) count like a YouTube video that can't be embedded;
     DM001, DM002, DM005 and an HTTP 404 mean the video is gone (the log asks for a new id). A failed request
     keeps the previous value. Dailymotion caches answers for about 15 minutes. No quota is used.
   - A **Dailymotion-only** channel (no `youtubeChannelId`) is skipped by every YouTube step. Its
     `embeddable` is Dailymotion's: `false` (refused, geo-blocked or gone) leaves it out of docs/ until a
     live check sets it back to `true`. Its published `live` is `dailymotionLive`. It is never picked for
     defaultTiles, and it can't be a wall tile or a source `defaultTiles` entry: older apps play only YouTube.
   - A channel with **both** ids keeps YouTube's `live`, `embeddable` and defaultTiles eligibility, exactly
     as before; `dailymotionLive` is extra.
   - **The Player.** Dailymotion refuses embeds without a Player id. `sources/players.json` names the one apps
     play through (`"dailymotion"`); every build checks that Dailymotion still serves its configuration
     (`geo.dailymotion.com/libs/player/<id>.js` holds `"autostart_mode"`) and publishes it in `docs/index.json`
     as `"dailymotionPlayer"`, or `""` when it doesn't (apps then play no Dailymotion stream). Unreachable:
     the previous value. Change it there to move every app to another Player without an app update.
2. **Enrichment.** `build.py` matches every YouTube channel id to Wikidata through property
   **P2397** (SPARQL, batched `VALUES`). A `"wikidata": "Q…"` in the source overrides the match, and
   `"wikidata": null` disables it (for example when Wikidata attaches the YouTube id to the parent
   company). A Dailymotion-only channel is enriched only through an explicit `"wikidata"`. For matched
   items it pulls:
   - labels and descriptions in the 33 app locales, with the first sentence of the Wikipedia
     summary when an article exists but Wikidata has no description
     (Chinese goes through Chinese Wikipedia's own converter, so zh-Hans and zh-Hant each keep to their script;
     the space Wikipedia leaves where it cut a bracket goes too)
   - Wikipedia sitelinks
   - the logo, P154 (always a Wikimedia Commons file, published as a
     `Special:FilePath/…?width=256` PNG thumbnail)
   - the website, P856
   - the language, P407/P364 mapped to ISO 639-1
   - the city, P159/P131, climbed to the nearest populated place and labeled in the country's main language
   Responses are cached in `.cache/` (or `$BUILD_CACHE`) for 7 days (`$CACHE_TTL_DAYS`). If
   Wikidata is unreachable, the previously published enrichment is kept.
3. **Validation.** The build fails (exit 1) on:
   - a duplicate id
   - an unknown category
   - a `youtubeChannelId` that doesn't match `^UC[\w-]{22}$` (it may be left out only when the channel has
     a `dailymotionId`)
   - a `dailymotionId` that doesn't match `^x[a-z0-9]{4,10}$`, or that another channel already uses
   - a malformed `youtubeVideoId` or QID
   - a `defaultTiles` entry that isn't a channel id, or is a Dailymotion-only channel
   - a malformed wall in `sources/walls.json` (see below), or a wall tile that isn't a catalog channel id
     or is a Dailymotion-only channel
4. **Output.** Output is deterministic: source order, `ensure_ascii=False`, `indent=1`. A
   country's `version` (`yyyymmddHH`, UTC) only changes when its published content changes.
   `index.json.updated` only changes when a country changes.

## Commands

```sh
python3 -I scripts/build.py                 # scrape live ids + enrich + write docs/
python3 -I scripts/build.py --check         # validate sources only
python3 -I scripts/build.py --no-scrape     # build without touching live ids
python3 -I scripts/build.py --offline       # no network at all (cache + previous docs)
YT_API_KEY=... python3 -I scripts/refresh_live.py   # refresh live ids via the Data API, then:
python3 -I scripts/build.py --no-scrape
python3 -I scripts/dailymotion.py           # refresh only dailymotionLive in sources/
```

Python 3.9+ standard library only.

## Source schema (`sources/<CC>.json`)

One channel per line keeps diffs readable. The scripts rewrite the files in this format.

```json
{
 "code": "AR",
 "languages": ["es"],
 "defaultTiles": ["tn", "c5n", "lnmas", "a24", "canal26", "cronica", "tvpublica", "telefe", "eltrece"],
 "channels": [
  {"id": "tn", "name": "TN", "category": "news", "youtubeChannelId": "UCj6PcyLvpnIRT_2W_mwa9Aw"},
  {"id": "lnmas", "name": "LN+", "category": "news", "youtubeChannelId": "UCba3hpU7EFBSk817y9qZkiA", "youtubeVideoId": "FEWZjXJ7M0c", "embeddable": true, "wikidata": "Q27478538"}
 ]
}
```

| field | required | notes |
|---|---|---|
| `code` | yes | ISO 3166-1 alpha-2, uppercase, same as the file name |
| `languages` | no | country default languages (ISO 639-1, or 639-3 when a language has none, e.g. `luo`); default `["en"]` |
| `defaultTiles` | no | preference order for the published defaultTiles (only live channels are used) |
| `id` | yes | `[A-Za-z0-9_-]+`, unique within the country; published as `<cc>.<id>` |
| `name` | yes | display name |
| `category` | yes | one of `news, broadcast, economy, regional, government, sports, kids, streaming, radio, music, religious, culture, entertainment, cameras, other` |
| `youtubeChannelId` | yes, unless `dailymotionId` | the broadcaster's **official** channel (`UC` + 22 chars) |
| `youtubeVideoId` | managed | current or last live video id, maintained by the scripts |
| `embeddable` | managed | `false` hides the channel from docs/ (Dailymotion's on a Dailymotion-only channel) |
| `live`, `liveSince` | managed | live on YouTube at the last check (status OK and embeddable), and since when |
| `dailymotionId` | no | the broadcaster's **official** Dailymotion live video id (`^x[a-z0-9]{4,10}$`), unique in the catalog |
| `dailymotionLive` | managed | live on Dailymotion at the last check (live, on air, no access error) |
| `languages` (channel) | no | overrides Wikidata/country languages (for example DW Español → `["es"]`) |
| `blockedAtHome` | no | `true`: YouTube doesn't play its live stream in its own country (the watch page's `availableCountries` lacks it). It stays in the list, last in the published defaultTiles: most who open on them are in that country |
| `wikidata` | no | QID override; `null` disables the P2397 match |

## Published schema (`docs/countries/<CC>.json`)

```json
{ "schema": 2, "code": "AR", "version": 2026101214, "defaultTiles": ["ar.tn", "..."],
  "channels": [ {
    "id": "ar.tn", "name": "TN", "category": "news", "languages": ["es"],
    "youtubeChannelId": "UC..." | null, "youtubeVideoId": "abc123def45" | null, "embeddable": true | null, "live": true,
    "dailymotionId": "x3b68jn", "dailymotionLive": true,
    "wikidata": "Q..." | null,
    "description": { "en": "...", "es": "..." },
    "wikipedia": { "en": "https://en.wikipedia.org/wiki/...", "zh-Hans": "https://zh.wikipedia.org/zh-hans/..." },
    "logo": "https://commons.wikimedia.org/wiki/Special:FilePath/X.svg?width=256" | null,
    "website": "https://..." | null,
    "city": "Córdoba" | null
  } ] }
```

`dailymotionId` and `dailymotionLive` are there only for channels that have a `dailymotionId`.
`youtubeChannelId` is `null` on a Dailymotion-only channel, and its `live` is `dailymotionLive`. On a
channel with both, `live` is YouTube's (older apps read only `live` and play only YouTube).

The `description` and `wikipedia` maps only contain the locales that exist. Locales: en, es,
zh-Hans, ja, fr, pt-BR, ko, it, ru, zh-Hant, ar, tr, nl, pl, sv, id, de, ms, vi, th, cs, hi, he, el,
ro, hu, uk, da, fi, nb, ca, sk, hr.

`docs/index.json`:

```json
{ "schema": 2, "updated": "2026-10-12T14:22:02Z",
  "countries": [ { "code": "AR", "flag": "🇦🇷", "name": { "en": "Argentina", "...": "..." },
                   "languages": ["es"], "channelCount": 59, "version": 2026101214, "file": "countries/AR.json" } ],
  "walls": [ { "id": "world-english", "title": { "en": "World news in English", "...": "..." },
               "tiles": ["qa.aje", "de.dwnews", "..."], "featured": true } ] }
```

## Featured walls (`sources/walls.json`)

Curated walls that mix channels from several countries ("World news in English", an election night…).
The app offers them next to the country lists. Source format:

```json
{ "walls": [ {
  "id": "us-midterms-2026",
  "title": { "en": "US midterm election night 2026", "es": "...", "...": "all 33 app locales" },
  "tiles": ["us.abcnews", "us.cbsnews", "us.nbcnews"],
  "countries": ["US"],
  "start": "2026-11-03T22:00:00Z",
  "end": "2026-11-05T06:00:00Z",
  "featured": true
} ] }
```

| field | required | notes |
|---|---|---|
| `id` | yes | `[a-z0-9-]+`, unique |
| `title` | yes | one string for each of the 33 locales: en, es, zh-Hans, ja, fr, pt-BR, ko, it, ru, zh-Hant, ar, tr, nl, pl, sv, id, de, ms, vi, th, cs, hi, he, el, ro, hu, uk, da, fi, nb, ca, sk, hr |
| `tiles` | yes | 1-9 global channel ids (`<cc>.<id>`) in display order; each must exist in the catalog and have a `youtubeChannelId` |
| `countries` | no | ISO codes where the wall is offered; omitted or `[]` means everywhere |
| `start`, `end` | no | ISO 8601 UTC (`Z`); the app shows the wall in that window |
| `featured` | no | `true` to highlight it; default `false` |

On every build, tiles whose channel is not published are dropped, keeping the order. Once a wall has
started (or when it has no `start`), tiles whose channel is not live are dropped too. A wall still to come
keeps every published tile: many channels only go live for the event, and the app needs the wall ahead of
time for its event alert and for links that open it (`skywall://wall/<id>`, used by In-App Events). The app
lists a wall only between `start` and `end`. A wall that ends up with fewer than 2 tiles, or whose `end` is
in the past, is left out. The result
goes into `docs/index.json` as a top-level `"walls"` array with the same fields (`countries` only
when non-empty). The `schema` number stays 2: `walls` is a new optional key.

## Adding a channel

1. Find the broadcaster's **official** channel. Use the verified badge and the link from the
   broadcaster's own website. Never add re-uploaders, restreams or paid services.
2. Get the `UC…` id from the channel page (View source → `"externalId"`, or the canonical URL).
3. Check that it actually goes live: `https://www.youtube.com/channel/<UC>/live` should be a
   `watch?v=` page with `"isLive":true` and `"playableInEmbed":true`, or the channel's "Live" tab
   should show regular recent streams. Skip channels that are never live.
4. Add one line to `sources/<CC>.json`, keeping news first, then broadcast, economy, regional,
   government, sports, radio and the rest. Optionally add it to `defaultTiles`.
5. Run `python3 -I scripts/build.py`, check the channel in `docs/countries/<CC>.json`, and commit.
   If Wikidata matched the wrong item, set `"wikidata"` to the right QID or to `null`.

A channel that streams on Dailymotion gets a `dailymotionId`: the id of its official, permanent live video
(`dailymotion.com/video/x…`, live and embeddable at the check above). Without a YouTube channel, leave
`youtubeChannelId` out, and set `"wikidata"` by hand when a clear match exists (Wikidata isn't matched any
other way). Logos come only from Wikidata, never from the Dailymotion avatar.

**Live cameras** (`cameras`, category added for animals on 2026-12-24): only the channel of whoever runs the cams (an
aquarium, a sanctuary, explore.org, a bird lab), live day and night, embedding allowed. A channel with several streams
shows the pinned `youtubeVideoId`: pick the stream by hand, it stays while it is live. They are never in a country's
published defaultTiles unless the source's `defaultTiles` names them. Ready-made walls: `animal-cams` and `cat-tv`.

## Pruning

Channels with no live broadcast in the last 30 days are removed by hand. Check the /streams tab
("Streamed N days ago") or the RSS feed plus the watch pages. Event-based channels (parliaments, and
broadcasters that stream daily shows) stay as long as they streamed within 30 days.

## Adding a country

1. Create `sources/<CC>.json` with `code`, `languages`, `defaultTiles` and `channels`.
2. Run the build. The country name (33 locales) comes from Wikidata (P297 lookup), and the flag is
   derived from the code. The country appears in `index.json` automatically.

## GitHub setup

- Optional secret `YT_API_KEY`: a YouTube Data API v3 key. Without it, the workflow uses the
  key-less scrape.
- The workflow needs `contents: write` (already declared) to commit `docs/` and `sources/`.

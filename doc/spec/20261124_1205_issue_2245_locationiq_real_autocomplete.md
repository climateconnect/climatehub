# Location search: switch to the real LocationIQ Autocomplete API

**Status**: IMPLEMENTED (pending review and staging QA)
**Type**: Full-stack, behavior change behind a feature toggle
**Date created**: 2026-11-24
**Issue**: #2245 (also supersedes #1869 "Villages near Kassel not found" and #1493 "Location search aggregates distant locations")
**Branch**: `location_search_autocomplete`
**Related**:
- LocationIQ autocomplete migration ([20260623_1000_locationiq_autocomplete_migration.md](./20260623_1000_locationiq_autocomplete_migration.md)): backend proxy and Nominatim fallback
- Rate-limited queue design (`20260720_1400_locationiq_rate_limited_queue_design.md`): Redis sentinel, Celery `lookup` queue, 202 polling
- Feature toggle and result caching (`20260804_1202_locationiq_feature_toggle_and_result_caching.md`)
- Event calendar location filter ([20261116_1005_event_calendar_location_filter.md](./20261116_1005_event_calendar_location_filter.md)): uses `LocationSearchBar` in the location filter

---

## Problem Statement

The location input (`LocationSearchBar`) gives poor suggestions:

1. It shows entries that don't contain the search term, and users can't tell why they appear.
2. It doesn't find places by prefix. For example, `Pots` doesn't suggest Potsdam.
3. Places with the same name (for example, Herbolzheim) can't be told apart, because only a short name is shown and district and state are missing.
4. Small villages are missing (#1869), and distant places with the same name get merged (#1493).

### Root cause (verified in code)

Our "autocomplete" isn't an autocomplete. Both code paths call a **forward-geocoding search** endpoint:

| Path | Selected by | Upstream call |
|---|---|---|
| Toggle `LOCATIONIQ_AUTOCOMPLETE` **on** | Backend proxy `GET /api/location_autocomplete/` | `LOCATIONIQ_AUTOCOMPLETE_URL = "https://us1.locationiq.com/v1/search"` (`settings.py:466`). The setting is named autocomplete, but it calls `/search`. Fallback: Nominatim `/search` |
| Toggle **off** | Browser calls the API directly | `https://nominatim.openstreetmap.org/search` |

The frontend then filters the raw `/search` results heavily (`LocationSearchBar.tsx`, `processResponseData`):

- It drops results below an `importance` threshold (0.25 / 0.5). This is why villages disappear (#1869) and why prefixes don't match: a `/search` match on a partial word has low importance.
- It drops whole OSM classes (`amenity`, `leisure`, `shop`, `tourism`, `highway`, …) unless `enableExactLocation` is set.
- If filtering leaves nothing, it falls back to `rawData.slice(0, 2)`. This shows the "unrelated" results from problem 1.
- It de-duplicates by `simple_name` (`getOptionsWithoutRedundancies`). This merges different places that share a name (#1493).
- **Selection is keyed by display string.** The MUI `options` are `simple_name` strings, and `handleChange` resolves the selected entry with `options.filter(o => o.simple_name === value)[0]`. Two different "Herbolzheim" entries collapse into one, and the user always gets the first. This is a correctness bug, not only a display problem.

LocationIQ offers a real typeahead endpoint, `GET https://api.locationiq.com/v1/autocomplete`. It matches by prefix, supports type filtering (`tag`), area restriction (`viewbox` + `bounded`), de-duplication (`dedupe`), and returns a ready-made two-part label (`display_place` + `display_address`). With it, the client-side filtering above is unnecessary and should be removed.

---

## Goals / Non-goals

**Goals**
- Suggestions match what the user typed by prefix. The most likely match ranks first.
- Each suggestion shows enough context (district, state, country) to tell same-named places apart, and selecting one selects *that* place.
- Results include places where people live or gather: countries, regions, cities, towns, villages, suburbs, addresses/streets, and amenities (cafés, schools, town halls, market squares, parks, community centres, …). Results exclude natural and infrastructure features (rivers, mountains, railways, power lines, …).
- In a **location hub's filters**, suggestions are restricted to the hub's area. When creating or editing content from inside a location hub, any location is allowed, and the user is told if it's outside the hub.
- Suggestions use the page language (`de` / `en`).
- Unit tests cover the use cases.

**Non-goals**
- Changing how a selected location is **stored** (the `Location` model, geometry fetch on first save). Changed later after all for names: the picked name is stored as the creator's `LocationTranslation`, and venues get `venue_name_translation` (§1.1, decided 2026-12-14/15).
- Changing the radius/browse filtering backend (`get_location_with_range`). Exception, added 2026-12-15: a relation whose row has no outline is filtered by its outline (see the Log).
- Fixing the known `(lat, lon)` axis order in `Location.centre_point`. This is tracked separately, but see the note under [Hub area restriction](#3-hub-area-restriction).
- Changing the proxy's queue, cache, and rate-limit design. Only the cache key changes.

---

## User Stories

- As a user typing `Pots`, I want to see Potsdam among the first suggestions.
- As a user searching `Herbolzheim`, I want to see each Herbolzheim with its district and state, and get exactly the one I click.
- As a user, I never want to see a suggestion that has nothing to do with what I typed.
- As a user creating an event, I want to find a specific café, school, park, or market square (for example "Marktplatz Freiburg"), or a street address.
- As a user, I don't want rivers, mountains, or railway lines in my suggestions.
- As a user filtering inside a location hub (for example `/hubs/erlangen/browse`), I want suggestions only from that hub's area.
- As a user creating or editing a project, event or organization from inside a location hub, I want to choose any location, and to be told when it's outside the hub, because then it won't be shown on the hub's page.
- As a German-speaking user on `/de/...`, I want place names in German (for example "München", not "Munich").

---

## Requirements

### 1. Upstream call: LocationIQ `/v1/autocomplete`

The backend provider (`location/providers.py::_try_locationiq`) calls `https://api.locationiq.com/v1/autocomplete` instead of `/v1/search` (anycast host, as LocationIQ recommends). It sends these parameters:

| Param | Value | Why |
|---|---|---|
| `key` | `LOCATIONIQ_API_KEY` | unchanged |
| `q` | user input (min 3 chars, max 200) | unchanged guard. 200 is LocationIQ's maximum |
| `limit` | `10` | LocationIQ default (allowed 1–20). See [Decisions §2](#decisions) |
| `dedupe` | `1` | Merge duplicate records for the same real-world place. Note: LocationIQ applies `limit` *before* dedupe, so fewer than 10 results can come back |
| `accept-language` | `de` or `en` | The autocomplete endpoint accepts **a single 2-letter code** only. See §4 |
| `tag` | exclusion list, see §2 | Drop natural features and line infrastructure |
| `normalizecity` | `1` (decided, see §1.1) | Fills `address.city` when it's missing |
| `viewbox` + `bounded=1` | hub bounding box (only on location hubs) | §3 |
| `countrycodes` | passed through if given | kept for compatibility (see §3, Perth) |

Parameters that `/search` used but `/autocomplete` doesn't support are **removed**: `format`, `addressdetails`, `polygon_geojson`, `polygon_threshold`. Autocomplete always returns `address`. It never returns geometry or `importance` (see §5).

#### 1.1 `normalizecity` and what we store today

**What the parameter does** (LocationIQ docs): *"For responses with no `city` value in the address section, the next available element in this order — `city_district`, `locality`, `town`, `borough`, `municipality`, `village`, `hamlet`, `quarter`, `neighbourhood` — will be normalized to city."* It only applies when `city` is missing. If a result already has a `city`, nothing changes.

**What lands in the DB today.** The frontend builds the location in `parseLocation` (`public/lib/locationOperations.ts`) and the backend stores those fields as they are (`location/utility.py::get_location`). `Location.city` isn't strictly a city:

| Location kind | Builder | `Location.city` = first non-empty of |
|---|---|---|
| Area (city, village, district, region) | `getDisplayLocationFromLocation` | `hamlet, village, town, city_district, suburb, borough, subdivision, neighbourhood, place, city, district, municipality, county, state_district, province, administrative, state (+" (state)"), region` (most specific settlement first) |
| Exact place (amenity, address, …) | `getDisplayLocationFromExactLocation` | `city, place, boundary, town, village, municipality, county, state_district, province, administrative, state, region` (the settlement the place is *in*) |

`Location.name` (the visible short name, for example "Herbolzheim, Emmendingen, Germany") is built from the same keys. `LocationTranslation.city_translation` doesn't come from autocomplete at all. A Celery task (`location/tasks.py::fetch_and_create_location_translations`) re-fetches the address per language through `/lookup` and uses `city or town or village`.

**Why it matters with autocomplete.** The `/autocomplete` `address` object has fewer keys than `/search`. The documented keys are `name, house_number, road, neighbourhood, suburb, city, county, state, postcode, country, country_code`. There is no `village`, `hamlet`, `town` or `municipality`. For a village result, the village name is likely only in `address.name`:

| Example: village "Fuldabrück" | `address` (expected) | `Location.city` / `name` today's builder would produce |
|---|---|---|
| `normalizecity=0` | `{name: "Fuldabrück", county: "Landkreis Kassel", state: "Hessen", country: …}` | first match is `county` → **"Landkreis Kassel"**: wrong |
| `normalizecity=1` | `{name: …, city: "Fuldabrück", county: …}` | `city` → **"Fuldabrück"**: same as what we store for villages today |

For a café in a village, `normalizecity=1` likewise gives `city` = the village, so the exact-place name becomes "Café X, Fuldabrück, Germany". Today it would also be the village.

**Resolved (2026-11-30):** autocomplete areas are now named by their own builder, `getDisplayLocationFromAutocompleteArea`: "<chosen place>, <next larger unit>, <country>", for example "Erlangen, Bayern, Deutschland" or "Fuldabrück, Landkreis Kassel, Deutschland". It was needed because `/autocomplete` puts a place's own name only in `address.name` (Erlangen comes as `{name, state, country}`), so the legacy builder showed "Bayern (state), Deutschland" after picking Erlangen. The original finding is kept below for reference.

~~**Finding from implementation (input for Open Question 5):**~~ with `normalizecity=1` the *area* name loses its middle part. `getDisplayLocationFromLocation` picks the middle part from `town`/`city`/`county`/`state` in that order, and once the village sits in `city` that is the village itself, which is dropped as a duplicate. So "Fuldabrück" is stored as "Fuldabrück, Germany" rather than "Fuldabrück, Landkreis Kassel, Germany", and two Herbolzheims would both be stored as "Herbolzheim, Germany". Selection is still unambiguous (two-line options, object-keyed), but the stored and displayed name of the entity is less specific. To be decided with the name-quality check.

**Districts (decided 2026-12-14).** A place inside a city or town of another name (`address.city`/`town` differs from the place) is named "district, city, state, country", e.g. "Junkersdorf, Köln, Nordrhein-Westfalen, Deutschland". The state is left out when it equals the city (Berlin) or is already the last part (UK). Everything else keeps three parts. `Location.city` stays the district.

**Translated names follow the same rule (decided 2026-12-14).** What users see on detail pages, cards and lists is `LocationTranslation.name_translation`, built after saving by the backend builder `format_location_name` (translation task, from Nominatim `/lookup`), not the frontend name. While `LOCATIONIQ_REAL_AUTOCOMPLETE` is on, its middle part also skips a value that repeats the place and takes the next larger unit, so a town is shown as "Germersheim, Landkreis Germersheim, Deutschland" there too (before: "Germersheim, Deutschland"). It also uses the district format above, and picks the neighbourhood (`suburb`) before the borough (`city_district`) and the town: "Junkersdorf, Köln, Nordrhein-Westfalen, Deutschland" (before: "Lindenthal, Köln, Deutschland"). Where LocationIQ and Nominatim disagree about the town a village belongs to, the two names can still differ (e.g. Junkersdorf near Königsberg in Bayern: Nominatim has no town for it). Toggle off: unchanged (AC-25). Existing locations are brought in line once with `manage.py rebuild_location_names` (see below).

**Existing locations: `manage.py rebuild_location_names` (run once, right after switching the toggle on in an environment).** Rebuilds every location's `LocationTranslation` rows (name, city, state, country per language, created if missing) from a fresh Nominatim `/lookup`, exactly like the translation task does for a new location, and rebuilds `Location.name` **in the language it already has**. `Location.name` stays in the creator's language: it's the fallback where a translation is missing. The language is detected per row from the old name's last part, i.e. the country ("…, Deutschland" → de, "…, Germany" → en) or for the UK the state ("…, Scotland"). If no language matches, or several match with different rebuilt names, `Location.name` is kept and reported. `--name-language <code>` forces one language for all rows instead (default `auto`). Concrete places (`place_name`/`exact_address` set) keep their venue name in `Location.name`; their translations get the venue name in each language (see below). `Location.city/state/country`, geometry, the Global row and rows without an OSM key are not touched; rows Nominatim no longer knows are reported and left as they are. Dry run by default (`--report <csv>` lists every old → new value); `--apply` writes. Refuses while the toggle is off (`--ignore-toggle` overrides). **Run it right after the flip, not later:** it overwrites every translation, including the ones users stored by picking a location since the flip (decided 2026-12-15 to accept and document this; documented in `doc/architecture.md`). Cost: about ceil(locations / 50) × languages Nominatim requests, 1 per second.

**Decision:** always send `normalizecity=1`. It keeps `Location.city`/`name` consistent with existing rows. Our name builders already put the village first, so it doesn't change what "city" means in our data. Checking the resulting name quality against existing rows is tracked separately (Open Questions §5, tested later).

Side effect to accept: `normalizecity` can also fold `city_district`/`quarter`/`neighbourhood` into `city` for results inside unincorporated areas. The builders already prefer `city_district`/`suburb` when present, so this only affects results that have neither.

Rename the setting `LOCATIONIQ_AUTOCOMPLETE_URL` (currently pointing at `/search`) to the real autocomplete URL, and update `doc/environment-variables.md`.

**404 handling stays as is.** `/autocomplete` returns `404 "Unable to geocode"` for zero matches. `_try_locationiq` already maps this to `[]` without falling back.

**Create/edit pages read and write names through the translation table (decided 2026-12-14).**
- **Saving** (signup, edit profile, create/edit project or event, create/edit organization; ideas are deprecated and left out): `get_location(..., language_code=request.LANGUAGE_CODE)` stores what the user picked (the name shown in the search field, plus city, state and country, all in the page language) as the `LocationTranslation` in the page language, in the same transaction as a new `Location`. It is only created if that language has no translation yet; existing translations are never overwritten, so one user's edit can't rename a location for everyone. A new `Location` also stores the picked name in `Location.name`, as the fallback.
- **Translation task:** queued with `transaction.on_commit` once the new `Location` (and the creator's translation) is committed; it fetches only the languages that are still missing. So the creator's language keeps the frontend builder's name, the others come from the backend builder; they differ only in rare cases (e.g. Nominatim names an electoral district or knows no town for a village).
- **Venues** (`place_name`/`exact_address` set, and not an area class `place`/`boundary`/`global`: older village and town rows picked in the legacy project form have `place_name` too and stay areas, so they keep their district part; `is_concrete_place`), decided 2026-12-15: a new column `LocationTranslation.venue_name_translation` (migration `location/0023`) holds the full venue name per language, built like the project page builds it: de "Kassel Hauptbahnhof, Franz-Ulrich-Straße, Kassel, Deutschland", en "…, Kassel, Germany". Where OSM has the venue's own name in that language (Nominatim `/lookup` with `namedetails=1`), it's translated too: "Kölner Dom" → en "Cologne Cathedral, Domkloster 4, Cologne, Germany". Only if the stored `place_name` is one of the object's OSM names; otherwise it's kept. `name_translation` stays the surrounding area ("Mitte, Kassel, …") as before; the existing columns and their admin labels are unchanged. On save, the creator's row gets the picked text as `venue_name_translation` and an empty `name_translation`; the task fills empty fields of an existing row and never overwrites filled ones. `rebuild_location_names` fills `venue_name_translation` for all venues and leaves a venue's filled `name_translation` alone. Every page shows a venue by `venue_name_translation` (decided 2026-12-15: users see on every page, edit pages included, what they saw in the search field before saving; `get_translated_location_name` is venue-aware, `get_translated_area_name` returns the area name), falling back to `place_name` + translated city/country for venues saved before the column existed, so nothing changes at deploy.
- **Reading:** the edit profile and edit project/event pages show the translation in the page language (edit project in the same venue format as the project page), like edit organization already did; `Location.name` only if the translation is missing. The edit pages only send the location back when it was changed, so the displayed text is never saved by accident.

### 2. Result types (tag filter)

Rule of thumb: **keep anything people could live at or gather at.** That includes stations, airports, towers, piers and beaches. Drop mountains and similar terrain, water bodies, vegetation, and *line* infrastructure (tracks, runways, power lines, pipelines). Use an **exclusion** list, so new or unforeseen place types appear by default:

```
tag=!natural:peak,!natural:volcano,!natural:hill,!natural:ridge,!natural:saddle,!natural:mountain_range,
    !natural:valley,!natural:cliff,!natural:rock,!natural:stone,!natural:glacier,
    !natural:water,!natural:bay,!natural:strait,!natural:cape,!natural:spring,
    !natural:wood,!natural:scrub,!natural:wetland,!natural:tree,
    !waterway:*,!power:*,!barrier:*,
    !railway:rail,!railway:light_rail,!railway:narrow_gauge,!railway:abandoned,!railway:disused,!railway:construction,
    !aeroway:runway,!aeroway:taxiway,
    !man_made:pipeline
```
(one comma-separated value, wrapped here for readability)

| Excluded | Examples | Why |
|---|---|---|
| `natural:` peak, volcano, hill, ridge, saddle, mountain_range, valley, cliff, rock, stone, glacier | Zugspitze, Feldberg, Kaiserstuhl ridge, Loreley rock | Mountains and terrain: explicitly not wanted |
| `natural:` water, bay, strait, cape, spring, and `water:*` | Bodensee, Kieler Förde, Rheinquelle | Water bodies, the "lake" counterpart of rivers. `water:*` added after checking live: LocationIQ returns the Bodensee as `water:lake`, not `natural:water` |
| `natural:` wood, scrub, wetland, tree | Schwarzwald forest areas, named single trees | Vegetation, not a place to meet |

**`natural:beach` is kept** (for example "Strandbad Wannsee", "Timmendorfer Strand"). So is any other `natural:*` type that isn't listed above (for example `natural:sand`, `natural:heath`). That's why `natural` is excluded type by type rather than with `natural:*`.
| `waterway:*` | Rhein (`waterway:river`), canals, streams | Explicitly not wanted |
| `power:*`, `barrier:*` | power lines, substations, fences, walls | Never a meeting place |
| `railway:rail` / `light_rail` / `narrow_gauge` / `abandoned` / `disused` / `construction` | the *tracks* of "Rheintalbahn", disused lines | Lines, not places. **Stations stay** (`railway:station`, `railway:halt`, `public_transport:station`) |
| `aeroway:runway` / `taxiway` | runway "07/25" | Lines. **Airports stay** (`aeroway:aerodrome`, `aeroway:terminal`) |
| `man_made:pipeline` | gas pipelines | A line. **Towers and other structures stay** (`man_made:tower` e.g. Berliner Fernsehturm, `man_made:pier`, `man_made:lighthouse`) |

**Explicitly kept**: `place:*` (country, state, city, town, village, suburb, hamlet, square, isolated_dwelling, croft, …), `boundary:administrative` (many cities and districts come back as this class, so it **must not** be excluded), `highway:*` (streets, used for exact addresses), `building:*`, `amenity:*` (cafés, schools, town halls, community centres), `leisure:*` (parks, playgrounds), `tourism:*`, `historic:*`, `office:*`, `shop:*`, `landuse:*`, `railway:station`/`halt`, `aeroway:aerodrome`, `man_made:tower`, `natural:beach` etc.

**`place:isolated_dwelling` and `place:croft` are no longer excluded.** Both are places where people live:
- `place:isolated_dwelling`: the smallest settlement in OSM, one or two households with their own name. Examples: a single farmstead in the Black Forest such as "Vogtsbauernhof", an "Aussiedlerhof" outside a village, an Alpine farm.
- `place:croft`: a small agricultural holding, mostly in the Scottish Highlands and Islands. Examples: the individual crofts around townships on the Isle of Lewis or Skye.

The old code banned them because `/search` returned them as noise for unrelated queries. With prefix-matching autocomplete they only show up when someone types their name.

**Postcodes are not excluded** (a change from today, where `bannedTypes` always drops `type === "postcode"`). Typing `79336` suggests the postcode area, and selecting it stores it like any other area. **Naming (decided 2026-12-14):** a postcode area is named after the district it belongs to (`address.suburb`), else its town (`address.city`, falling back to town/county/state), never the number. In a city it gets the district name format (§1.1), e.g. `50858` → "Junkersdorf, Köln, Nordrhein-Westfalen, Deutschland", `51107` → "Rath/Heumar, Köln, Nordrhein-Westfalen, Deutschland". So searching `76726` shows and stores "Germersheim, Landkreis Germersheim, Deutschland", exactly like searching `Germersheim`, with `city` = "Germersheim". The dropdown still shows LocationIQ's two lines (`76726` / `Germersheim, Landkreis Germersheim, …`). The saved row is still the postcode area's own OSM object (relation 907189, `osm_class_type` `postcode`), not the town's (904763). The geometry comes from `/lookup` on save (§5). In the browse and event filters it works with the radius like a city does.

> **Verify during implementation:** run each excluded type against staging with a handful of real queries ("Rhein", "Zugspitze", "Bodensee", "Wannsee" (the beach must appear), "Kassel Hbf", "Flughafen Frankfurt", "Fernsehturm", "79336") to confirm the class:type names LocationIQ returns. Check especially whether stations come back as `railway:station` or `public_transport:station`, and whether `/lookup` returns a polygon for postcode areas. If it doesn't, they are saved as points. Also confirm that `!` exclusions on a class wildcard and on specific class:types can be combined in one `tag` value. The list lives in settings (`LOCATIONIQ_AUTOCOMPLETE_EXCLUDED_TAGS`) so it can be tuned without touching the code.

### 3. Hubs and the location search

Where `LocationSearchBar` is used decides how a hub affects it. A new prop, **`locationContext`**, says which kind of usage it is:

| `locationContext` | Used in | Location hub (incl. sub-hubs of one) | Perth hub (incl. its `perth_*` sub-hubs) |
|---|---|---|---|
| `"filter"` | browse filters (`Filters.tsx`), event calendar filter (where shown) | search **restricted** to the hub area (bbox, §3.1) | search restricted to the UK (`countrycodes=gb`, §3.2). **Currently also** to the Perth & Kinross bbox (§3.1), see §3.2 |
| `"entity"` | create/edit **project, event, idea** (`ProjectLocationSearchBar`), create/edit **organization** (`EditAccountPage` via `EnterDetailledOrganizationInfo` / `EditOrganizationRoot`) | search **not** restricted. **Info text** when the chosen location is outside the hub (§3.3) | search restricted to the UK (§3.2). **Info text** when outside Perth & Kinross (§3.3) |
| `"personal"` (default) | signup (`SignupPersonalInfoStep`), edit profile (`EditProfileRoot` via `EditAccountPage`) | not restricted, no info text | not restricted |

Default `"personal"` is the safe choice: an unknown or new usage gets no restriction. `EditAccountPage` is shared by profile and organization pages, so it forwards a `locationContext` prop from its callers instead of hard-coding one.

Hub context comes from `HubContext` (`hubUrl`, `hubData`). Create/edit pages get it from the `?hub=` query parameter, and hub pages from the path.

#### 3.1 Restricted search in hub filters (`locationContext="filter"`)

The frontend sends `hub=<hubUrl>` to the proxy. The backend does the rest:

1. Resolve `Hub` by `url_slug`. If not found, ignore the parameter (no error).
2. Restrict only if the hub is a **location hub** (`hub_type == LOCATION_HUB_TYPE`), or a sub-hub whose **parent** is a location hub (same rule as `apply_hub_filter`). Sector and custom hubs: no restriction.
3. Compute the bounding box of the union of `hub.location.all()` **`multi_polygon`** extents (for a sub-hub without its own location, use the parent's). Send `viewbox=min_lon,min_lat,max_lon,max_lat&bounded=1`.
   - ⚠️ Read the box with the same axis convention the hub polygons are stored in. `Location.centre_point` stores `(lat, lon)` (known bug, out of scope, see `get_location`). Check `get_multipolygon_from_geojson` and use the matching order. A test with a real hub polygon (for example Erlangen) must show that the resulting `viewbox` covers Erlangen, not a point in the Indian Ocean.
   - If no hub location has a polygon, don't restrict (log a warning).
4. Include the bbox in the cache key (see §6).

The box is a rectangle, so places just outside the hub border but inside the box can appear. This is acceptable (see [Decisions §3](#decisions)).

#### 3.2 Perth: UK-wide restriction (`HUB_COUNTRY_RESTRICTIONS = { perth: "gb" }`)

Perth ("Perth & Kinross") **is a location hub** in production (checked 2026-12-08; the original assumption that it isn't was wrong), with sector sub-hubs `perth_nature`, `perth_climatecafe`, `perth_zerowaste`, `perth_transport`, `perth_energy`, `perth_food`. Its lists only show entries located in Perth & Kinross, like any location hub. Its users don't want Perth, Western Australia ranked first. So in the Perth hub **and its sub-hubs**, **filter and entity** searches carry `countrycodes=gb` (whole UK, not just Perth and Kinross). Personal searches (signup, edit profile) don't.
- The frontend map stays in `LocationSearchBar.tsx`. The backend already forwards `countrycodes` to LocationIQ and to the Nominatim fallback, and it's already part of the cache key (`normalize_query`).
- **Sub-hubs inherit the parent's country restriction** (new mode only): the frontend looks up `HUB_COUNTRY_RESTRICTIONS` by the hub's own slug, then by `hubData.parent_hub.url_slug`. The legacy paths (new toggle off) keep matching the exact slug `perth` only.
- The "outside the hub" info text (§3.3) **is shown** in Perth and its sub-hubs, because their lists really only show Perth & Kinross entries. In the sub-hubs it names "Perth & Kinross", not the sub-hub (§3.3).
- **Open (to be decided later):** as a location hub, Perth's *filters* also send `hub`, so they're limited to the Perth & Kinross bbox on top of `countrycodes=gb`. If filters should search the whole UK, don't send `hub` while a country restriction applies.
- If another hub ever needs a country restriction, move this to a hub setting (see [Open Questions §2](#open-questions)).

**Global option**: the hard-coded "Global" pseudo-location is **not** offered while a search is restricted (§3.1 bbox or §3.2 `countrycodes`). Everywhere else, including entity forms in a location hub, it's appended when the query matches "global", as today.

#### 3.3 "Outside the hub" info text (`locationContext="entity"`)

Creating or editing a project, event, idea or organization from inside a location hub **allows any location**. If the chosen location is outside the hub, the entity is saved normally, but the hub's pages won't list it. The user is told this, so it isn't a surprise. There's no restriction and no link: the info text is purely informational.

**Text**: new translation key `location_outside_hub_info` in `filter_and_search_texts.ts`, shown in the **language the user has selected** (`locale` from `UserContext`, read through `getTexts`, like every other UI text). It's entity-neutral, so one text works for projects, events, ideas and organizations, on create and on edit:
- de: "Dieser Ort liegt außerhalb des ClimateHubs {hubName}. Dein Eintrag wird deshalb nicht auf der Seite des Hubs {hubName} angezeigt."
- en: "This location is outside the {hubName} ClimateHub, so your entry won't be listed on the {hubName} hub page."
- `{hubName}` = `hubData.name` from `HubContext`. `HubContext` already fetches hub data with the current locale (`getHubData(hubUrl, locale)`), so the hub name is in the user's language too. Fallback: the slug. For a sub-hub of a location hub, use the sub-hub's name. **Exception, Perth:** in the `perth_*` sub-hubs, use the parent's name (`hubData.parent_hub.name`, "Perth & Kinross"), not "Energy" etc. The rule is: a sub-hub that inherits its parent's country restriction (§3.2) is named after the parent.
- No bold or other emphasis inside the text. It's plain caption text, led by a small "!" icon (see below).

**Where and how it looks**: formatted like the **helper text ("subtitle") under form fields**. The reference is the short-description field in `AddSummarySection.tsx` ("Gib einen kurzen Überblick darüber, was ihr macht. …"), which is the `TextField`'s `helperText`, i.e. MUI `FormHelperText`. So:
- Render it as a MUI `FormHelperText` directly below the location field: same font, size, color and spacing as a helper text. Not an `Alert`, no box, no link, no close button. Not in error color.
- **"!" icon as a very light warning.** Lead the text with a small `ErrorOutline` icon (`@mui/icons-material/ErrorOutline`, a "!" in a circle). The goal: users who later wonder why their entry isn't on the hub page notice this line when they look over the create/edit page again. Keep it light:
  - size matched to the helper-text line height (`fontSize: "1em"` or similar), vertically centered with the first text line, small gap (`theme.spacing(0.5)`) before the text, and the text wraps aligned with the text, not under the icon (inline-flex row),
  - **same color as the helper text** (`text.secondary`). Not warning orange or error red, because the entity still saves and is shown everywhere else,
  - `aria-hidden="true"` on the icon. The text carries the meaning, and screen readers get it via `aria-describedby`.
  The codebase already uses the outlined icon family (`InfoOutlinedIcon` in `EditAccountPage` and `OrganizersContainer`). `ErrorOutline` is its "!" counterpart.
- If the field already has a helper text (for example `event_location_helper_text` on events), show the info text as a **second line below it**, in the same style. It doesn't replace the existing helper text.
- It's shown even when the field has `hideHelperText` set (as on `EditProjectOverview`), because it's a status message, not a usage hint.
- Give it an `id` and reference it with `aria-describedby` on the input, so screen readers announce it.

**Only while creating or editing.** The info text exists **only inside the location field of a create or edit form** (`LocationSearchBar` with `locationContext="entity"`). It is **never** shown when just viewing: not on project/event/idea/organization detail pages, cards, lists, hub pages, previews (for example the preview step of the share flow), or in emails and feeds. These don't render `LocationSearchBar` at all, and no other component may render the text or call the coverage endpoint. The coverage check also doesn't run when the field is `disabled`.

**When**: inside a create/edit form, it shows **for as long as the currently chosen location is outside the hub**, on create **and** edit:
- after selecting a location from the suggestions,
- on page load of an edit page whose saved location is outside the hub,
- it disappears when the user selects a location inside the hub, or clears the field.
- It does **not** show while the check is pending, if the check fails (network/5xx: fail silently and log), outside hubs, in custom/sector hubs (unless they're sub-hubs of a location hub), or for `locationContext` `"filter"`/`"personal"`. It **is** shown in the Perth hub and its sub-hubs (§3.2).

**"Outside" must mean exactly what the hub page does.** The hub's project/event list (`apply_hub_filter`, `organization/utility/project.py`) and organization list (`ListOrganizationsAPIView`, `organization_views.py:156ff`) both show an entity of a location hub when **all** of these hold:
1. `loc.country == hub_locations.first().country`, **and**
2. the location *is* one of the hub's locations, **or** its `centre_point` is covered by the union of the hub polygons, **or** its `multi_polygon` is covered by that union.

So a district partly outside the hub, a county *centred outside* the hub, another country and "Global" are **outside**. **A larger area whose stored centre point lies inside the hub counts as inside**, even if its polygon reaches beyond the hub: the lists accept the centre point *or* the polygon being covered. (Found while implementing: for example a county centred in the hub city is listed on the hub page, so the info text correctly doesn't show for it.) Country names are compared in English: `get_location()` stores `COUNTRY_NAME_TO_ENGLISH[country]`, so "Deutschland" and "Germany" match. The check has to be done by the backend with this same predicate; a frontend point-in-polygon test would disagree for areas.

**Backend: new endpoint `POST /api/hubs/{url_slug}/location_coverage/`**
- Auth: `IsAuthenticated` (only logged-in users create or edit). Throttle: per user, for example `30/min`.
- Body, one of:
  - the selected location as `parseLocation` sends it to the save endpoints (`osm_id`, `osm_type`, `osm_class`, `osm_class_type`, `lat`, `lon`, `country`, `geojson` incl. the unresolved marker from §5, `type`);
  - `{"entity_type": "project" | "organization", "entity_slug": "<url_slug>"}` for the location shown when an **edit page loads**. Found while implementing: the edit APIs (`EditProjectSerializer.loc`, `EditOrganizationSerializer.location`) return only the location's *name*, so the frontend can't send the saved location itself. The backend reads the entity's stored `Location` instead (`saved_location_hub_coverage`). `covered` is `null` for an entity without a location; unknown entities are `404`.
- Response `200`: `{"applies": bool, "covered": bool | null}`.
  - `applies: false` when the hub (and its parent) aren't location hubs. The frontend then shows nothing.
  - `covered`: the predicate above.
- `404` for unknown hubs. `400` for a body without coordinates or OSM key.
- How the geometry is resolved, without creating a `Location` row:
  1. If a `Location` with the same OSM composite key exists, use its stored `id`, `country`, `centre_point` and `multi_polygon`. This is the normal case on edit pages and for popular places.
  2. Otherwise build the geometry **exactly as `get_location()` would** before saving: a point for nodes, and a `/lookup` geometry fetch for ways and relations, with a point fallback if that fails. To guarantee this, extract the geometry-building part of `get_location()` into a helper (for example `build_location_geometry(location_object)`) that both `get_location()` and the coverage check call. That also keeps the axis order identical.
  3. `type == "global"` → `covered: false`.
- Extract the predicate into one helper, for example `location_hub_covers(hub, *, location_id, country, centre_point, multi_polygon)`, so the coverage check doesn't drift from what the lists do. `apply_hub_filter` and the organization view keep their queryset filters. A **parity test** asserts that, for a set of fixture locations, the helper's answer equals whether `apply_hub_filter` returns a project with that location (and the organization list an organization with it).
- Cost: one extra `/lookup` call per selection of a way/relation location that isn't in the DB yet. The save then fetches it again. Acceptable at form-submission frequency. Optionally cache the fetched geometry in Redis for 10 minutes, keyed by OSM type and id, so the save reuses it.

**Frontend**
- `LocationSearchBar` with `locationContext="entity"`, in a location hub (or sub-hub of one): after `onSelect`, and once on mount when an initial value is set, POST the location to the coverage endpoint. Show the info text when `applies && covered === false`.
- Ignore stale responses: if the user selected another location in the meantime, drop the earlier answer.
- `ProjectLocationSearchBar` passes `locationContext="entity"`. `EditAccountPage` forwards `locationContext` from its callers: `EnterDetailledOrganizationInfo` / `EditOrganizationRoot` pass `"entity"`, and `EditProfileRoot` passes `"personal"` (or nothing).

**Known consequence of mirroring the hub predicate:** condition 1 compares `country` as stored strings. If the hub's location was stored as "Germany" and the user's selection stores "Deutschland" (or the other way round), the entity is *not* shown on the hub page today, and the info text will (correctly) say so. That's an existing quirk of `apply_hub_filter`, not changed here. If QA shows it happening for in-hub locations, it's a separate bug.

### 4. Language

- The frontend passes the current page locale explicitly as `accept-language=de|en` (query param on the proxy request). It no longer relies only on the `Accept-Language` header.
- The backend reduces whatever it gets to a single 2-letter code, because LocationIQ autocomplete accepts only one. Anything that isn't `de` or `en` falls back to `en`.
- The language is already part of the cache key (`normalize_query` → `_primary_language`). Keep it there.

### 5. Response shape and geometry

`/autocomplete` results have the fields `place_id, osm_id, osm_type, lat, lon, boundingbox, class, type, display_name, display_place, display_address, address{name, house_number, road, suburb, city, county, state, postcode, country, country_code}`. They have **no `geojson` and no `importance`.**

That matters for the save path:

- Today the proxy returns `geojson: {type: "MultiPolygon", coordinates: null}` (`strip_geometry`). `location.utility.get_location()` treats this as "fetch the real geometry via `/lookup` before saving" (`_geometry_was_stripped`).
- An **absent** `geojson` has always meant "this is a point" (frontend `getLocationType` → `"Point"`, `generateGeoJson`). Without changes, every city chosen from the new autocomplete would be saved as a **point**. Radius and "within boundary" filtering for newly created cities and regions would silently break.

**Requirement**: the backend proxy normalizes each autocomplete result before caching and returning it:

- `osm_type == "node"` → `geojson: {type: "Point", coordinates: [lon, lat]}` (floats).
- `osm_type in ("way", "relation")` → `geojson: {type: null, coordinates: null}`. This is the "geometry not resolved yet" marker.
- Extend `_geometry_was_stripped` to also accept `type: null`. In `get_location()`, set `type` from the geometry fetched by `/lookup` (already done), and fall back to Point at lat/lon if the lookup fails (already done).
- Frontend `getLocationType`: when `geojson` exists and `geojson.type` is null, pass it through unchanged so the backend resolves it. Don't coerce it to `"Point"`.

The Nominatim fallback still returns `/search`-shaped data (with `geojson` and without `display_place`/`display_address`). The backend normalizes it into the same shape: it derives `display_place` from `address[class] || address[type] || name` and `display_address` from the remaining `display_name`. The frontend sees one schema, whichever provider answered.

### 6. Backend proxy changes (`GET /api/location_autocomplete/`)

New optional query params:

| Param | Meaning |
|---|---|
| `accept-language` | `de` / `en`, overrides header |
| `hub` | hub `url_slug`. Restriction applied as in §3 |

- **Cache key**: add `viewbox` (resolved, not the slug, so two hubs with the same area share entries) to `normalize_query`. Use a **separate key prefix for the new mode** (for example `…:ac:`), chosen by the `LOCATIONIQ_REAL_AUTOCOMPLETE` toggle (§8). Results from `/search` and from `/autocomplete` have different shapes and must never be served across modes, in either direction. That also keeps flipping the toggle on and off safe without flushing the cache.
- Pending-sentinel, Celery task, and reclaim paths pass `viewbox` and the mode through. Check every place that currently passes `(q, countrycodes, accept_language)`: `fetch_autocomplete` task signature, `_fetch_inline`, `_reclaim_if_abandoned`, `fetch_results`. The mode is resolved **once in the view** and passed to the task, not re-read in the worker, so a toggle flip between enqueue and fetch can't put a result under the wrong prefix.
- Rate limits, daily budget, 202 polling contract: unchanged.
- **Results are returned in upstream order.** Don't re-sort or re-filter on the backend beyond the shape normalization in §5.

### 7. Frontend changes (`LocationSearchBar.tsx`)

**Remove** (new path):
- `bannedClasses`, `bannedTypes`, `minimumImportance`, and the importance filter
- the `rawData.slice(0, 2)` fallback
- `getOptionsWithoutRedundancies` (deduping is done upstream with `dedupe=1`)
- `isExactLocation`-based filtering. Every usage gets every result type (see §7.1)

**Change**:
- **Options are objects, not strings.** Use `getOptionLabel` (→ `simple_name`), `isOptionEqualToValue` and React `key` on `${osm_type}-${osm_id}`, and pass the selected **object** to `onSelect`. This fixes the same-name selection bug.
- **Two-line option rendering**:
  - line 1 (body, regular weight): `display_place`
  - line 2 (smaller, `text.secondary`): `display_address`. Omit it if empty (for example, for countries)
  - The "Global" option renders as one line.
- The text put **into the input** after selection is `simple_name` from the single name builder described in §7.1.
- Send `accept-language`. Send `hub` only with `locationContext="filter"` (§3.1). Send `countrycodes` from `HUB_COUNTRY_RESTRICTIONS` with `locationContext` `"filter"` or `"entity"` (§3.2).
- Show the "outside the hub" info text with `locationContext="entity"` (§3.3).

**Remove `filterMode`, in this change.** The `filterMode` prop is removed from `LocationSearchBar` and from its only caller, `Filters.tsx:279` (the browse and event-calendar location filter). Its only effect was `LocationSearchBar.tsx:223`: dropping postcodes in the `rawData.slice(0, 2)` fallback. The main filter already banned postcodes everywhere, so the prop only mattered when everything else had been filtered out. Postcodes are now allowed everywhere (§2) and the fallback is gone, so the prop has no purpose in either mode. Removing it from the legacy path (new toggle off) only means that, in the rare empty-result fallback, the browse filter may show a postcode. That's accepted.

**Unchanged**: 3-character minimum, `PROXY_DEBOUNCE_MS = 400`, 202 poll schedule, 429/503 handling, `ALIAS_FOR_SEARCH` (**kept**: LocationIQ autocomplete doesn't find "Perth and Kinross" for `perthshire`, so the alias still rewrites the query before it's sent).

#### 7.1 Remove the "exact location" distinction

Today there are two modes, switched by the `enableExactLocation` prop. Only `ProjectLocationSearchBar` (project/event share and edit) sets it:

| | without `enableExactLocation` (signup, profile, org, filters) | with `enableExactLocation` (projects/events) |
|---|---|---|
| Which results show | areas only. `amenity`, `leisure`, `shop`, `highway`, … filtered out | everything |
| Name builder | `getDisplayLocationFromLocation` ("Kreuzberg, Berlin, Germany") | `getDisplayLocationFromExactLocation` ("Café X, Oranienstraße 1, Berlin, Germany") |
| `parseLocation(…, isConcretePlace)` | `place_name`, `exact_address` empty | `place_name`, `exact_address` filled if `isExactLocation(o)` (class-based) |
| `is_exact_location` sent to backend | `false` | `isExactLocation(o)`. **The backend never reads it** (no usage outside `locationOperations.ts`) |

With real autocomplete every usage gets every result type (§2), so the prop no longer makes sense. **What this change removes:**
- the `enableExactLocation` prop (`LocationSearchBar`, `ProjectLocationSearchBar`)
- the `is_exact_location` field from `parseLocation`'s output and from the `alreadyParsed` prop list
- the split between the two name builders, and the `isConcretePlace` parameter

**What replaces it:** one data-driven builder, used everywhere. Whether a result is a concrete place depends on the **result**, not on which form it was picked in:
- **Concrete place** = `class` is not `place` or `boundary` (a café, school, station, beach, street address, …). Then `place_name` = the place's own name (`address.name`/`display_place`), and `exact_address` = `road` + `house_number` when present. An address without a name of its own (`building:*`, LocationIQ puts its street into `address.name`) gets an empty `place_name`, so the street isn't named twice: "Rathausstraße 1b, Allmendfeld, Deutschland" (`getVenueNameWithoutStreet` / `venue_name_without_street`). The name is built like today's exact name: "Café X, Oranienstraße 1, Berlin, Germany".
- **Area** (`place:*`, `boundary:*`): `place_name` and `exact_address` stay empty. The name is built like today's area name: "Kreuzberg, Berlin, Germany".

**Kept on purpose:** the DB columns `Location.place_name` and `Location.exact_address`, and the backend's `format_exact_location_name` / `get_translated_exact_location_name`. Existing event locations rely on them for their venue name, and the project serializer (`_LocationNameMixin`) already decides by *data* (`place_name or exact_address`), not by a flag. So it keeps working unchanged. A café chosen in signup or a profile now gets the venue name too, which is correct.

**Timing:** in the new mode, `enableExactLocation` is ignored right away. The prop and the second builder are deleted in the legacy cleanup, because the legacy path (new toggle off) still needs the prop to un-ban amenities for event creation. Deleting it earlier would break event venues while the toggle is off.

### 8. Feature toggle

A **new, separate** toggle `LOCATIONIQ_REAL_AUTOCOMPLETE` (data migration in `feature_toggles`, defaults: development on, staging on, production **off**). `LOCATIONIQ_AUTOCOMPLETE` stays as it is (it's already on in production). The new toggle only has an effect on the proxy path:

| `LOCATIONIQ_AUTOCOMPLETE` | `LOCATIONIQ_REAL_AUTOCOMPLETE` | Behavior |
|---|---|---|
| off | (ignored) | Legacy: browser → Nominatim `/search` + client-side filtering. Unchanged |
| on | **off** | Current production: proxy → LocationIQ `/search`, Nominatim `/search` fallback + client-side filtering. Unchanged |
| on | **on** | **New**: proxy → LocationIQ `/autocomplete` with §1–§3 params, Nominatim `/search` fallback (normalized, see below), no client-side filtering, two-line options, object-keyed selection |

Both sides read the toggle:
- **Backend** (`location/providers.py`): chooses the endpoint and params, the result normalization (§5), and the cache prefix (§6).
- **Frontend** (`LocationSearchBar.tsx`): chooses between the legacy `processResponseData` filtering and the new pass-through, and the option rendering. If the frontend toggle state and the response shape disagree (stale bundle, cached toggle state), the frontend checks for the response marker. The backend adds `"source": "autocomplete"` to every result in the new mode, and the frontend renders by that marker rather than only by the toggle.

**Nominatim fallback is kept** in the new mode, for when LocationIQ fails or the daily budget is exhausted. Nominatim has no autocomplete endpoint, so the fallback still calls `/search`. The backend then:
1. normalizes the results into the autocomplete shape (§5: `display_place`, `display_address`, `geojson` marker),
2. applies the **same exclusion list** as the `tag` param (§2) on `class`/`type`. Otherwise the fallback would show rivers and peaks that LocationIQ hides,
3. does **not** apply the old importance threshold. Fallback results can be less precise (no prefix matching). This is accepted for a degraded mode.

The legacy client-side filtering, the `enableExactLocation` prop and `getDisplayLocationFromExactLocation`'s separate code path (§7.1) are deleted in a follow-up once `LOCATIONIQ_REAL_AUTOCOMPLETE` has been on in production for a release (separate cleanup issue).

`doc/api-documentation.md` §autocomplete documents both modes.

---

## Acceptance Criteria

### Matching / ranking
- [ ] **AC-1**: Typing `Pots` (locale `de`) shows **Potsdam, Brandenburg, Deutschland** within the first 3 suggestions.
- [ ] **AC-2**: Every suggestion's `display_place` or `display_address` contains the typed term as a word prefix. Diacritics and case are ignored (LocationIQ's matching; checked by manual QA, not unit-tested against the live API).
- [ ] **AC-3**: Suggestions appear in upstream order. The frontend doesn't re-sort, filter, or drop any result.
- [ ] **AC-4**: Villages that used to be filtered out by the importance threshold are suggested, for example villages around Kassel from #1869 (QA list: *Fuldabrück*, *Lohfelden*, *Niestetal*, *Ahnatal*).

### Telling places apart
- [ ] **AC-5**: Each suggestion shows two lines: `display_place`, and `display_address` underneath (second line omitted when empty).
- [ ] **AC-6**: Searching `Herbolzheim` shows both Herbolzheim (Landkreis Emmendingen, Baden-Württemberg) and Herbolzheim (Neudenau, Landkreis Heilbronn) as separate, distinguishable options.
- [ ] **AC-7**: Selecting either of two options with the same `display_place` calls `onSelect` with **that** option's `osm_id`/`osm_type`.

### Result types
- [ ] **AC-8**: Searching `Rhein` doesn't suggest the river. Searching `Zugspitze` doesn't suggest the peak. Results with excluded classes are absent.
- [ ] **AC-9**: Searching `Marktplatz Freiburg`, `Café <name> <city>`, a school name, or a park name returns that amenity or square, in **all** usages (browse/event filters and forms).
- [ ] **AC-9a**: Selecting a café, school or station anywhere (event form, profile, signup) stores `place_name` (and `exact_address` if the place has a street) and shows the venue name ("Café X, Oranienstraße 1, Berlin, Germany"). Selecting a city or district leaves both empty. `is_exact_location` is no longer sent.
- [ ] **AC-9b**: `LocationSearchBar` no longer has a `filterMode` prop. `Filters.tsx` no longer passes it.
- [ ] **AC-9c**: `Wannsee` / `Timmendorfer Strand` suggest the beach. `Bodensee` doesn't suggest the lake.
- [ ] **AC-10**: A street address with a house number (for example `Unter den Linden 1, Berlin`) can be found and selected.
- [ ] **AC-11**: Postcode areas (for example `79336`) are suggested and can be selected, in filters and forms.
- [ ] **AC-11a**: Train stations (`Kassel Hauptbahnhof`; the abbreviation "Kassel Hbf" isn't matched by LocationIQ), airports (`Flughafen Frankfurt`) and towers (`Fernsehturm Berlin`) **are** suggested.

### Hubs (§3)
- [ ] **AC-12**: In a location hub's **filter** (`locationContext="filter"`), the request carries `hub=<slug>`, and the backend sends `viewbox` (from the hub's polygon extent) + `bounded=1` upstream.
- [ ] **AC-13**: In that filter, typing a place name that only exists outside the hub's bounding box returns no suggestion for it.
- [ ] **AC-14**: No `hub`/`viewbox` is sent in sector or custom hubs, outside hubs, or in **entity** forms (create/edit project, event, idea, organization) and **personal** forms (signup, edit profile), even inside a location hub. In an Erlangen-hub create form, "Berlin" and "Deutschland" are suggested.
- [ ] **AC-15**: Unknown `hub` slugs, or a hub without polygon geometry, behave like no hub (no error, no restriction).
- [ ] **AC-16**: "Global" is not offered while a search is restricted (filter bbox or Perth `countrycodes`). It is offered in entity forms inside a location hub.
- [ ] **AC-16a**: In the Perth hub and its `perth_*` sub-hubs, filter **and** entity searches carry `countrycodes=gb`. Entity searches carry no `viewbox` (filters currently do, see §3.2, open). Typing "Perth" suggests only UK places. Other UK places ("Edinburgh", "Manchester") are still found. Signup and edit profile in the Perth hub don't send `countrycodes`.

### "Outside the hub" info text (§3.3)
- [ ] **AC-16b**: On `/de/share?hub=erlangen`, selecting "Berlin" shows below the location field: "Dieser Ort liegt außerhalb des ClimateHubs Erlangen. Dein Eintrag wird deshalb nicht auf der Seite des Hubs Erlangen angezeigt." On `/en/…` it shows the English text. The project can still be saved with that location.
- [ ] **AC-16c**: Same on `/createorganization?hub=erlangen`, `/editProject/…?hub=erlangen` and `/editOrganization/…?hub=erlangen`.
- [ ] **AC-16d**: On an edit page whose **saved** location is outside the hub, the info text shows right after page load, without the user touching the field.
- [ ] **AC-16e**: Selecting a location inside the hub (for example "Erlangen", "Schlossplatz Erlangen", a café in Erlangen) shows no info text. Changing from an outside location to an inside one removes it. Clearing the field removes it.
- [ ] **AC-16f**: "Outside" matches the hub page exactly. For each QA location, the info text shows **iff** the saved entity is then missing from the hub's project/event list (or organization list). This includes a county centred in the hub (inside), a county overlapping the hub but centred outside it (outside), and "Global" (outside).
- [ ] **AC-16g**: No info text: while the check is pending, if the check fails, outside hubs, in custom/sector hubs that aren't sub-hubs of a location hub, in hub filters, in signup or edit profile. It **is** shown in the Perth hub and its sub-hubs.
- [ ] **AC-16h**: The info text is shown in the user's selected language (en/de), including the hub name, and switches when the language is switched.
- [ ] **AC-16k**: The info text is led by a small "!" icon (`ErrorOutline`) in the same color as the text (not orange or red), aligned with the first line. The icon is `aria-hidden`.
- [ ] **AC-16l**: The info text is **never** shown outside create/edit forms. A project, event or organization saved with an outside location shows no info text and triggers no coverage request on its detail page, in cards or lists, on hub pages, or in the share flow's preview step. A `disabled` location field doesn't trigger the check.
- [ ] **AC-16j**: The info text looks like the helper text under the short-description field (`FormHelperText` styling: same font, size, color, spacing). It isn't an alert box and has no error color. On events it appears as an extra line below the existing location helper text, and it's still shown where `hideHelperText` is set.
- [ ] **AC-16i**: `POST /api/hubs/{slug}/location_coverage/` returns `{"applies": false}` for non-location hubs, `404` for unknown hubs, requires authentication, is throttled, and **never creates a `Location` row**.

### Language
- [ ] **AC-17**: On `/de/…`, upstream receives `accept-language=de`. On `/en/…`, it receives `en`. Header values like `de-DE,de;q=0.9` are reduced to `de`.
- [ ] **AC-18**: `de` and `en` results are cached under separate keys.

### Data / save path
- [ ] **AC-19**: Selecting a **city or region** (`osm_type` way/relation) and saving creates a `Location` with a `multi_polygon` (fetched through `/lookup`), not a point.
- [ ] **AC-20**: Selecting a **node** (café, address node) creates a point `Location` at the correct lon/lat with no extra `/lookup` call.
- [ ] **AC-21**: If `/lookup` fails on save, the location is saved as a point at lat/lon (existing degrade behavior), and the user's save doesn't fail.
- [ ] **AC-22a**: Picking a new location on a create/edit page on `/de` stores the picked name (and city/state/country) as the `de` translation right away; the edit page shows it straight after saving. A few seconds later the `en` translation exists too; `de` isn't overwritten.
- [ ] **AC-22b**: Opening the same edit page on `/en` shows the English name (venues: "…, Kassel, Germany").
- [ ] **AC-22c**: Picking a location that's already in the DB never changes its existing translations.
- [ ] **AC-22**: The browse/event radius filter works with a place selected from the new autocomplete (`osm_id`/`osm_type`/`osm_class` in URL resolve via `/api/get_location/`).

### Robustness / ops
- [ ] **AC-23**: `/search`-shaped cache entries are never served in the new mode, and autocomplete-shaped entries are never served in the old mode (separate key prefixes). Flipping `LOCATIONIQ_REAL_AUTOCOMPLETE` either way needs no cache flush.
- [ ] **AC-24**: If LocationIQ fails, the Nominatim fallback answers in the **same** response shape (`display_place`, `display_address`, `geojson` marker), with the §2 exclusion list applied.
- [ ] **AC-25**: With `LOCATIONIQ_REAL_AUTOCOMPLETE` off, behavior is identical to current master for both states of `LOCATIONIQ_AUTOCOMPLETE`. The one exception is the removed `filterMode` postcode check in the empty-result fallback (§7).
- [ ] **AC-26**: Docs updated: `doc/api-documentation.md` (new params, response shape), `doc/environment-variables.md` (URL setting), `doc/architecture.md` (autocomplete flow), feature toggle description.

---

## Test Plan

### Backend (`location/tests/`)
Mock `requests.get`, and assert on the outgoing params and the normalized response.

| Test | Asserts |
|---|---|
| `test_autocomplete_calls_autocomplete_endpoint` | URL is `/v1/autocomplete`. `dedupe=1`, `limit=10`, `normalizecity=1`, `tag` = exclusion list. No `polygon_geojson`/`format`/`addressdetails` |
| `test_accept_language_reduced_to_single_code` | `de-DE,de;q=0.9` → `de`. `fr` → `en`. The query param beats the header |
| `test_real_autocomplete_toggle_off_uses_search_endpoint` | toggle off → unchanged `/search` params and cache prefix |
| `test_mode_resolved_in_view_and_passed_to_task` | toggle flip after enqueue doesn't change the prefix the task writes to |
| `test_nominatim_fallback_applies_exclusion_list` | `waterway:river` / `natural:peak` / `natural:water` dropped. `railway:station`, `man_made:tower`, `natural:beach` kept |
| `test_normalizecity_sent` | `normalizecity=1` |
| `test_location_hub_sends_bounded_viewbox` | viewbox = extent of the hub's `multi_polygon`s (lon/lat order), `bounded=1` |
| `test_subhub_of_location_hub_uses_parent_area` | |
| `test_sector_or_custom_hub_not_restricted` / `test_unknown_hub_ignored` / `test_hub_without_polygon_ignored` | |
| `test_cache_key_includes_viewbox_and_mode` | different hubs → different keys; same bbox → same key; old/new mode → different prefixes |
| `test_new_mode_does_not_read_legacy_prefix` | an entry under the `/search`-mode prefix isn't served in the new mode, and the other way round |
| `test_node_result_gets_point_geojson` / `test_way_relation_result_gets_unresolved_marker` | §5 normalization |
| `test_nominatim_fallback_normalized_to_autocomplete_shape` | `display_place`/`display_address` derived |
| `test_get_location_resolves_null_type_marker_via_lookup` | AC-19 |
| `test_get_location_null_type_lookup_failure_falls_back_to_point` | AC-21 |
| `test_404_is_empty_result_not_fallback` | existing behavior kept |
| `test_location_coverage_parity_with_apply_hub_filter` | for fixture locations (inside point, inside area, the hub location itself, county around the hub, other city, country, "Global"), `location_hub_covers` == whether `apply_hub_filter` (and the organization list) returns an entity with that location |
| `test_location_coverage_existing_location_uses_db_geometry` | no `/lookup` call |
| `test_location_coverage_new_area_fetches_geometry_without_saving` | `/lookup` called once, no `Location` row created |
| `test_location_coverage_lookup_failure_falls_back_to_point` | same fallback as `get_location` |
| `test_location_coverage_non_location_hub` / `_subhub_of_location_hub` / `_unknown_hub` / `_requires_auth` / `_throttled` | AC-16i |
| `test_get_location_uses_build_location_geometry` | refactor didn't change stored geometry (existing `get_location` tests stay green) |

Use recorded LocationIQ `/autocomplete` fixtures (JSON under `location/tests/fixtures/`) for: `pots`, `herbolzheim`, `kassel`-area villages, `marktplatz freiburg`, `rhein`. Record them once from staging with the final `tag` list.

### Frontend (`LocationSearchBar.test.tsx`)
Mock `apiRequest` and feed the fixtures above.

| Test | Asserts |
|---|---|
| renders all results unfiltered and in order | AC-3 (fixture includes entries the old filter would have dropped: low/absent importance, `amenity`, `leisure`) |
| renders two lines per option | AC-5. Second line omitted when `display_address` is empty |
| same-name options select the right object | AC-7: click the 2nd "Herbolzheim" → `onSelect` gets its `osm_id` |
| sends `accept-language` from locale | AC-17 |
| sends `hub` only with `locationContext="filter"` inside a hub | AC-12/14: not with `"entity"`/`"personal"` |
| new toggle off → legacy filtering still applied | AC-25 |
| name building from autocomplete `address` | §1.1: village/hamlet/district/amenity-in-village fixtures produce the same `city`/`name` as the existing `Location` rows |
| concrete place vs area is data-driven | §7.1: café → `place_name`/`exact_address` filled, venue name. City → both empty. No `is_exact_location` in the output |
| `perthshire` is rewritten by the alias | request `q` is "Perth and Kinross" |
| Perth hub and sub-hubs send `countrycodes=gb` | AC-16a: with `"filter"` and `"entity"`, not with `"personal"`, in `perth` and `perth_energy`. No "Global" option while it's sent. Legacy path: sub-hubs unchanged |
| info text after selecting an outside location | AC-16b: coverage endpoint mocked `covered: false` → `FormHelperText` with hub name, text in the current locale (en and de cases) |
| "!" icon | AC-16k: `ErrorOutline` rendered before the text, `aria-hidden`, color inherited from the helper text |
| no info text outside forms | AC-16l: no coverage request and no info text with `disabled`, or with `locationContext` other than `"entity"`. Detail page / card render tests: no coverage request |
| info text styling and placement | AC-16j: rendered as `FormHelperText` (not `Alert`). Shown in addition to an existing helper text, and with `hideHelperText`. Input has `aria-describedby` pointing to it |
| info text on mount for an edit page | AC-16d: initial value → coverage request on mount |
| info text removed | AC-16e: inside selection / cleared field → no info text. Stale response for an earlier selection ignored |
| no info text | AC-16g: pending, request error, `applies: false`, `"filter"`, `"personal"`. Shown in Perth and `perth_energy` |
| no "Global" option when `hub` is sent | AC-16 |
| `parseLocation` keeps `geojson.type === null` | §5 |
| toggle off → legacy Nominatim path unchanged | AC-25 (existing tests stay green) |

### Manual QA on staging (toggle on)
The AC-1, 2, 4, 6, 8, 9, 10, 13 queries, in both `/de` and `/en`, on: browse filter, event calendar filter, share project (event with exact location), create/edit organization, signup, edit profile, and one location hub (for example Erlangen) plus one custom hub and the Perth hub. For AC-16f, save an entity for each QA location and compare the info text with the hub's list.

---

## Decisions

1. **Toggle strategy.** A new, independent toggle, `LOCATIONIQ_REAL_AUTOCOMPLETE`, that only has an effect on the proxy path (`LOCATIONIQ_AUTOCOMPLETE` on, which it already is in production). The Nominatim fallback is kept. The legacy filtering stays only while the new toggle can still be switched off, and is deleted in a follow-up.
2. **`limit=10`.** 10 is LocationIQ's default and fits the dropdown without scrolling on desktop. Because dedupe runs after the limit, 6–10 results typically remain. Raise it to 15 only if QA shows the right place regularly missing behind duplicates. Cost is per request, not per result, so a higher limit costs nothing extra.
3. **Hub restriction by bounding box, not exact polygon.** LocationIQ only supports a rectangle. Post-filtering by the exact polygon (PostGIS `contains` on lat/lon) would cut results below 10 unpredictably and add a DB query per lookup. The small overshoot at the box edges is acceptable for a suggestion list.
4. **Exclusion list, not inclusion list** for `tag`. This keeps amenities, buildings, and streets by default, and avoids missing cities that come back as `boundary:administrative`.
5. **The stored name format doesn't change.** The two-line label is used only in the dropdown. `simple_name` (the value saved and shown afterward) keeps today's two formats (area / venue), but the format is now chosen by the result's class instead of by the `enableExactLocation` prop (§7.1).
6. **`normalizecity=1`** always (§1.1).
7. **No `enableExactLocation`, no `is_exact_location`, no `filterMode`.** `place_name`/`exact_address` columns stay (§7.1).
8. **`ALIAS_FOR_SEARCH` stays.** LocationIQ autocomplete doesn't resolve `perthshire` by itself.
9. **Perth keeps its frontend `countrycodes=gb` restriction.** Filter and entity searches in the Perth hub and its sub-hubs are limited to the UK, and the info text is shown like in any location hub (§3.2). Perth-hub users shouldn't have to scroll past Perth, Western Australia.
10. **Entity forms aren't hub-restricted.** Projects, events, ideas and organizations created or edited from inside a location hub may have any location. If it's outside the hub, an info text says it won't be shown on the hub page (§3.3). Perth (and its sub-hubs) is the exception: UK-wide restriction, with the info text (§3.2).
11. **The info text shows on create and edit, for as long as the chosen location is outside the hub**, including right after loading an edit page.
12. **"Outside" is decided by the backend with the hub lists' own predicate** (country + coverage), not by a frontend point-in-polygon test. Parity is enforced by a test.
13. **`locationContext` prop (`"filter"` / `"entity"` / `"personal"`, default `"personal"`)** decides how a hub affects the location search (§3). Hub-area restriction exists only in filters.
14. **The info text is helper-text styled and localized.** It's shown in the user's selected language, formatted like the subtitles under form fields (MUI `FormHelperText`), and isn't an alert box. The wording is entity-neutral ("dein Eintrag" / "your entry") so one text fits every form.
15. **The info text has a small "!" icon and appears only in create/edit forms.** The icon (`ErrorOutline`, same color as the text) makes it read as a very light warning, so users notice it when they look for why their entry is missing from the hub page. It's never shown when viewing an entity.

---

## Open Questions

1. ~~Hub restriction scope~~ **Decided:** hub-area restriction only in hub filters. Entity forms aren't restricted, and show an info text instead (§3.3). Signup and edit profile: no restriction. Perth: UK restriction in filters and entity forms (§3.2).
2. ~~Perth country restriction~~ **Decided: keep the frontend map `HUB_COUNTRY_RESTRICTIONS = { perth: "gb" }` as it is** (§3.2). Perth-hub filter and entity searches are limited to the UK, so Perth, Western Australia isn't ranked first. The info text is shown in Perth, and its `perth_*` sub-hubs inherit the restriction (updated 2026-12-14, see §3.2). If another hub needs a country restriction, move this to a hub setting in Django admin instead of extending the map.
3. ~~`ALIAS_FOR_SEARCH`~~ **Decided:** keep it. LocationIQ autocomplete doesn't find "Perth and Kinross" for `perthshire`.
4. ~~Production toggle state~~ **Decided:** `LOCATIONIQ_AUTOCOMPLETE` is on in production. The new behavior gets its own toggle (§8). `LOCATIONIQ_DAILY_BUDGET` stays as it is. The number of upstream calls per day should stay about the same. It only rises temporarily after the flip, because the new mode starts with an empty cache under its own key prefix, and slightly because hub `viewbox` (filters only) splits cache entries. Before the flip, confirm that LocationIQ bills `/autocomplete` calls the same as `/search` calls for our plan. For the first days after the flip, watch `AutocompletePeriodStats` (provider `locationiq`) and the fallback share in `AutocompleteStatsView`.
5. **Name quality from autocomplete `address`, to be tested later.** *Postcodes done (2026-12-14, see §2).* See §1.1. Record fixtures (village, hamlet, city district, city, county, amenity in a village, same-name places like Herbolzheim) and compare the `simple_name`/`city` they produce with the existing `Location` rows for the same `osm_id`. If they differ noticeably, base `simple_name` on `display_place` + county/state + country instead.

---

## File Changes (expected)

### Backend
| File | Change |
|---|---|
| `climateconnect_main/settings.py` | `LOCATIONIQ_AUTOCOMPLETE_URL` → `https://api.locationiq.com/v1/autocomplete`. Add `LOCATIONIQ_AUTOCOMPLETE_LIMIT = 10` and `LOCATIONIQ_AUTOCOMPLETE_EXCLUDED_TAGS` (list) |
| `location/providers.py` | New params (§1/§2/§3). Response normalization (§5) for both providers. Thread `viewbox` and mode through `fetch_results` |
| `location/location_views.py` | `LocationAutocompleteView`: parse `accept-language`, `hub`; resolve mode from `LOCATIONIQ_REAL_AUTOCOMPLETE`. Resolve hub → viewbox (new helper in `location/utility.py` or `hubs/utility`) |
| `location/cache.py` | `normalize_query` gains `viewbox`; separate key prefix per mode |
| `location/tasks.py` | `fetch_autocomplete` signature |
| `location/utility.py` | `_geometry_was_stripped` accepts `type: null` |
| `feature_toggles/migrations/00xx_add_locationiq_real_autocomplete_toggle.py` | new `LOCATIONIQ_REAL_AUTOCOMPLETE` toggle (dev/staging on, prod off) |
| `location/utility.py` | extract `build_location_geometry()` from `get_location()` (no behavior change). New `location_hub_covers()` predicate helper |
| `hubs/views/…`, `hubs/urls.py` | new `POST /api/hubs/{url_slug}/location_coverage/` (`IsAuthenticated`, throttled) |
| `location/tests/…`, `hubs/tests/…` + `fixtures/` | §Test Plan |

### Frontend
| File | Change |
|---|---|
| `src/components/search/LocationSearchBar.tsx` | §7. New mode behind `LOCATIONIQ_REAL_AUTOCOMPLETE`. New prop `locationContext`. "Outside the hub" info text (§3.3) |
| `src/components/filter/Filters.tsx` | pass `locationContext="filter"` |
| `src/components/shareProject/ProjectLocationSearchBar.tsx` | pass `locationContext="entity"` |
| `src/components/account/EditAccountPage.tsx` | forward a new `locationContext` prop (default `"personal"`) to its `LocationSearchBar` |
| `src/components/organization/EnterDetailledOrganizationInfo.tsx`, `organization/EditOrganizationRoot.tsx` | pass `locationContext="entity"` |
| `src/components/general/Form.tsx`, `public/lib/locationOperations.ts` (`getLocationFields`), `organization/EnterBasicOrganizationInfo.tsx` | organization creation picks its location in the first step via the generic `Form` (`field.type === "location"`). `getLocationFields` gets a `locationContext` option, `Form` forwards `field.locationContext` to `LocationSearchBar`, and `EnterBasicOrganizationInfo` sets `"entity"`. Other `Form` users keep the default `"personal"` |
| `src/components/auth/SignupPersonalInfoStep.tsx`, `profile/EditProfileRoot.tsx` | nothing to pass (default `"personal"`) |
| `public/lib/hubOperations.ts` (or similar) | `checkLocationCoverage(hubUrl, location)` API call |
| `public/texts/filter_and_search_texts.ts` | info text, en + de |
| `src/components/filter/Filters.tsx` | drop `filterMode` (this change) |
| `src/components/shareProject/ProjectLocationSearchBar.tsx` | `enableExactLocation` ignored in new mode. Removed in the legacy cleanup |
| `public/lib/locationOperations.ts` | `getLocationType`: keep `geojson.type === null`. Single data-driven name builder and `parseLocation` (§7.1). Drop `is_exact_location` |
| `src/components/search/LocationSearchBar.test.tsx` | §Test Plan |

### Docs
`doc/api-documentation.md` (incl. the new `location_coverage` endpoint), `doc/environment-variables.md`, `doc/architecture.md` (AC-26).

---

## Log

- 2026-11-24 12:05: Spec created from issue #2245 and product answers (hub restriction: yes; `dedupe=1`; page-locale `accept-language`; exclude natural/infra features; include addresses, places, amenities; drop `/search` pseudo-autocomplete and client-side filtering).
- 2026-11-24: Revised. Separate `LOCATIONIQ_REAL_AUTOCOMPLETE` toggle. Nominatim fallback kept and normalized. No hub restriction in signup. Perth isn't a location hub. Keep stations, airports and towers (exclude only line infrastructure). Stop excluding `isolated_dwelling`/`croft`. Postcodes no longer excluded anywhere, `filterMode` dropped. Added §1.1 on `normalizecity` vs. stored `Location.city`. §3 onwards still to be discussed.
- 2026-11-24: Revised. Beaches kept (`natural` excluded type by type). `normalizecity=1` decided. `filterMode` removed in this change. `enableExactLocation`/`is_exact_location` removed, replaced by a data-driven concrete-place check (`place_name`/`exact_address` columns kept). `ALIAS_FOR_SEARCH` kept. Perth question expanded with options. Name quality to be tested later.
- 2026-11-24: Perth decided (option C). Keep `HUB_COUNTRY_RESTRICTIONS`, treated like a location hub but UK-wide: no "Global" option, not applied in signup.
- 2026-11-24: §3 onwards accepted. Daily budget unchanged (monitor after flip). Status → ready for implementation.
- 2026-11-24: Edit profile gets the same exception as signup (`restrictToHub={false}`): no hub area or Perth country restriction.
- 2026-11-24: Organizations and projects stay hub-restricted. Added §3.1 "outside the hub" hint with a link to the global page.
- 2026-11-24: Decided: the hint link doesn't carry form data over (decision 11), and the hint is shown on edit pages too (decision 12).
- 2026-11-30: Direction change for hubs. Entity forms (project/event/idea/organization create and edit) are no longer hub-restricted, and the §3.1 "global page" hint is replaced by an "outside the hub" info text (§3.3) based on a new backend coverage check that mirrors the hub lists. Hub-area restriction remains only in hub filters. Perth keeps its UK restriction in filters and entity forms, with no info text. `locationContext` prop replaces `restrictToHub`/`restrictLocationToHub`/`locationHintEntity`. Decisions 10 to 13 rewritten.
- 2026-11-30: Info text: shown in the user's selected language (hub name localized too), reworded and entity-neutral, formatted like the field helper texts (`FormHelperText`, as in `AddSummarySection`) instead of an Alert. Decision 14.
- 2026-11-30: Info text gets a small "!" icon (`ErrorOutline`, helper-text color) as a very light warning, and is explicitly limited to create/edit forms, never on view pages (AC-16k, AC-16l, decision 15). Added the organization-creation location field in `Form.tsx` / `EnterBasicOrganizationInfo` to the file list.
- 2026-11-30: Removed the outdated Perth background (options A/B/C and the reasoning based on the old §3) from Open Questions §2. Only the decision remains.
- 2026-11-30: Implemented. Findings folded in: an area centred inside the hub counts as inside (§3.3, AC-16f); edit pages check coverage via an entity reference because the edit APIs only return location names (§3.3); area names lose their middle part with `normalizecity=1` (§1.1, input for Open Question 5).
- 2026-11-30: Checked against live LocationIQ /autocomplete (13 queries). The combined `tag` exclusion syntax is accepted. Peaks and rivers are excluded. Stations, airports, the Fernsehturm and postcodes are kept. "Pots" ranks Potsdam first. Lakes come back as `water:lake`, so `water:*` was added to the exclusion list. "Kassel Hbf" isn't matched (use "Kassel Hauptbahnhof").
- 2026-11-30: Fixed: picking "Erlangen" showed "Bayern (state), Deutschland". Area names now start with the chosen place (§1.1).
- 2026-12-14: Perth is a location hub in production, with six `perth_*` sector sub-hubs (spec assumed neither). Decided: Perth and its sub-hubs show the "outside the hub" info text, and their create/edit searches are UK-wide (sub-hubs inherit the parent's `countrycodes`, new mode only). Still open: whether Perth filters should be UK-wide instead of limited to the Perth & Kinross bbox (§3.2).
- 2026-12-14: Info text in the `perth_*` sub-hubs names the parent "Perth & Kinross" instead of the sub-hub (exception to the sub-hub-name rule in §3.3).
- 2026-12-14: Postcode areas are named after their town ("Germersheim, Landkreis Germersheim, Deutschland" for `76726`), the same as searching the town. Checked: the translated names (`LocationTranslation`, built from Nominatim `/lookup`) were already the same for both ("Germersheim, Deutschland" / "Germersheim, Germany").
- 2026-12-14: Backend name builder (`format_location_name`, used for translated names) skips a middle part that repeats the place while `LOCATIONIQ_REAL_AUTOCOMPLETE` is on, matching the frontend builder (§1.1). Existing translations are not regenerated.
- 2026-12-14: Districts named "district, city, state, country" in both builders. Postcodes named after their district first. Backend builder prefers `suburb` over `city_district` and the town (toggle on only).
- 2026-12-14: Added `manage.py rebuild_location_names` to rename existing locations once with the new rules. The backend builder now always looks for the next larger unit with the toggle on (independent cities like Wiesbaden keep their state), matching the frontend builder.
- 2026-12-14: `rebuild_location_names` keeps each `Location.name` in its own language (detected per row from the country, or the state for the UK); `--name-language` defaults to `auto`.
- 2026-12-14: Create/edit pages store the picked location as its translation in the page language (in the same transaction; the translation task, now queued on commit, only fetches missing languages) and read it back from the translation table. Venue translations are named after the venue.
- 2026-12-15: New column `LocationTranslation.venue_name_translation` for the full venue name per language (venue name translated where OSM has one); `name_translation` stays the area name. The translation task fills empty fields of existing rows; `rebuild_location_names` fills the new column and doesn't touch a venue's `name_translation`.
- 2026-12-15: All pages (profiles, organizations, edit pages, emails, calendar feeds) show a venue by its venue name in the page language, not the surrounding area.
- 2026-12-15: Location filter (browse, event calendar): filtering by a relation (city, region) whose row has no outline now uses the newest row of the same OSM object with an outline (the old `/search` stored `boundary`, the autocomplete `place`), or fetches the outline once and stores it. Before, such a row filtered by its centre point only ("Hamburg" found only events whose location contains Hamburg's centre point). Nodes and ways are unchanged.
- 2026-12-15: Review follow-ups. Areas whose row has a legacy `place_name` (villages/towns picked in the legacy project form) are no longer treated as venues on any page, in the creator translation or in `rebuild_location_names` (`is_concrete_place` checks the OSM class), so they keep their district part. Addresses without a name of their own no longer repeat the street ("Rathausstraße 1b, Allmendfeld, Deutschland"). The location filter's outline lookup remembers a miss for 24 h, so it doesn't call Nominatim on every list request. `rebuild_location_names` overwrites user-picked translations: run it right after the flip (documented in `doc/architecture.md`).

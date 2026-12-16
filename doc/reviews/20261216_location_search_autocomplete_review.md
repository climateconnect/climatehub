# Code Review: Location search with the real LocationIQ Autocomplete API

**Branch:** `location_search_autocomplete`
**Issue:** [#2245](https://github.com/climateconnect/climatehub/issues/2245) (behind the new `LOCATIONIQ_REAL_AUTOCOMPLETE` toggle)
**Spec:** [`20261124_1205_issue_2245_locationiq_real_autocomplete.md`](../spec/20261124_1205_issue_2245_locationiq_real_autocomplete.md). The spec is part of the implementation and was reviewed against the issue, not used as the source of truth.
**Reviewed against:** `master` at `4232f1d27`, branch head `9456b31aa`
**Date:** 2026-12-16
**Reviewer:** Claude (main session; findings discussed with the issue author)

---

## Summary

The branch switches the location search from LocationIQ's `/v1/search` to the real `/v1/autocomplete` endpoint, behind a new feature toggle. It adds:

- prefix matching, a `tag` exclusion list, `dedupe`, and the page language in the request;
- two-line dropdown options, with selection by object instead of by name;
- a hub area restriction in hub filters (`viewbox` + `bounded`), and a country restriction for Perth;
- an "outside the hub" info text in create/edit forms, with a new `POST /api/hubs/<slug>/location_coverage/` endpoint;
- exact locations (cafés, stations, addresses) in every location search, not only in project and event forms.

Beyond the issue, the branch also changes how locations are named and stored:

- new name rules for areas, in both the frontend and backend builders;
- a new column `LocationTranslation.venue_name_translation`;
- the user's pick stored as the translation in their language;
- a one-off command `rebuild_location_names` that rewrites all location names in production;
- an outline fetch inside the browse filter.

**Verdict: needs rework before merge.** The core of the issue is well done:

- real autocomplete with prefix matching;
- selecting the right one of two same-named places;
- two-line options;
- the hub area restriction in filters;
- separate cache keys for the two modes, so flipping the toggle needs no cache flush.

The rework is in what the branch builds around that core:

- naming changed although the issue explicitly kept it out of scope;
- a second translation column works around an existing bug instead of fixing it;
- the frontend stays a source of names and of hub rules;
- some business rules sit in the frontend or in separate endpoints.

The agreed direction for each is below. Several points are best done as a separate fix before this branch (see [Next steps](#next-steps)).

**Checks:**
- Backend: `location`, `hubs`, `feature_toggles`, `organization.tests`, `climateconnect_api` pass, 1588 tests (15 skipped).
- Frontend: Jest `locationOperations` and `components/search` pass, 4 suites / 82 tests.
- Live checks against LocationIQ `/v1/autocomplete` and `/v1/search` with the dev key, and production data checks via Grafana (both read-only).
- Not run: the full suites, `yarn lint`, `make format`, a manual test in the browser.

---

## Findings and decisions

Severity legend: **High** = must be resolved before merge · **Medium** = should be fixed before or shortly after merge · **Low** = small defect · **Scope** = beyond the issue, needs a product decision.

### 1. [Medium] Small places with a short name are not found (example: Dron)

**Found by the issue author.** Searching `Dron` (two hamlets in Perth & Kinross) on the global browse page finds neither hamlet. Master's search finds them.

LocationIQ has the data. Live checks with the parameters the proxy sends:

| `q=Dron`, worldwide | Drons in the results? |
|---|---|
| branch today (exclusion list, `dedupe=1`, `limit=10`) | no (Dronero, Dronten, Dronfield, Copenhagen streets, …) |
| `limit=20` | no (more streets) |
| `importancesort=0`, `layers=city`, area box without `bounded` | no |
| no streets (`!highway:*`), `limit=10` | no |
| **no streets (`!highway:*`), `limit=20`** | **yes, 1st and 2nd** |
| `tag=place:*` | yes, 1st and 2nd |
| `countrycodes=gb` | yes, 1st and 2nd |

Autocomplete ranks all prefix matches by importance and documents no boost for exact name matches. Streets, POIs and bigger towns starting with "Dron" fill the slots before the two tiny hamlets get in. A longer prefix with fewer matches (`Tullibard`, `Airnt`) still finds its hamlet first.

**Decided:** inside the Perth hub, the country restriction applies in every form, including signup and edit profile. The branch currently skips it there.

**Open: the global search (not yet decided, medium priority).** Dron mattered to users in Perth & Kinross before. The options:
- **Different search behaviour per usage, as on master.** For example, filters (browse, event calendar) exclude streets (`!highway:*`) and request `limit=20`; that brought both Drons to the top in the live check. This goes back on the simplification that every location search behaves the same.
- **Accept it.** Short names of small places are only found once the user types more (`Dron Perth` works), or inside the Perth hub.

**Open:** whether location hubs (not only Perth) also restrict forms to the hub's country. Against it: an organization in a hub couldn't create a project in another country. The alternative is that the user types more (`Dron Perth` works).

Master's hamlet tests only cover the display name, not being found. Add a test that a hamlet result reaches the dropdown.

### 2. [Scope] The naming of areas changed

The issue says: "Out of scope: Changes to the name we display, keep the current location to name logic". The branch introduces new rules for areas, in the frontend (`getDisplayLocationFromAutocompleteArea`) and in the backend (`format_location_name` with `autocomplete_naming`), and a command to rename all existing locations.

**Was there a technical reason?** Partly. `/autocomplete` puts a place's own name only in `address.name`, not under its type (`village`, `town`, `suburb`, `county`) as `/search` does. `normalizecity=1` copies the place or its parent municipality into `city`. Master's builder run unchanged on autocomplete data gives wrong names:

| Place | master builder on `/search` (today) | master builder on `/autocomplete` |
|---|---|---|
| Erlangen | Erlangen, Deutschland | Bayern (state), Deutschland |
| Herbolzheim (Neudenau) | Herbolzheim, Neudenau, Deutschland | Neudenau, Deutschland |
| Kreuzberg (Berlin) | Kreuzberg, Berlin, Deutschland | Berlin, Deutschland |
| Kassel Hauptbahnhof | Kassel Hauptbahnhof, Franz-Ulrich-Straße, Kassel, … | Franz-Ulrich-Straße, Kassel, … |

But a small adapter was enough to keep master's rules. It puts `address.name` back under the result's type and drops the `city` added by `normalizecity`. With it, master's unchanged builder gave the old name for **12 of 18** sampled areas. The other 6 differ because LocationIQ's data differs (another parent unit, missing `municipality`/`city_district`, "Perth" instead of "Perth County"), not because of the rules.

The branch goes further and changes the format itself:
- a middle part for every city ("Potsdam, Brandenburg, Deutschland" instead of "Potsdam, Deutschland");
- four parts for districts ("Junkersdorf, Köln, Nordrhein-Westfalen, Deutschland");
- postcode areas named after their district or town.

Once `rebuild_location_names` runs, most location names on the platform change.

**Comparison on production data.** Both options change some names, so the stored names were compared with both rule sets:
- data: the 1,762 locations of a recent production copy, with fresh Nominatim `/lookup` data in de and en (the data the backend builds names from);
- builders: master's and the branch's backend builders, run as plain functions, with no database writes.

Results for the 2,850 area names (each location counts once per language):

| Comparison | Same | Changed |
|---|---|---|
| Stored today vs **master's rules** on fresh data | **93.9%** | 6.1% |
| Stored today vs **the branch's rules** | 36.2% | **63.8%** |
| Master's rules vs the branch's rules (same data) | 34.6% | 65.4% (62.9 points: an added middle part) |

- **Master's rules are stable.** They reproduce 94% of today's names. The other 6% are changes in the OSM data, and would happen with either option.
- **The branch's rules change about two thirds of all area names**, mostly by adding a part: "Erlangen, Deutschland" → "Erlangen, Bayern, Deutschland", "Lüneburg, Deutschland" → "Lüneburg, Landkreis Lüneburg, Deutschland". These are the names every page shows.
- **The new rules also produce worse names** (examples from a sample, not counted):
  - the wrong place: "Altona, Hamburg" → "Ottensen, Hamburg"; postcode areas "Marl" → "Hüls-Süd, Marl"; "Tralee" → "Tralee Rural ED, Tralee";
  - noise in the middle part: "Mardan, ضلع مردان, Pakistan", "Poole, Bournemouth, Christchurch and Poole, England", "Villiersdorp, Theewaterskloof Local Municipality, Westkap, Südafrika".
- Not compared: 9 rows without an OSM key (including Global) and 14 OSM objects Nominatim no longer knows.

**Recommendation:** keep master's rules, as the issue asks, with the adapter for autocomplete data (finding 4). Only about 6% of names change, and only because the data changed. The extra context for telling same-named places apart (Herbolzheim) is already in the dropdown's second line; it doesn't need to be in the stored name. If the new rules are chosen anyway, the examples above need fixing first, and the changes have to be documented in the spec and in `doc/architecture.md`.

The full comparison is in `location_name_comparison.csv` and `summary.json`. They contain production data and must not be committed.

### 3. [Medium] Exact locations: a bug on master, worked around instead of fixed

On master, the translation task builds `LocationTranslation.name_translation` with the **area** builder for every location. For an exact location it holds the surrounding area, not the location. Production example, location 4074 (the event `agroforst-pflanzaktion-auf-zimmermanns-biohof`):

| Field | Value |
|---|---|
| `Location.name` | Stabhalterweg 1, Ottoschwanden, Germany |
| `exact_address` | Stabhalterweg 1 |
| `name_translation` (de / en) | **Am Bus, Landkreis Emmendingen, Deutschland / Germany** |

#1971 worked around it for the project serializers. They rebuild the name at read time from `place_name`/`exact_address` + translated city and country (`get_translated_exact_location_name`), so **project and event pages, cards and lists show the correct name.** The visible bug is limited to the readers that bypass that workaround and show `name_translation`:
- **the registration confirmation email** (`send_event_registration_confirmation_to_user`, `LocationName`);
- **the event calendar feed** (`organization/utility/ical_feed.py`).

`/api/get_location/` and profiles, organizations and hubs read it too, but only show it when they share the row with an exact location. Master's forms make that rare. It would become common if every form allowed exact locations.

**Scale (production copy):** for 590 of the 628 exact-location names (94%), the stored translation is the surrounding area, not the location. Example: "Würzburg Altstadt, Würzburg" for "Café Mares, Domerschulstraße 1, Würzburg". 16 have no translation at all. This is a stored-data problem. Fixing it changes nothing on the pages, which already show the full name; it only corrects the email and the calendar feed. Some older rows have a `Location.name` that is only an area ("Kassel, Deutschland") although the row is a station with an address; check those before the rebuild.

The branch adds a second column, `venue_name_translation`, with the correct full name. It makes `get_translated_location_name` read that column for exact locations and leaves `name_translation` as the area name, which then isn't shown anywhere.

**Decided:**
- `name_translation` holds the **full display name**, built the same way as `Location.name`. One display name per language for every location, with no special case when reading.
- `place_name` and `exact_address` stay on `Location`, untranslated, as the source the translated name is built from.
- No `venue_name_translation` column. Remove migration `location/0023` and the #1971 read-time workaround.
- One-time rebuild of `name_translation` for existing exact locations.
- Exact location vs. area is derived from the OSM class, as the branch's `is_concrete_place` already does. It isn't stored as a flag.
- **Terms:** one term, "exact location". Drop "venue" and "concrete place". Once `enableExactLocation` is gone, "exact location" only means the per-result decision.

This is a separate fix on master, independent of the autocomplete (see [Next steps](#next-steps)).

### 4. [High] Names from the client; the frontend as a second source of names

Today (master and branch), the frontend builds the name, and `get_location` stores the payload's `name`, `city`, `state` and `country` unchecked for a new `Location`. The branch adds `save_creator_location_translation`, which also writes the payload's text as the translation in the user's language. It does so for new rows **and for existing, shared rows** that are missing that language. A manipulated request can set the displayed name of a shared location.

The creator translation was meant to show the user's pick right away. Without a translation, every reader already falls back to `Location.name`, so it isn't needed for that. It also gives the creator's language the frontend's name and the other languages the backend's name.

**Decided (agreed direction):**
- **The backend is the only source of names.** With the toggle on, the frontend no longer uses its own name builder. The proxy returns what the UI needs, including our name for each result.
- **On save of a new location,** the backend fetches it by OSM id itself, synchronously and in the page language. The branch already calls `/lookup` for ways and relations, so the same call also returns address and names; nodes now need the call too. From the response it builds the name and the geometry, and creates the `Location` and the `LocationTranslation` in that language. The Celery task adds the other languages. The payload's `name`/`city`/`state`/`country` are ignored. Picking an existing location costs no lookup.
- This also closes the gap between saving and the task finishing.
- Remove `save_creator_location_translation`, the `language_code` parameter in the five save paths, and the task's "fetch only missing languages" logic.
- Not on browse searches: a lookup per search costs API quota without business value.

Known limit: the proxy builds the dropdown name from autocomplete data, the save from `/lookup` data. Both must go through the same builder (via the adapter from finding 2). A few names can still differ where the data differs (e.g. Junkersdorf).

### 5. [Medium] Hub rules belong in the backend; the coverage endpoint can go

The branch splits the hub logic:
- the frontend maps hubs to countries (`HUB_COUNTRY_RESTRICTIONS`, including sub-hub inheritance) and sends `countrycodes`;
- the backend computes the area box from `hub` (filters only, with its own sub-hub inheritance);
- a separate endpoint, `POST /api/hubs/<slug>/location_coverage/`, decides the "outside the hub" info text.

On edit pages that endpoint takes `{entity_type, entity_slug}` and answers for **any** project or organization, drafts included, for any logged-in user. The leak is small (inside/outside only), but it's unchecked.

The info text itself is wanted: forms may pick any location, with a warning when it's outside the hub.

**Decided:**
- The frontend only sends `hub` and its context (`filter` / `entity` / `personal`). Example: `/api/location_autocomplete/?q=Dron&hub=perth&context=entity&accept-language=en`. The backend decides everything else:
  - the country restriction (Perth → `gb`, inherited by sub-hubs), moved out of the frontend into a setting, later possibly a hub field;
  - the area box for filters;
  - an `inside_hub` flag on each result for forms.
- Remove `countrycodes` from the frontend once `hub` covers it, so the restriction and cache key have one source.
- **`inside_hub` replaces the coverage endpoint.** The hub lists accept a location whose stored centre point lies in the hub area. That centre point is the result's `lat`/`lon`, so a point-in-area check gives the lists' answer. The country is compared by `country_code`. The flag is computed per request after the cache, because cached results are shared across hubs. The hub area can be cached per hub, like the viewbox already is.
- **Edit pages** get the saved location's flag from the edit APIs (`EditProjectSerializer`, `EditOrganizationSerializer`), using the same helper. That removes the entity variant and the draft leak.
- What goes:
  - the `location_coverage` endpoint and its throttle;
  - `_resolve_unsaved_geometry` and the extra `/lookup` per selection;
  - the coverage request and stale-response handling in `LocationSearchBar`.
- Keep a parity test against `apply_hub_filter`.
- Who decides whether "Global" is offered while a restriction is active also moves to the backend.

Known difference: a large area whose centre point lies outside the hub but whose polygon lies inside would be flagged "outside" but listed. That's theoretical only.

### 6. [Low] Outline fetch inside the browse filter

`_location_with_outline` (in `get_location_with_range`) fetches a missing outline from Nominatim and writes it to the `Location` during a public GET request. In production only **5** boundary relations lack an outline, none of them used by a project or organization. The case the branch guards against (a second row of the same OSM object under another class) occurs **0** times.

**Decided:** remove it from the GET path. Clean up the 5 rows. New rows already get their outline on save, with the point fallback and a warning.

### 7. Behaviour with the new toggle off

The spec promises master's behaviour with `LOCATIONIQ_REAL_AUTOCOMPLETE` off (AC-25). It isn't. The changes, and what happens to them:

| Change | Decision |
|---|---|
| Legacy dropdown options are objects (right one of two same-named places) | keep: bug fix |
| `filterMode` removed | keep (accepted in the spec) |
| Edit pages for profile and project show the translated name | keep: bug fix |
| Exact-location-aware `get_translated_location_name`; no repeated street name | move into the exact-location fix (finding 3) |
| Outline fetch in the browse filter | remove (finding 6) |
| Creator translation on save | remove (finding 4) |

Update AC-25 in the spec to list the intended bug fixes.

### 8. [Low] Dropdown width

The two-line options wrap, because the dropdown is as wide as the input. `LocationSearchBar` already has `popperMinWidth`, but only `EventCalendarLocationFilter` uses it. **Decided:** a wider dropdown by default (about 360–400px on desktop, input width on mobile), regardless of the toggle, because it's only styling.

---

## Checked and fine

- **Mode resolved once:** in the view and handed to the Celery task (`mode`, `viewbox` kwargs with defaults for messages already queued). A toggle flip can't write a result under the wrong cache prefix.
- **Separate cache keys:** the new mode uses an `ac|` prefix plus the viewbox, so flipping the toggle needs no cache flush.
- **Geometry marker:** results from autocomplete carry a geometry marker, which `get_location` resolves via `/lookup` on save, with a point fallback. Cities are not silently stored as points.
- **Nominatim fallback:** returns the same shape and applies the same exclusion list.
- **Hub viewbox:** cached per slug and invalidated on commit when hubs, their locations or their polygons change. Unknown slugs are not cached. The stored axis order (lat, lon) is handled.
- **Selection by object:** with `isOptionEqualToValue` and stable keys, the right one of two same-named places is selected (the spec's Herbolzheim case).
- **The exact-location rule:** deciding by OSM class (not `place`/`boundary`) is better than master's `place_name` check, which misclassified older village rows.

---

## Next steps

1. **Separate fix on master: exact-location names** (finding 3):
   - `name_translation` = full name;
   - remove the #1971 workaround;
   - one-time rebuild of existing exact locations.

   This fixes the registration confirmation email and the event calendar feed, independent of the autocomplete. Pages don't change.
2. **Separate fix, preferably together with 1: the backend builds the name on save** (finding 4). It touches the same save path and task.
3. **Rework the branch on top of 1 and 2:**
   - remove `venue_name_translation`, the creator translation and the outline fetch;
   - move the hub rules into the backend and replace the coverage endpoint with `inside_hub` (finding 5);
   - Perth `gb` in every form (finding 1);
   - the wider dropdown (finding 8);
   - the hamlet test.
4. **Naming decision** (finding 2): the production comparison favours keeping master's rules (6% of names change instead of 64%). Only if the new rules are chosen anyway does a rebuild of area names follow, documented in the spec.
5. **Open product decisions** (finding 1): different search behaviour per usage vs. accepting that short names of small places need more input; a country restriction for all location hubs in forms.
6. Update the spec to match: AC-25, the decisions above, and the terms ("exact location").

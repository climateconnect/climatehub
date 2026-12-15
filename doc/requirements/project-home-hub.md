# Requirements brief: Project home hub (correct hub context for projects)

**Status**: Draft. Problem and direction agreed with the product owner; decisions in section 11 (D1–D9). The main open item is the Perth & Kinross rule (Q2). No GitHub issue created yet.
**Date**: 2026-12-04
**Stakeholder**: Harald Walker (product owner, maintainer)
**Input**: conversation with Harald, prod data from Grafana (datasource `DF78VaD4k`), code as of `master` 525da4e95.
**Related**: `backend/organization/utility/project.py` (`apply_hub_filter`, `get_common_related_hub`), `frontend/public/lib/appLink.ts` (`appHref`), `frontend/pages/projects/[projectId]/index.tsx`

Evidence tags: **[Confirmed]** stated by the product owner or verified in code and data · **[Assumed]** inference, not validated.

---

## 1. Problem statement

A project page shows whatever hub the URL carries (`?hub=<slug>`), even when the project belongs to a different hub. [Confirmed, code] Navigation keeps the current hub: for example, an organisation with projects in hub A and hub B lists both on its page, and a visitor in hub A who opens the hub B project stays in hub A's branding and context. [Confirmed]

For a visitor this is confusing. For search engines it is worse: crawlers follow the same links, index the hub B project under a hub A URL, and searchers then land on the project in the wrong hub. [Confirmed] There is no canonical URL that says which hub a project belongs to. [Confirmed, code: no `rel="canonical"` anywhere in the frontend]

The platform has no cheap, reliable answer to "which hub does this project belong to?". That answer is needed on the project page and in every list that links to projects.

## 2. Users and stakeholders

| Stakeholder | Goal | Pain today |
|---|---|---|
| **Visitor from search** | Find the project in its local context | Lands in the wrong hub's branding and navigation [Confirmed] |
| **Visitor browsing** (e.g. via an organisation page) | Understand where a project is | Stays in hub A while viewing a hub B project, with no hint [Confirmed] |
| **Hub operators** | Their projects appear under their hub, in search too | Their projects are indexed under other hubs; other hubs' projects appear under theirs [Assumed] |
| **Organisations active in several hubs** | Each project shown in the right place | Their projects are shown under whichever hub the visitor came from [Confirmed] |
| **Maintainers** | One reliable source for a project's hub | Two different, inconsistent sources (`related_hubs` and geography) [Confirmed] |

## 3. Current situation

**How a project relates to a hub today** [Confirmed, code]
- **Location hubs** list their projects **by geography** (`apply_hub_filter`): the project's location is in the same country as the hub's locations, and is one of them or lies within their union. Location is leading.
- **Custom hubs** (only `prio1` today) list projects by `Project.related_hubs`.
- `Project.related_hubs` is set:
  1. automatically on create, from `?hub=` on the share page (`backend/organization/utility/project.py:237`), with any hub type and not visible to the user;
  2. by the "part of PRIO1" checkbox on create and edit (unticking sends `hubUrl=""`, which clears **all** related hubs, `backend/organization/views/project_views.py:1211`);
  3. in the Django admin.
- For location hubs, `related_hubs` therefore only records "created from this hub's page". It does not affect hub listings; it is only used for hub links in notifications (`get_common_related_hub`).
- The project page takes `?hub=` from the URL unchecked and themes the page with it (`frontend/pages/projects/[projectId]/index.tsx:81`). `appHref` adds the current hub to internal links.

**Prod data** (2026-12-04) [Confirmed]
- 1,930 projects (1,850 published); 546 have a related hub. 443 of them are linked to a location hub, 104 to prio1.
- Of the 443 location-hub links, 413 are inside the hub's area, 26 outside, 4 without a location.
- Real distance of the 26 outside (after the lat/lon flip, see section 7): 14 are 0.3–11 km away (neighbouring towns), 5 are Perth outreach events (Edinburgh 22–24 km, Glasgow 45 km), and 7 are 68 km or more away and look wrong (for example Marburg events linked to Kassel, Hamburg linked to Würzburg).
- **Most projects inside a hub's area have no related hub**: 1,281 published projects lie in the areas of 8 location hubs (excluding Mittelfranken), and only 401 (31%) are linked. Of the 880 unlinked, 453 were created before the hub's first link (before it went live), and 427 after (created on the global page). Example Potsdam: 188 in the area, 31 linked.
- Mittelfranken: 296 projects in its area, none linked; Erlangen lies inside it. Mittelfranken is not used (D2), so nesting is not a real case today.
- Perth & Kinross is a location hub, but it shows projects from the whole UK, not only its stored polygon (D5). [Confirmed, product owner] The mechanism is not yet located: the backend filter uses only the Perth & Kinross polygon (Edinburgh and Glasgow count as outside), while the frontend maps `perth` to country `gb` (`frontend/src/components/search/LocationSearchBar.tsx:149`) and Perth has sub-hubs (e.g. `perth_energy`). To verify in the spec phase.
- Hub geometry is small: 9 location hubs, about 5,000 polygon vertices in total.

**Cost of computing the hub from location** [Confirmed, `EXPLAIN ANALYZE` on prod]
- Closest location hub for one project, all hubs: 34 ms. With a country pre-filter and a 25 km range: **8 ms**.
- All ~1,850 published projects in one query: 6 s (~3 ms each).

**Conclusion** [Confirmed with the product owner]: the existing `related_hubs` value is not a usable source for a project's hub. Location is leading, so a project's home hub must be derived from its location.

## 4. Key flows

1. **Arriving from search** with `?hub=A` for a project whose home hub is B (the case that gets indexed today).
2. **Browsing across hubs**: hub A → organisation page → project of hub B.
3. **Other cross-hub links** [Confirmed, product owner and code]:
   - **Organisation page** and **user profile page**: list a member's or organisation's projects across hubs; links carry the current hub.
   - **Inbox notifications** (project deeplinks, recently added): links use the hub the user is currently in (`frontend/src/components/communication/notifications/Notification.tsx`, `?hub=${hubUrl}`).
   - **Notification emails** (mentions etc.): use `get_common_related_hub`, the first hub shared by the project's and the user's `related_hubs`. This inherits the gaps of `related_hubs` for location hubs.
   - **Chat origin links** (`frontend/src/components/communication/chat/Message.tsx`): link to the project without a hub.
   - **Not affected**: similar projects. In a hub context they are filtered to the hub (`SimilarProjects` applies `apply_hub_filter`, `backend/organization/views/project_views.py:2168`).
4. **Hub project list**: today a geometry query on every request.

## 5. Requirements

**R1. Every project has a stored home hub, derived from its location.** [Confirmed direction]
- Computed when a project is created or its location changes, not on read.
- Rule: the location hub whose area contains the project, using the same test as the hub's project list (`apply_hub_filter`); otherwise none. No range for nearby projects (D3): the home hub must agree with what the hub page shows.
- Must respect Perth & Kinross showing UK-wide projects (D5, Q2).
- Recomputed for affected projects when a hub's area changes (hub created, hub locations added or removed, polygon changed).
- Only location hubs. Custom hubs (prio1) keep using `related_hubs` and the PRIO1 flag (D4). `related_hubs` is not repurposed.

**R2. The project page declares its canonical URL** with the home hub: `/projects/<slug>?hub=<home hub>`, or without `?hub=` when there is no home hub. Applies regardless of which `?hub=` the visitor arrived with.
- **Hidden hubs**: when the home hub is not launched yet (`importance` 0), the canonical URL leaves out `?hub=`, as if there were no home hub. Once the hub is launched, the canonical includes it. [Confirmed, product owner] Organisations add content to a hub before its official launch; the project content is not secret (it is reachable without hub context), only the hub must not appear in search before launch.
- Decide this when the page is rendered, not when the home hub is stored, so launching a hub needs no recompute.
- Context: branch `feat/dont-index-hidden-hubs` adds `noindex` only to pages under `/hubs/<slug>/…`. Project, organisation and profile pages opened with `?hub=<hidden hub>` (from `appHref` links, share buttons, notifications) stay indexable, and crawlers find them by following links on the hidden hub's pages (`noindex` does not stop link following). [Confirmed, code]

**R3. Links to a project carry the project's home hub**, not the current hub, on surfaces that list or link projects across hubs: organisation page, user profile page, inbox notification deeplinks (flow 3). The API returns the home hub with each project in those lists. Notification emails and chat origin links should use the home hub too (Q4).

**R4. The visitor understands a hub switch.** When a link leads into another hub, this is visible. How is a design decision for the spec phase (D6); one idea is showing the project's hub on the project card. This is a small corner case: mostly Climate Connect's own projects appear across hubs (D7).

**R5. (Optional, later) Hub project lists use the stored home hub** instead of the geometry query, once the results are checked to match today's listings.

**Out of scope for now**
- Redirecting on a hub mismatch. With R2 and R3, wrong-hub URLs stop being created and are no longer chosen by search engines. A redirect would change internal navigation too, and redirecting only bots or external visitors depends on the referrer and comes close to cloaking. Revisit if R2 proves insufficient.
- Cleaning up existing `related_hubs` values for location hubs.
- Fixing the "untick PRIO1 clears all related hubs" bug (separate issue, see section 9).

## 6. Success criteria

- Every published project with a location inside or near a location hub has a home hub; spot check against the geography filter shows no differences (R1).
- Project pages emit a canonical URL with the home hub (R2).
- From an organisation page, a project of another hub opens in its own hub (R3).
- Over the following weeks, Google Search Console shows project URLs indexed with their home hub. [Assumed: measurable via Search Console]

## 7. Constraints

- **Lat/lon are stored swapped** (`Point(lat, lon)`, `location/utility.py`). Containment checks are unaffected, but distances need `ST_FlipCoordinates`; otherwise east–west distances come out about 1.5× too large in Germany and 1.8× in Scotland. [Confirmed]
- **Nested hubs** (Erlangen inside Mittelfranken) exist in data, but Mittelfranken is unused (D2). If two location hubs ever overlap, the rule must be decided then. [Confirmed]
- **Perth & Kinross** shows UK-wide projects although its area is Perth & Kinross (D5). [Confirmed]
- A project's location can be online or missing; those projects have no home hub. [Confirmed]
- Canonical is a strong hint to search engines, not a directive; re-indexing takes time. [Assumed]

## 8. Assumptions and risks

- [Assumed] Showing projects of other hubs with a hub switch is acceptable to hub operators (it is what the visitor expects from a search).
- [Accepted] Projects just outside a hub's area (14 projects at 0.3–11 km) get no home hub. They are already not shown on the hub page today (D3). The data for a possible later range: a gap between 11 km (neighbours), 22–45 km (Perth outreach) and 68 km+ (mistakes).
- [Risk] If a hub's area is edited and the recompute is missed, home hubs go stale silently.

## 9. Related findings (separate issues)

- Unticking "part of PRIO1" clears all `related_hubs` on the project, including location hubs (`project_views.py:1211`).
- 7 projects are linked to a location hub 68 km+ away, and one location looks geocoded wrongly ("Riegel - Roholń", shown 570 km from the Emmendingen hub although Riegel is in that district).

## 10. Open questions (ranked by scope impact)

- ~~Q1. Which pages need the change (R3)?~~ Answered: organisation page, user profile page, inbox notification deeplinks; similar projects is not affected (D9). Notification emails and chat origin links found in code, see Q4.
- **Q2. Perth & Kinross**: how does Perth show UK-wide projects today, and what should a UK project's home hub be: Perth, or none? Example: a project in Manchester shown on the Perth hub page. Without an answer, R1 and R2 either miss Perth's UK projects or attribute them inconsistently.
- **Q3. Manual override**: should organisers or admins be able to set a project's hub manually, or is location always leading? Low priority.
- **Q4. Notification emails and chat links**: should emails (today `get_common_related_hub`) and chat origin links (today no hub) also use the home hub? Likely yes for emails, since search engines don't index them but users land in the wrong or no hub.
- **Q5. Hidden home hub in links (R3)**: when a project's home hub is not launched yet, should links from organisation pages, profiles and notifications still carry it? Carrying it leads visitors (and crawlers) into an unlaunched hub; leaving it out means the link carries no hub until launch. Related: organisation and profile pages opened with `?hub=<hidden hub>` have the same indexing gap as project pages (R2), but they are outside this brief.

## 11. Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Store a home hub per project, derived from location; do not reuse `related_hubs`. | Location is leading for hub pages; `related_hubs` only records the creation page (31% coverage). |
| D2 | Ignore nested hubs. | Mittelfranken (which contains Erlangen) is not used. |
| D3 | No range for nearby projects. | Not a feature today; projects just outside are already not shown on the hub page. |
| D4 | Custom hubs (prio1) out of scope. | They are custom hubs with their own PRIO1 flag. |
| D5 | Perth & Kinross is an exception: a location hub that shows UK-wide projects. Any solution must account for it. | Product owner. |
| D6 | The hub-switch UX (R4) is a design decision for the spec phase. | Product owner. |
| D7 | Cross-hub navigation is a small corner case, mostly Climate Connect's own projects. A hub label on the project card is one option. | Product owner. |
| D8 | No redirect on hub mismatch for now. | Canonical plus correct links avoid creating wrong-hub URLs; a redirect affects internal navigation and risks cloaking. |
| D9 | R3 covers organisation page, user profile page and inbox notification deeplinks. Similar projects is excluded. | Similar projects are already filtered to the current hub. |

## 11. Draft GitHub issue

### Show projects in their own hub (home hub + canonical URL)

**Problem**
A project page uses the hub from the URL (`?hub=`). When a visitor (or a search engine crawler) reaches a hub B project from hub A, for example through an organisation page, the project is shown and indexed under hub A. Searchers then land on it in the wrong hub.

**Proposal**
1. Store a home hub per project, derived from its location (the location hub whose area contains it, same test as the hub page). Compute on create and on location change; recompute when a hub's area changes. Do not reuse `related_hubs`. Custom hubs (prio1) are out of scope. Perth & Kinross shows UK-wide projects and needs a rule.
2. Emit `rel="canonical"` on project pages with the home hub.
3. Return the home hub with projects in cross-hub lists and use it for the link: organisation page, user profile page, inbox notification deeplinks.

**Open decisions**: Perth & Kinross UK-wide rule, list of affected pages, hub switch UX (see `doc/requirements/project-home-hub.md`, sections 10 and 11).

**Acceptance criteria**
- [ ] Published projects inside or near a location hub have a home hub; it matches the hub's geography filter.
- [ ] Project page has a canonical URL with the home hub, independent of the `?hub=` it was opened with. If the home hub is not launched yet (importance 0), the canonical URL has no `?hub=`.
- [ ] A project of hub B linked from an organisation page, a user profile page or an inbox notification opens in hub B.
- [ ] Editing a hub's locations updates the home hub of affected projects.

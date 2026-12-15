# Requirements brief: consent-free platform analytics replacing Google Analytics

**Status**: Draft. Direction: combine a privacy-friendly analytics tool (A) with our own tracking data (B). No decision on tool, hosting or architecture yet; section 6.1 describes a promising Umami variant. Open questions in section 9. No GitHub issue created yet.
**Date**: 2026-12-15
**Stakeholder**: Harald Walker (product owner, maintainer)
**Input**: conversations with Harald on 2026-12-15 about hub reporting and platform analytics; code as of `master` f4573e89d.
**Related**: `frontend/pages/_app.tsx` (GA initialisation), `frontend/src/utils/analytics.ts` (event helper), `doc/mosy/metrics/analytics_events.md` (event catalogue and GA funnels), `frontend/src/components/general/CookieBanner.tsx`, `frontend/src/components/account/SettingsPage.tsx` (cookie settings), `frontend/public/lib/cookieOperations.ts`, `frontend/next.config.js` (shortlink redirects with UTM parameters), `doc/requirements/project-home-hub.md`, `frontend/src/components/shareContent/useCreateShareRecord.ts` (example of backend-side tracking)

---

## 1. Problem

Like any organisation running a platform, we need to know and understand how Climate Connect is used: which pages and features people use, how usage develops over time, where visitors come from, and where they drop out of flows such as sign-up or event registration. A concrete need is hub reporting: we report to each climate hub how it is doing, and one part of that report is page visits.

All of this relies on Google Analytics (GA) today, which only tracks visitors who accept statistics cookies. Many visitors choose "necessary only", so GA covers only part of the audience. Reports need an assumed correction factor, which is guesswork and hard to compare between hubs and over time.

Cookieless GA (Consent Mode v2, advanced) is not a way out: German data protection authorities consider it consent-requiring as well (§ 25 TDDDG, data transfer to Google).

## 2. Goal

Replace GA with analytics that cover all visitors without consent, and ideally remove the cookie banner.

The new setup must provide:

- **Typical web analytics, similar to GA:** page views, daily unique visitors, top pages, entry and exit pages, referrers, UTM campaigns (our shortlink redirects in `next.config.js` use them), countries, devices and browsers, trends over time.
- **Custom events and funnels:** the existing GA event tracking (auth funnel, event registration funnel, field-level drop-off; see `analytics_events.md`) rewritten for the new setup, with funnels still analysable.
- **Exact hub attribution:** not only `/hubs/<slug>` pages, but also projects, organisations and events belonging to a hub.
- **Breakdown by page type:** hubs, projects, organisations, events, profiles, other.
- **Guest vs member** distinction.
- **Coverage of all visitors**, without consent, storing no personally identifiable data.
- **Reasonable bot filtering.**
- **One official source** for usage numbers, including hub reports.

## 3. Direction: combine A and B

Neither option alone gives us everything:

- **A, an analytics tool** (Matomo, Plausible or Umami, without cookies): mature dashboards, referrers, UTM, devices, countries, funnels, bot filtering. Its weak point is that it only knows URLs, so it can't tell which hub a project belongs to.
- **B, our own backend**: knows the hub, project, organisation and event behind every page view, and keeps the data next to our other data. Its weak point is that building GA-style dashboards ourselves would be a lot of work.

We combine them through a backend proxy:

```
browser ──beacon──▶ our API (/api/analytics/…)
                     ├─ bot filter, daily visitor hash
                     ├─ enrich: hub, page_type, object_id, guest|member
                     ├─▶ forward to analytics tool (server-side tracking API)   [A]
                     └─▶ raw log → Celery → period aggregates in Postgres       [B]
```

- **Frontend:** a small beacon for page views and custom events. No third-party script and no third-party request from the browser.
- **Backend (Django, or a Next.js API route, see 6.1):** filters bots, computes the daily visitor hash (5.3), adds hub and page context, then forwards the event to the tool and updates our own aggregates.
- **Analytics tool (A):** used for day-to-day analytics, funnels and campaign reports, with hub and page type available as custom dimensions/properties.
- **Own aggregates (B):** used for hub reports and for combining usage with platform data (projects created, members, shares, event registrations) in the Grafana production dashboards.

Benefits of the proxy:
- Exact hub attribution in the tool as well.
- Not blocked by ad blockers.
- We decide exactly which data leaves our system, which makes the DPO assessment simpler.
- If we switch tools later, only the forwarding code changes.

How much of B is needed beyond the forwarding is open (9.2): if the tool's API gives us everything hub reports need, our own aggregates might be limited to a small table or dropped.

## 4. Constraints and accepted limitations

- **Nothing stored on the device** (no cookie, no localStorage ID) for analytics, so § 25 TDDDG does not apply.
- **No persistent visitor identifier** (no cookie, device ID or user ID). Unique visitors are counted with a hash whose salt rotates regularly, so uniques are only exact within one salt period. The period is a design choice, not a fixed requirement: section 5.3 proposes daily; Umami (6.1) rotates monthly as far as we know. Uniques over longer periods and returning-visitor rates are not available.
- **Funnels work within one salt period (or session).** Flows spanning a salt rotation can't be linked per visitor. Where needed, use backend data for those steps.
- **Bot filtering is best effort.** Numbers won't match GA exactly.
- **Logged-in users:** no user ID is sent to the tool, and only aggregates are stored. No per-person browsing history.
- **Legal basis** is legitimate interest. The DPO must confirm before go-live.

## 5. Shared mechanisms

### 5.1 Counting from the browser

A page view is counted by a beacon sent from the frontend after the page has rendered (including client-side navigations), not by counting server-side renders. Crawlers that don't execute JavaScript are excluded automatically.

### 5.2 Bot filtering

- Drop requests with a known bot user agent (maintained list, e.g. the `isbot` package) or without a user agent.
- Rate limit per visitor hash (e.g. ignore more than N events per minute).
- The tool's own bot filtering applies on top.

### 5.3 Unique visitors without identifiers (proposed approach)

A daily salt is one possible design, not a hard requirement. A longer period (e.g. monthly, as Umami does) gives more useful unique visitor numbers; the DPO should confirm the chosen period.

`visitor_hash = hash(daily_salt + IP + user_agent + site)`

- The salt is random and rotated every day; the old salt is deleted.
- The hash is never stored beyond the day. After rotation it can't be linked back to a person or across days.
- This is the approach Plausible and Matomo (cookieless mode) use.
- With the proxy we either forward IP and user agent so the tool computes its own hash, or pass our hash as the visitor ID (Matomo supports this). Prefer passing our hash, so no IP address leaves our system.

### 5.4 Custom events

- Rewrite `trackAuthEvent`, `trackFieldEvent` and the event registration tracking in `frontend/src/utils/analytics.ts` to send events to our beacon endpoint instead of `ReactGA`.
- Keep the event names and parameters from `analytics_events.md` where possible, so the catalogue stays valid.
- Update `analytics_events.md`: the tracking architecture section (currently "GA4 custom events, optional backend proxy to the GA4 Measurement Protocol"), and the funnel instructions for the new tool.
- Session context for funnels: use the daily visitor hash, or a short-lived in-memory session ID per page load sequence (not stored on the device).

### 5.5 Raw events, aggregation and retention

Agreed: per-object aggregates per day, week and month, kept indefinitely. The raw log details below are a proposal for the case where we keep raw events ourselves; with Umami (6.1), its own data retention options or a cleanup job take this role.

Follow the existing pattern of the location autocomplete log (`AutocompleteRequestLog` → `AutocompletePeriodStats` in `backend/location/models.py`):

- **Short-lived raw log:** each page view or custom event is written as a lightweight row (timestamp, event name, page type, object id, hub, guest/member, daily visitor hash). No IP address, user agent or user ID is stored.
- **Periodic Celery task** reads unprocessed rows and updates aggregates per period: **day, ISO week and calendar month**. Rows are marked as processed.
- **Raw rows are deleted after a few days** (the location log uses 7 days). The daily visitor hash disappears with them.
- **Aggregates per object:** one row per `(period_type, period_key, event/page_type, object_id, visitor_type)` with counts, plus the hub. This lets us identify popular projects, organisations, events and profiles over time, not only hub totals.
- **Aggregates are kept indefinitely.** They contain no personal data.
- **Unique visitors are only exact within one salt period.** With a daily salt, weekly and monthly rows can only hold sums of daily uniques; with a monthly salt, monthly uniques are exact. Views and event counts sum up correctly.
- **Storage is not a concern:** with about 5K users and fewer than 2K projects, plus organisations, events and hubs, the upper bound is a few thousand aggregate rows per day, and in practice far fewer, since only objects that were viewed get a row.
- No Redis buffering needed at our scale; add it only if write load on the raw log becomes a problem.

## 6. Analytics tool: hosted or self-hosted

All candidates can run without cookies and accept server-side events.

| | Matomo | Plausible | Umami |
|---|---|---|---|
| **Hosted (EU)** | Matomo Cloud (InnoCraft), EU hosting | Plausible Cloud, hosted in Germany (Hetzner) | Umami Cloud; EU data location and DPA to verify |
| **Self-hosted stack** | PHP 8 + MySQL/MariaDB (no Postgres) + web server + cron for report archiving | Elixir + Postgres + ClickHouse (docker-compose, 3 services) | Node.js + Postgres (one container) |
| **Resources (self-hosted)** | Moderate | Heavier, ClickHouse wants 2–4 GB RAM | Small, about 1 GB RAM |
| **Licence** | GPL | AGPL | MIT |
| **Cookieless** | Must be configured (`disableCookies`, IP anonymisation, no user ID) | By default | By default |
| **Custom data (hub, page type)** | Custom dimensions | Custom properties | Event data / properties |
| **Funnels** | Yes (funnels feature; premium plugin on-premise) | Yes (funnels, on business plans) | Yes (funnels/journeys) |
| **Server-side API** | HTTP Tracking API | Events API | `/api/send` |
| **Strength** | Closest to GA (funnels, segments, goals, campaign reports) | Simplest, clean dashboards | Lightest to self-host |

Self-hosting additionally needs: a subdomain with TLS, backups, updates, uptime monitoring and an owner. Candidate location: the new server that runs Grafana (cheapest, but adds load and risk to one machine). Hosted plans are priced by monthly page views or events; compare using our real traffic. Prices and plan features (especially funnels) need checking at decision time.

Preliminary view: **Umami** covers what we need (custom event data for hub and page type, funnels, UTM campaigns, bot filtering) and fits our stack (Next.js, Postgres), so it is the leading candidate; see 6.1. Matomo offers more depth (segments, richer goal and campaign reports) but needs PHP and MySQL/MariaDB, which we don't run. Plausible is simple, but self-hosting needs ClickHouse. To confirm when testing Umami: funnel and report features are sufficient for the auth and event registration analysis.

### 6.1 Variant: Umami self-hosted alongside the frontend, handled entirely in Next.js

Umami fits our stack: it is itself a Next.js app and uses Postgres, both of which we already run. This variant could cover most of A and B without involving the Django API.

**Hosting**
- Umami runs as its own app; it can't be merged into our frontend process. It can run as a **second app on the same Azure App Service plan** as the frontend, at no extra compute cost.
- **Database (decided, if we go with Umami):** Umami gets its **own schema in the production database**, for cost and maintenance reasons (no extra database server, one backup). This also lets Grafana join Umami's tables with ours (e.g. views per project next to project data), which could make our own aggregates (B) largely unnecessary. Current Umami versions support Postgres only and manage their tables via Prisma migrations, so Umami stays strictly in its own schema. To watch: extra load and backup size on the production database.

**Tracking without Django**
1. **Umami tracker served under our own domain:** Next.js rewrites route e.g. `/stats/script.js` and `/stats/collect` to the Umami app (Umami supports custom script and endpoint names for this). Pages add hub, page type and guest/member as custom event data from the props they already have. Least code.
2. **Next.js API route as proxy:** our own route filters bots, enriches events and forwards them to Umami's `/api/send`, passing on client IP and user agent so Umami can compute its session hash. More control, more code.

Either way, hub attribution needs pages to know their hub. Project and organisation pages mostly do; the project home hub work (`project-home-hub.md`) would make this consistent.

**What Umami already covers**
- Cookieless; built-in bot filtering (`isbot`).
- No IP addresses stored; per session it stores country, device, browser, OS, language.
- Custom events with data, UTM campaigns, funnels, user journeys, goals: enough to replace the GA events in `analytics_events.md`.
- Session hash with a rotating salt (monthly, as far as we know), so monthly unique visitors would be available.

**To verify**
- Salt rotation period and how the session ID is computed (for the DPO).
- Data retention: whether Umami offers built-in retention or a cleanup/cron mechanism for old raw events, or whether we add our own job (see 5.5).
- Funnel and report features in the self-hosted version.
- Load impact on the production database.

## 7. Removing GA and the cookie banner

Replacing GA is in scope. Once nothing needs consent anymore, the cookie banner and consent handling become obsolete. Only necessary cookies remain (`auth_token`, `csrftoken`, the environment cookie, `hideInfo`), which need no consent, just a mention in the privacy policy. This removes friction for every new visitor.

Steps and preconditions:

1. New tracking live, and custom events rewritten (5.4).
2. Run GA and the new setup in parallel for a period, to compare and calibrate (GA numbers will be lower, since they only cover consenting visitors).
3. Remove `react-ga4`, the GA initialisation in `_app.tsx` and all `ReactGA` usage (about 14 files).
4. Check the remaining third-party requests with the DPO:
   - YouTube embeds use `youtube-nocookie.com` (chat messages and rich text already do), but still load content from Google. Confirm whether that's acceptable or a click-to-load placeholder is needed.
   - Webflow-hosted content and assets.
   - OpenStreetMap Nominatim (location search sends the typed query from the browser).
   - Sentry (already configured for data minimisation, no session replay).
5. Remove the cookie banner, the consent cookies (`acceptedNecessary`, `acceptedStatistics`), `removeUnnecesaryCookies` and the cookie section of the settings page.
6. Update the privacy policy.

How far we get depends on the chosen tool and the DPO's assessment. If any third-party service still needs consent, a reduced banner (or click-to-load for that service) remains.

## 8. Out of scope

- Cookieless GA / Consent Mode advanced.
- Persistent visitor identifiers (cookies, device IDs, user IDs sent to the analytics tool).
- Per-user browsing history for logged-in members.
- Migrating or backfilling historic GA data.

## 9. Open questions

1. **Tool and hosting:** Matomo, Plausible or Umami; hosted (EU) or self-hosted; who owns it; budget.
2. **Scope of B:** partly decided: we keep per-object aggregates in our own database (5.5), since per-project/organisation/event numbers are needed regardless of the tool. Open: whether hub reports come entirely from our data or partly from the tool.
3. **Report contents:** which numbers do hub reports need exactly (views, daily uniques, per page type, top projects, guest vs member, campaigns)? Who receives them, and how often?
4. **Attribution rules:** does a project view count for its home hub only, or also for related hubs? How are organisations and events attributed? Depends on `project-home-hub.md`.
5. **Funnels without cross-day identity:** are funnels within a day/session enough for the auth and event registration analysis?
6. **DPO sign-off:** legitimate interest for the hash-based unique visitor counting and its salt period, what we forward to the tool, the data processing agreement (if hosted), remaining third-party requests, privacy policy text.
7. **Transition:** length of the parallel run with GA; how to present the switch of data source in reports.
8. **Bot filter threshold:** what rate limit, and do we exclude internal/team traffic?
9. **Retention in the analytics tool:** configure it to match 5.5 where possible (short raw event retention, aggregated reports kept). What do the candidate tools support? (Our own data: decided, see 5.5.)
10. **Umami variant (6.1):** tracker under our domain or Next.js API route proxy? Do all relevant pages know their hub?

# Requirements brief: Rich-text "About" section for organisations

**Status**: Almost ready for the spec phase. Decisions D1–D12 made (section 9); the limit value (Q4) is open, and Q3 can be decided in the spec.
**Date**: 2026-12-01
**Stakeholder**: Harald Walker (product owner, maintainer)
**Issue**: [#2435 Rich-text editor for the organisation "About" section](https://github.com/climateconnect/climatehub/issues/2435)
**Input**: code as of `master` d22dabe67; the project description precedent: PR #2107 "Rich text editor for project description" (spec `20260701_0937_project_description_tiptap.md`, removed in ef674bb2b), #2113, #2118, #2363/#2375 (full description), #2379, #2400 (images in the project description, spec `20260708_1302_rich_text_image_support.md`, removed in 228138cab).

Evidence tags: **[Confirmed]** verified in code or stated by the product owner · **[Assumed]** inference, not validated.

---

## 1. User story

**As an** organisation admin,
**I want to** write my organisation's "About" text with the same rich-text editor as a project description (bold, italic, lists, links, YouTube videos, images),
**so that** visitors get a readable, well-structured picture of who we are and what we do, instead of a wall of plain text.

**As a** visitor of an organisation page,
**I want to** read a formatted About section that looks like a project description,
**so that** I can quickly understand the organisation and decide to follow, contact or join it.

## 2. Problem statement

Projects got a Tiptap rich-text description in July 2026 (#2107) and images in November 2026 (#2400). The organisation About section is still a plain-text box. [Confirmed, code] The two most prominent long texts on the platform therefore look and behave differently:

- Organisations can't format their text: no paragraphs with structure, no lists, no bold, no links with labels.
- Bare URLs are autolinked, but YouTube links are **not** embedded (`DetailledDescription` calls `MessageContent` without `renderYoutubeVideos`). Projects can embed any number of videos.
- No images, while projects can add them.
- The About text has **no length limit** anywhere (model, API, or form). [Confirmed, code] Projects have 4 000 text characters.

## 3. Current situation [Confirmed, code]

**Backend**
- `Organization.about` (`backend/organization/models/organization.py:132`): `TextField(null=True, blank=True)`, no `max_length`.
- `OrganizationTranslation.about_translation` (`backend/organization/models/translations.py:123`).
- Create: `organization_views.py:377` (texts for DeepL) and `:472` (`fields_to_set`). Edit: `pass_through_params` at `:747`, `items_to_translate` at `:830`. No sanitising, no length validation.
- Read: `OrganizationSerializer.about` / `EditOrganizationSerializer.get_about` (`serializers/organization.py:70, 193, 217`); translation fallback in `utility/organization.py:85–95`; `OrganizationTranslationSerializer` exposes `about_translation`.
- `management/commands/organization_translation.py:39` writes `org_translation.about` (an attribute that doesn't exist), so the batch command silently drops About translations. Pre-existing bug, outside this story (see open item 7).
- No other readers: About is not used in emails, search, sitemap or ICS. [Confirmed, grep]

**Frontend**
- The org page and the create/edit forms use the shared account components, driven by `public/data/organization_info_metadata.ts` (`about` has `type: "detailled_description"`).
- Edit and create (`EditOrganizationRoot` → `EditAccountPage`, `EnterDetailledOrganizationInfo` → `EditAccountPage`): `DetailledDescriptionInput.tsx` is an MUI `TextField multiline rows={9}`, no counter or limit.
- Display (`AccountPage.tsx:589`): `DetailledDescription.tsx` → `MessageContent` (line split, linkify, no YouTube). Shown in full, no collapse.
- Translations: `textsToTranslate` entry `info.about` (rows 9, no `richText` flag) in `EditOrganizationRoot.tsx:270` and `pages/createorganization.tsx:510`; `translationOperations.ts:33` maps `about_translation`.
- `detailled_description` is used only by organisations. User profiles use `bio`. So changing these components affects organisations only. [Confirmed, grep]

**Building blocks that already exist from the project work** [Confirmed, code]

| Building block | Where | Re-use for organisations |
|---|---|---|
| Tiptap editor with toolbar, YouTube dialog, image button, character counter | `frontend/src/components/editProject/ProjectDescriptionEditor.tsx` | Yes. Name and location are project-specific; probably generalise (see open item 5) |
| Image upload, image node, sizes | `frontend/src/components/richText/*` | Yes, built for reuse (image spec D3) |
| Display styles (WYSIWYG, YouTube 16:9, image sizes) | `ProjectContent.tsx`, `richTextImageStyles.ts` | Yes, needs extracting into a shared display component |
| HTML sanitising allowlist (incl. YouTube iframe filter, image filter) | `backend/climateconnect_api/utility/html.py`, `rich_text_image_html.py` | Yes |
| DeepL HTML translation (`is_html`, `html_keys` on `/api/translate_many/`) | `climateconnect_api/utility/translation.py`, `TranslateTexts.tsx` (`richText` flag) | Yes |
| Rich-text translation block in the translation step | `TranslateTexts.tsx:409` | Yes, set `richText: true` |
| Legacy plain text → Tiptap HTML conversion + idempotent command with `--dry-run` | `organization/utility/legacy_description_to_tiptap.py`, `migrate_descriptions_to_tiptap(_v2)` | Converter yes; needs an org variant of the command |
| `RichTextImage` (owned by the user) + `RichTextImageUsage` (nullable FK per entity, field choice) | `climateconnect_api/models/rich_text_image.py` | Needs an `organization` FK, a new field choice, and updated constraints. Designed for this ("Later entity types add their FK here", image spec D19) |
| Image linking rule: an image may be added if the saving user owns it or it is already used in that entity | rich-text image backend | Same rule, with organisation admins in place of project admins |

### 3a. Production data [Confirmed, data, 2026-12-01]

Queried through Grafana (prod PostgreSQL). Aggregates only; SQL in the appendix.

**Organisation About texts**

| Metric | Value |
|---|---|
| Organisations (published) | 658 (654) |
| With an About text | **414 (63 %)**, source language 211 German, 203 English |
| Length (characters) of non-empty texts | median 671, average 876, p90 1 730, p99 3 943, max 7 804 |
| Length buckets | 1–500: 150 · 501–1 000: 142 · 1 001–2 000: 90 · 2 001–4 000: 28 · **over 4 000: 4** (over 3 000: 14) |
| Try to structure the text today | line breaks: **275 (66 %)**, blank-line paragraphs: 206 (50 %), list-like lines (`-`, `*`, `•`, `1.`): 36 (9 %) |
| Contain a URL / an email address | 46 / 31 |
| Contain a YouTube URL (shown as a plain link today) | 4 |
| Contain HTML-like text (`<tag>`) / legacy mentions | 0 / 0 |
| Translations with an About text | 422, of which 28 manual; 5 longer than 4 000 (max 8 763); 4 with a YouTube URL |
| Activity, last 12 months | 113 new organisations (57 with About); 80 organisations with About were updated (`updated_at`, any field) |

**Project descriptions, for comparison** (projects created since the Tiptap release on 2026-07-08, 235 with a description)

| Uses | Projects | Share |
|---|---|---|
| Any formatting (bold, italic, list, link, YouTube or image) | 146 | **62 %** |
| Bold | 108 | 46 % |
| Links | 93 | 40 % |
| Lists | 29 | 12 % |
| YouTube embeds | 0 | 0 % |
| Images (released 2026-11-23, 8 days ago) | 3 | – |
| Over 4 000 text characters | 0 | 0 % |

All projects (1 683 with a description) have 113 YouTube embeds, almost all from the conversion of old plain-text links. [Confirmed, data]

**What this tells us**
- **Demand for structure is real.** Two thirds of org texts already use line breaks and half use paragraphs, but they render as one block of text with breaks. 62 % of new project descriptions use formatting when they can.
- **A 4 000-character limit would fit** 99 % of org texts. Only 4 sources and 5 translations are longer; the longest source is 7 804.
- **YouTube is a minor need.** Only 4 orgs have a YouTube link, and no new project has used the YouTube button. It comes with the shared editor at no extra cost, so it isn't a reason for or against the feature.
- **Images: too early to tell.** 3 uses in the first 8 days for projects.
- **Conversion risk is low.** No HTML-like text, no mentions; 46 URLs and 31 email addresses need autolinking, 4 YouTube links become embeds.

## 4. Goal and success criteria

- Organisation admins can create and edit the About text with the same editor as project descriptions, in both the create flow and the edit flow.
- The org page renders the About text exactly as it looks in the editor (WYSIWYG), including YouTube videos and images, on mobile and desktop.
- Auto-translation (DeepL) keeps formatting, videos and images; manual translations use the same editor.
- All existing About texts are converted without losing content; links stay links, and YouTube URLs become embeds.
- The look, limits and behaviour are the same as for project descriptions, unless a decision below says otherwise.

## 5. Functional requirements

| # | Requirement |
|---|---|
| F1 | Replace the About text field in the organisation create flow and edit flow with the shared rich-text editor (same toolbar as projects: bold, italic, bullet list, numbered list, link, YouTube, image). |
| F2 | Show a character counter that counts text only (not markup). Enforce the limit in the backend and show it in the frontend (D3, Q4). |
| F3 | Store the About text as sanitised HTML; the server sanitises on create, edit and manual translation, with the project description allowlist. |
| F4 | Render the HTML on the organisation page in a shared display component with the project description styles; show it in full (no collapse, like projects since #2363). |
| F5 | Translate the About text with DeepL in HTML mode on create and edit. The translation forms in the create and edit flows show the rich-text editor for source and target (D9). |
| F6 | Images in the About text work like in project descriptions: upload, sizes, variants, alt text, usage tracking. Usage is recorded as a new organisation usage (D6). |
| F7 | A management command converts all existing About texts and their translations from `about` / `about_translation` into the new HTML columns with the existing v2 converter (D1, D5). It has `--dry-run`, and it can be re-run: with `--deployed-at` it only re-converts rows not edited since the release, without changing `updated_at`. |
| F8 | An empty editor (`<p></p>`) counts as no About text; the org page then shows no About section (as today). |
| F9 | New UI texts in English and German. |
| F10 | A feature toggle switches display, editor and translation editor between the old and the new About, per environment (D12, section 9b). |
| F11 | While the toggle is off, edits made in the old form still reach `about_html` (convert on save, or re-run the conversion before go-live; Q3). |

## 6. Scope

**In scope**: About field of organisations (source and translations); create flow, edit flow, translation step, org page display; data conversion; images and YouTube; Django admin shows the HTML readably (like projects).

**Out of scope**
- `short_description` and `get_involved` stay plain text (short, with 280/250-char limits). [Assumed, confirm]
- Profile bio and other `MessageContent` users (posts, chat, hub quick-info, FAQ).
- Headings, tables, emoji, mentions (not in the project editor either).
- An image library or re-using images across entities (image spec D19).
- Fixing the `organization_translation` command bug (separate issue unless decided otherwise, open item 7).

## 7. Lessons from the project description change

1. **Keeping the legacy column has a clean-up cost.** Projects added `description_html` next to `description` and needed a Phase 5 later (stale readers in ICS, translation command, `parseProject`, `create_new_project` writing both). We keep the same approach for its benefits (D1), so the spec must list every reader of `about` / `about_translation` and switch all of them in one go. The list is short (section 3). Plan the column removal as a follow-up issue from the start.
2. **Run the conversion before the frontend ships.** The display has no plain-text fallback, so the order is backend → convert → frontend (#2107, phase 4).
3. **The first converter needed a v2** (#2118: better line and link handling). The v2 command `migrate_descriptions_to_tiptap_v2` can be re-run safely: with `--deployed-at` it only re-converts rows whose `updated_at` is older than the release, so texts edited in the new editor are never overwritten, and it writes with `.update()` so `updated_at` stays unchanged. The organisation command should work the same way. `Organization` and `OrganizationTranslation` both have `updated_at`. [Confirmed, code] Do a dry run first.
4. **Collapse was dropped later** (#2363/#2375): show in full from the start.
5. **How the limits are enforced for projects** [Confirmed, code]:
   - Frontend: `ProjectDescriptionEditor` uses Tiptap `CharacterCount` with `limit: 4000`. It blocks typing past the limit and shows a counter that turns red.
   - Backend: `_check_description_html_length` in `project_views.py` rejects more than 20 000 HTML characters or more than 4 000 text characters (tags removed). It runs on create, on edit, and on every translation sent by the user.
   - DeepL output is not checked, so auto-translations may be longer than 4 000 (German is ~1.2–1.3× longer). Hand-written translations are limited to 4 000, which differs from the original spec (it planned to exempt all translations).
   - The check is a private helper inside `project_views.py`; for organisations it should become shared code.
6. **DeepL HTML mode broke translation editors at first** (`html_keys` fix in #2400). It's fixed now. Include the translation step in the manual tests.

## 8. Risks and assumptions

- [Confirmed, data] 4 About texts (and 5 translations) are longer than 4 000 characters. With the new limit, these admins can't save their About text until they shorten it (see D3 and open item 8).
- [Confirmed, data] 4 About texts contain YouTube URLs that show as links today. After conversion they become embeds. That is wanted, but it's a visible change for those 4 organisations.
- [Confirmed, data] No About text contains HTML-like text or legacy mentions, so the converter only has to handle paragraphs, line breaks, URLs, email addresses and YouTube links.
- [Assumed] Lines that start with `-`, `*`, `•` or `1.` (36 texts) stay as paragraphs after conversion; they are not turned into real lists. Converting them is possible but not needed (same as for projects).
- The account components (`AccountPage`, `EditAccountPage`) are generic and metadata-driven. Wiring a rich-text editor into them may push toward the layout refactor direction ("pages declare, layout decides"). Keep the change small: a new metadata type or a rich-text mode for `detailled_description`.

## 9. Decisions

### Decided

| # | Decision | Reason |
|---|---|---|
| D1 | **Store HTML in new columns** `Organization.about_html` and `OrganizationTranslation.about_html_translation`, next to the existing `about` / `about_translation` (same pattern as `description_html`). The legacy columns stay read-only until a later clean-up. | Allows rollback, a feature toggle between old and new rendering, and **re-running the conversion**: the first project conversion was not perfect and needed a v2 (#2118). [Confirmed, Harald 2026-12-01] |
| D2 | **Same editor and features as project descriptions**, including YouTube videos and images. | Organisation About can be like the project description. [Confirmed, Harald 2026-12-01] |
| D3 | **There is a limit, enforced in the backend and shown in the frontend.** The backend decides: a shared length check (today a private helper in `project_views.py`) runs on create, edit and hand-written translations; DeepL output stays exempt. The shared editor shows a counter, with the limit set per field. **The number is still open (Q4).** | Today `about` has no limit anywhere: the model has no `max_length` (and Django would only check it in forms, not in the database or the API), the API has no check, and the form has no counter. Any API client can store any length, and each save sends the whole text to DeepL, which is paid per character. [Confirmed, code; Harald 2026-12-01: a limit doesn't have to be 4 000] |
| D4 | **No mentions.** Mentions are not converted and not supported in the editor. | Dropped for projects too; no usage: 0 project descriptions (2026-07-01) and 0 About texts (2026-12-01) contained mention markup. [Confirmed, data + Harald] |
| D5 | **Re-use the project converter** (`legacy_description_to_tiptap_html_v2`) unchanged for About texts and translations. | It converts generic plain text (paragraphs, autolinks, YouTube) and has nothing project-specific. Only the management command is project-specific. [Confirmed, code + Harald] |

| D6 | **Images can be added by everyone who can edit the org page today.** Image use in the About text is tracked as a **new usage**: `RichTextImageUsage` gets an `organization` FK and a new field choice (e.g. `organization_about`); the unique and check constraints are extended so exactly one entity is set. The linking rule is the same as for projects: the saving user owns the image, or it is already used in this organisation. | Same permission model as the rest of the org page; usage tracking was designed for more entity types (image spec D19). [Confirmed, Harald 2026-12-01] |
| D7 | **Generalise the editor**: turn `ProjectDescriptionEditor` into a shared rich-text editor, plus a shared display component, used by projects and organisations. | Organisations are the second user; event texts and hub pages may follow. [Confirmed, Harald 2026-12-01] |
| D8 | **Keep the About section where it is** on the org page; only the content changes. | Smallest change. [Confirmed, Harald 2026-12-01] |
| D9 | **The translation forms use the rich-text editor** for About, in the create flow (`pages/createorganization.tsx`) and the edit flow (`EditOrganizationRoot.tsx`), for both source and target language, as for projects (`richText` flag in `TranslateTexts`). | Same as projects; otherwise translations would be edited as raw HTML. [Confirmed, Harald 2026-12-01] |
| D10 | **The `organization_translation` command bug is a separate issue**, not part of this story. | One issue, one concern. [Confirmed, Harald 2026-12-01] |
| D11 | **Texts over the limit are converted unchanged.** The admin must shorten the text before their next save goes through; the backend makes no exception. With a 4 000 limit this affects the 4 organisations in section 9a; with 8 000 it affects none. | All 4 are 2–5 years old and were never edited since; there has never been a limit. [Confirmed, Harald 2026-12-01 + data] |
| D12 | **Feature toggle** for the new About editor and rendering, using the existing `feature_toggles` app (per environment: production / staging / development). This lets us run the conversion and check the result on `slot2` (staging) before switching it on in production. See section 9b. | Safe rollout and a direct way back. [Confirmed, Harald 2026-12-01] |

### 9a. About texts over 4 000 characters [Confirmed, data, 2026-12-01]

All are published, English source, and have not been edited since they were created (or since 2021 for id 100).

| Org id | URL slug | About length | German translation length (DeepL) | Created | Last updated |
|---|---|---|---|---|---|
| 247 | `bigodi-turaacos-for-conservation-centre-btcc` | 7 804 | 8 763 | 2022-09-22 | 2022-09-22 |
| 100 | `UDYAMA100` | 6 005 | 6 610 | 2021-01-11 | 2021-03-08 |
| 410 | `autonomous-pivot` | 4 656 | 5 157 | 2024-04-03 | 2024-04-03 |
| 391 | `rural-aid-pakistan` | 4 260 | 4 979 | 2024-01-01 | 2024-01-01 |

One more organisation has only a **translation** over 4 000: id 737 `evolutionaries-united` (source 3 503, DeepL German 4 140). Auto-translations are not limited, so this needs no action.

Organisations never had an About limit, so these are not texts from before a limit was introduced; there simply was none. (The 4 000 limit for projects came with the Tiptap editor in July 2026.)

### 9b. Feature toggle and rollout [Confirmed, code; rollout order Assumed]

**What exists** [Confirmed, code]: `backend/feature_toggles` (`FeatureToggle` with `production_is_active`, `staging_is_active`, `development_is_active`, edited in the Django admin, cached 5 minutes). The frontend reads toggles and picks the environment from the request host (`frontend/src/components/featureToggle`); backend code uses `is_feature_enabled_for_current_environment`. **`slot2` and production share the same database** (`doc/environment-variables.md`).

**What this means for the feature**
- The toggle (e.g. `ORGANIZATION_ABOUT_RICH_TEXT`) switches the org page display, the About editor and the About translation editor between old (`about`, plain text) and new (`about_html`, rich text).
- Because both slots share the database, the conversion runs **once, on production data**. With the toggle on for staging only, `slot2` shows the converted HTML while production still shows the old text.
- **While the toggle is off in production, admins keep editing `about` in the old form.** Those edits must not be lost when we switch. The backend therefore converts a plain-text `about` on save into `about_html` (and DeepL translations into `about_html_translation`), as the project edit view already does for legacy `description` input (`project_views.py:1117`). Alternatively, re-run the conversion right before switching. The spec decides which; the first keeps both columns in sync without a second run.
- **`slot2` is for viewing only.** We don't edit on `slot2`, because it writes to the production database. `slot2` is used to look at the converted About texts. The editor, translation forms and image upload are tested locally (development), before the deploy. [Confirmed, Harald 2026-12-01]
- Rollback: switch the toggle off. Production shows `about` again. Edits made in the new editor after go-live exist only in `about_html` and would not be visible while the toggle is off. That is accepted for a short rollback window.

**Rollout order**
1. Deploy backend (new columns, API, validation, sanitising, image usage) and frontend behind the toggle (off everywhere except development).
2. Run the conversion with `--dry-run`, then for real.
3. Switch the toggle on for staging and look at the converted About texts on `slot2` (view only, no edits), including the 4 long texts and the 4 with YouTube links.
4. Fix the converter if needed and re-run (only rows not edited in the new editor are touched).
5. Switch the toggle on for production.
6. Follow-up issue: remove the toggle, the old code paths and the legacy `about` / `about_translation` columns.

## 10. Open questions

- **Q1 – prod numbers for the About texts.** Answered 2026-12-01, see sections 3a and 9a.
- **Q2** – Is the org About field shown anywhere else (hub pages, previews, partner exports) outside this repo? [Assumed: no]
- **Q3** – While the toggle is off in production: convert old-form edits on save, or re-run the conversion right before go-live? Recommendation: convert on save (section 9b). Can be decided in the spec.
- **Q4 – How high is the About limit?** Recommendation: **4 000 text characters and 20 000 HTML characters, the same as projects.** It fits 99 % of current texts (median 671, p99 3 943), keeps projects and organisations the same for people who manage both, and images and videos don't count toward it. The 4 longer texts are only affected if someone edits them, and none was edited in 2–5 years. Alternative: **8 000 text characters**, so no current text is over the limit (longest 7 804); the cost is a different number from projects and up to twice the DeepL volume for long texts. Decide before the spec.

## 11. Draft GitHub issue

> **Title**: Rich-text editor for the organisation "About" section
>
> **User story**
> As an organisation admin, I want to write my organisation's About text with the same rich-text editor as a project description (bold, italic, lists, links, YouTube videos, images), so that visitors get a readable, well-structured picture of my organisation.
>
> **Background**
> Project descriptions use a Tiptap editor since #2107 and support images since #2400. The organisation About section is still a plain-text box: no formatting, no YouTube embeds, no images, and no length limit.
>
> **Acceptance criteria**
> - [ ] Create and edit flows use the shared rich-text editor for About, with the same toolbar and character counter as project descriptions.
> - [ ] The server stores sanitised HTML (project description allowlist) in new `about_html` / `about_html_translation` columns and enforces the agreed length limit in the backend (text and HTML), with a counter in the editor. The old `about` columns stay for rollback and re-conversion.
> - [ ] The organisation page renders the About HTML with the project description styles, in full, on mobile and desktop.
> - [ ] YouTube videos and images can be added by everyone who can edit the org page; image use is tracked as a new organisation usage.
> - [ ] DeepL translates the About text in HTML mode; the translation forms in the create and edit flows use the rich-text editor.
> - [ ] The editor is generalised into a shared rich-text editor and display component used by projects and organisations.
> - [ ] A command converts all existing About texts and translations with the project converter (v2). It has `--dry-run` and can be re-run without overwriting texts edited in the new editor.
> - [ ] A feature toggle switches between old and new About per environment, so the conversion can be reviewed on `slot2` before production. Edits made in the old form while the toggle is off are not lost.
> - [ ] New UI texts exist in English and German; backend and frontend tests cover editor, display, sanitising, translation and conversion.
>
> **Out of scope**: short description, get involved, profile bio, headings/tables/mentions, image library, the `organization_translation` command bug (separate issue), removing the toggle and the legacy columns (follow-up issue).
>
> **Reference**: requirements brief `doc/requirements/organisation-about-rich-text.md`.

## 12. Suggested next steps

1. Harald: look at the 4 long About texts (section 9a).
2. Create the GitHub issue from section 11, plus two small ones: the `organization_translation` command bug (D10), and the later clean-up (toggle and legacy columns).
3. Taskie: write the spec from this brief, including Q3; Archie: system impact (new columns, `RichTextImageUsage` FK + constraints, shared editor/display components, feature toggle wiring).

## Appendix: queries behind section 3a

Run on 2026-12-01 against the prod PostgreSQL datasource (`DF78VaD4k`) via Grafana `/api/ds/query`. Aggregates only.

```sql
-- Organisation About texts: totals, content patterns, length distribution
SELECT count(*) AS orgs,
       count(*) FILTER (WHERE NOT is_draft) AS published,
       count(*) FILTER (WHERE coalesce(trim(about), '') <> '') AS with_about,
       count(*) FILTER (WHERE about ~* '(youtube\.com|youtu\.be)') AS with_youtube,
       count(*) FILTER (WHERE about ~* 'https?://|www\.') AS with_url,
       count(*) FILTER (WHERE about ~* '[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}') AS with_email,
       count(*) FILTER (WHERE about ~ '<[a-zA-Z/][^>]*>') AS with_html_like,
       count(*) FILTER (WHERE about ~ '@@@__') AS with_mentions,
       count(*) FILTER (WHERE about ~ chr(10)) AS with_linebreaks,
       count(*) FILTER (WHERE about ~ (chr(10) || '[[:space:]]*' || chr(10))) AS with_blank_line,
       count(*) FILTER (WHERE about ~ ('(^|' || chr(10) || ')[[:space:]]*([-*•]|[0-9]+[.)])[[:space:]]')) AS with_list_like,
       count(*) FILTER (WHERE length(about) BETWEEN 1 AND 500) AS len_1_500,
       count(*) FILTER (WHERE length(about) BETWEEN 501 AND 1000) AS len_501_1000,
       count(*) FILTER (WHERE length(about) BETWEEN 1001 AND 2000) AS len_1001_2000,
       count(*) FILTER (WHERE length(about) BETWEEN 2001 AND 4000) AS len_2001_4000,
       count(*) FILTER (WHERE length(about) > 4000) AS over_4000,
       max(length(about)) AS max_len,
       round(avg(length(about)) FILTER (WHERE coalesce(trim(about), '') <> '')) AS avg_len,
       percentile_cont(ARRAY[0.5, 0.9, 0.99]) WITHIN GROUP (ORDER BY length(about))
         FILTER (WHERE coalesce(trim(about), '') <> '') AS p50_p90_p99
FROM organization_organization;

-- Recent activity
SELECT count(*) FILTER (WHERE created_at > now() - interval '12 months') AS created_12m,
       count(*) FILTER (WHERE coalesce(trim(about), '') <> '' AND created_at > now() - interval '12 months') AS with_about_created_12m,
       count(*) FILTER (WHERE coalesce(trim(about), '') <> '' AND updated_at > now() - interval '12 months') AS with_about_updated_12m
FROM organization_organization;

-- Source language of organisations with an About text
SELECT l.language_code, count(*) FILTER (WHERE coalesce(trim(o.about), '') <> '') AS with_about
FROM organization_organization o
LEFT JOIN climateconnect_api_language l ON l.id = o.language_id
GROUP BY 1 ORDER BY 2 DESC;

-- About translations
SELECT count(*) AS translations,
       count(*) FILTER (WHERE coalesce(trim(about_translation), '') <> '') AS with_about_translation,
       count(*) FILTER (WHERE is_manual_translation AND coalesce(trim(about_translation), '') <> '') AS manual_about,
       max(length(about_translation)) AS max_len_translation,
       count(*) FILTER (WHERE length(about_translation) > 4000) AS translation_over_4000,
       count(*) FILTER (WHERE about_translation ~* '(youtube\.com|youtu\.be)') AS translation_with_youtube
FROM organization_organizationtranslation;

-- Formatting use in project descriptions created since the Tiptap release
SELECT count(*) AS new_projects_with_desc,
       count(*) FILTER (WHERE description_html ~ '<(strong|b)>' OR description_html ~ '<(em|i)>'
                          OR description_html ~ '<(ul|ol)' OR description_html ~ '<a '
                          OR description_html ~ 'data-youtube-video' OR description_html ~ '<img') AS any_rich,
       count(*) FILTER (WHERE description_html ~ '<(strong|b)>') AS bold,
       count(*) FILTER (WHERE description_html ~ '<(ul|ol)') AS lists,
       count(*) FILTER (WHERE description_html ~ '<a ') AS links,
       count(*) FILTER (WHERE description_html ~ 'data-youtube-video') AS youtube,
       count(*) FILTER (WHERE description_html ~ '<img') AS images,
       count(*) FILTER (WHERE length(regexp_replace(description_html, '<[^>]+>', '', 'g')) > 4000) AS over_4000_text
FROM organization_project
WHERE coalesce(description_html, '') <> '' AND created_at >= '2026-07-08';
```

```sql
-- Section 9a: organisations with an About text or translation over 4 000 characters
SELECT o.id, o.url_slug, o.is_draft, o.created_at::date, o.updated_at::date, length(o.about) AS about_len, l.language_code
FROM organization_organization o
LEFT JOIN climateconnect_api_language l ON l.id = o.language_id
WHERE length(o.about) > 4000 ORDER BY about_len DESC;

SELECT t.organization_id, o.url_slug, l.language_code, t.is_manual_translation,
       length(t.about_translation) AS translation_len, length(o.about) AS source_len
FROM organization_organizationtranslation t
JOIN organization_organization o ON o.id = t.organization_id
LEFT JOIN climateconnect_api_language l ON l.id = t.language_id
WHERE length(t.about_translation) > 4000 ORDER BY translation_len DESC;
```

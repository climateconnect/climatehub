# Organisation "About": rich-text editor, display and conversion

**Status**: READY FOR IMPLEMENTATION (all questions settled by Harald; System impact by Archie, 2026-12-15)
**Type**: Feature, large, full-stack: two new HTML columns + data conversion command, shared rich-text editor and display component (generalised from the project description), image usage for organisations (constraint migration), DeepL HTML translation, feature toggle.
**Date created**: 2026-12-15
**GitHub Issue**: [#2435](https://github.com/climateconnect/climatehub/issues/2435) "Rich-text editor for the organisation 'About' section"
**Requirements brief**: `doc/requirements/organisation-about-rich-text.md` (decisions D1–D12 confirmed by Harald, 2026-12-01). This spec takes its requirements (F1–F11) from the brief and checks the code claims against `master` 7a58759e4.
**Feature toggle**: `ORGANIZATION_ABOUT_RICH_TEXT` (new; D12)

**Precedent** (removed from master, read with `git show <commit>^:<path>`):
- `doc/spec/20260701_0937_project_description_tiptap.md` (removed in ef674bb2b): #2107, #2113, #2118 (v2 converter).
- `doc/spec/20260708_1302_rich_text_image_support.md` (removed in 228138cab): #2400, images and `RichTextImageUsage`.

---

## Resolved questions

- **Q4 – About limit: 8 000 text characters, 40 000 HTML characters** (same 5x ratio as projects). Decided by Harald, 2026-12-15. One named limit (text + HTML) for the About field, used by the backend check and passed to the shared editor. With 8 000, no current About text (max 7 804) is over the limit, so D11 affects no organisation today. Hand-written translations are also limited to 8 000; DeepL output is not checked (one DeepL translation, org 247, is 8 763 and stays as is).
- **Limit on old-form saves while the toggle is off: no** (option A, Harald, 2026-12-15). See "Q3" below.

---

## Problem Statement

The organisation About section is a plain-text box. Project descriptions got a Tiptap rich-text editor in July 2026 (#2107) and images in November 2026 (#2400). So the two most prominent long texts on the platform look and behave differently:

- Organisations can't structure their text: no lists, no bold, no links with labels. Two thirds of About texts already try to structure with line breaks, but render as one block.
- YouTube links are not embedded; images are not possible.
- About has **no length limit** anywhere (model, API, form). Any API client can store any length, and each save is sent to DeepL, which is paid per character.

**What we want**: organisation admins write About with the same editor as a project description (bold, italic, lists, links, YouTube, images, character counter); visitors see it rendered like a project description; translations keep the formatting; all existing texts are converted without losing content; the rollout is behind a toggle so the converted texts can be reviewed on `slot2` before production.

**Why it matters**: a readable About helps visitors decide to follow, contact or join an organisation; one editor for both entities is simpler for people who manage both; the missing limit is a cost and abuse risk.

### Current state (verified on `master` 7a58759e4, 2026-12-15)

All code claims in section 3 of the brief hold; line numbers are unchanged. Additional findings:

- **Every reader and writer of `about` / `about_translation`** (backend, excluding tests and migrations):

  | Where | What |
  |---|---|
  | `backend/organization/models/organization.py:132` | `Organization.about` |
  | `backend/organization/models/translations.py:123` | `OrganizationTranslation.about_translation` |
  | `backend/organization/views/organization_views.py:377` | create: `about` added to the texts sent to DeepL |
  | `backend/organization/views/organization_views.py:472` | create: `fields_to_set` writes `about` |
  | `backend/organization/views/organization_views.py:747` | edit: `pass_through_params` writes `about` |
  | `backend/organization/views/organization_views.py:830` | edit: `items_to_translate` maps `about` → `about_translation` |
  | `backend/organization/utility/organization.py:81–95` | `get_organization_about_section` (translation fallback), used by `OrganizationSerializer.get_about` (`serializers/organization.py:152`) |
  | `backend/organization/utility/organization.py:121–122` | `create_organization_translation` writes `about_translation` |
  | `backend/organization/serializers/organization.py:70, 96` | `OrganizationSerializer.about` |
  | `backend/organization/serializers/organization.py:193, 216–217` | `EditOrganizationSerializer.get_about` returns `obj.about` |
  | `backend/organization/serializers/translation.py:18` | `OrganizationTranslationSerializer` exposes `about_translation` |
  | `backend/organization/management/commands/organization_translation.py:15–39` | obsolete one-off backfill command (added 2021-04-23 in b826dfd8b, before `about_translation` existed; sets a non-existent attribute, so it writes **neither** About column) – **out of scope (D10)**, irrelevant to this feature |

  Frontend:

  | Where | What |
  |---|---|
  | `frontend/public/data/organization_info_metadata.ts:147–149` | `about`, `type: "detailled_description"` |
  | `frontend/src/components/account/EditAccountPage.tsx:662–672, 882–892` | renders `DetailledDescriptionInput` for that type |
  | `frontend/src/components/account/DetailledDescriptionInput.tsx` | MUI multiline `TextField`, no limit |
  | `frontend/src/components/account/AccountPage.tsx:438–443, 589–591` | renders `DetailledDescription` |
  | `frontend/src/components/account/DetailledDescription.tsx` | `MessageContent` (no YouTube) |
  | `frontend/public/lib/organizationOperations.ts:127` | `parseOrganization` maps `about` |
  | `frontend/public/lib/translationOperations.ts:33` | maps `about_translation` |
  | `frontend/pages/createorganization.tsx:112, 510, 629` | initial value, `textsToTranslate` entry, payload |
  | `frontend/src/components/organization/EditOrganizationRoot.tsx:270` | `textsToTranslate` entry |

- **The translation helpers hard-code the project key.** `get_translations` (`climateconnect_api/utility/translation.py:178`) only uses DeepL HTML mode when the key is `description_html`; `edit_translations` and the internal `edit_translation` hard-code it too (lines 258, 276, 310, 323, 344: sanitising and HTML mode). All six places must also recognise the About HTML key (corrected by Archie: six places, not two). `/api/translate_many/` already takes `html_keys` from the client and needs no change.
- **The length check** is `_check_description_html_length` (`project_views.py:718`), plus an inline duplicate in the create view (`project_views.py:801, 816–817`). Organisations need the same check as shared code (D3).
- **Image usage** (`climateconnect_api/models/rich_text_image.py`): `RichTextImageUsage` has only a `project` FK, one field choice `project_description`, a unique constraint `unique_rich_text_image_usage_project` and a check constraint `rich_text_image_usage_has_entity` (`project IS NOT NULL`). `resolve_rich_text_images(…, project=None)` and `sync_project_description_usages(project)` (`climateconnect_api/utility/rich_text_image_html.py:135, 196`) are project-specific.
- **Toggles** are created by a data migration in `backend/feature_toggles/migrations/` (precedent: `0008_add_project_join_request_confirmation_toggle.py`).
- **Django admin** shows `description_html` for projects (`organization/admin.py:111`); organisations need the same for About.

---

## Decisions in this spec

### Q3 → decided: convert old-form edits on save

While the toggle is off in production, the old form keeps sending plain `about` (and plain `about` in translations). The backend converts it with the v2 converter and stores the result in `about_html` (and `about_html_translation`), in the same request. Reasons:

1. **A re-run cannot catch these edits.** The re-runnable conversion (`--deployed-at`) skips rows whose `updated_at` is newer than the release, on purpose, so texts edited in the new editor are never overwritten. An old-form edit after the deploy also bumps `updated_at`, so a re-run would skip it and `about_html` would stay stale. Re-running without `--deployed-at` instead would overwrite texts edited in the new editor locally/when the toggle is on for staging.
2. **No manual step at go-live.** Both columns stay in sync from the deploy on; switching the toggle needs no second run and no timing.
3. **Proven pattern.** `project_views.py:1123–1131` does the same for legacy `description`.

Rules:
- Only when the request carries `about` but **not** the HTML key (per source text and per translation). If both are sent, the HTML wins.
- The plain `about` / `about_translation` columns keep being written by the old form (so rollback shows the latest old-form text).
- The About limit is **not** applied to this legacy path: the old form has no counter, and the path disappears when the toggle is removed. (Today there is no limit at all; D11 applies to saves from the new editor.)
- Auto-translations: the converted HTML is translated by DeepL in HTML mode into `about_html_translation`; the plain `about` keeps being translated into `about_translation` as today. This doubles the DeepL volume for old-form edits during the toggle-off window only; accepted (about 80 orgs per year edit anything at all).

### Other design choices

- **Shared components (D7).** `ProjectDescriptionEditor` becomes a shared rich-text editor in `frontend/src/components/richText/` (suggested names: `RichTextEditor` and `RichTextContent` for display). The limit and the labels/help texts are inputs. The image upload needs no entity input: `POST /api/rich-text-images/` is entity-agnostic and images are linked on save (corrected by Archie). Project description keeps working unchanged (same toolbar, limit, behaviour, tests green).
- **Account components.** Keep the change small (brief section 8): the About entry in `organization_info_metadata.ts` gets a rich-text type or mode; `EditAccountPage` and `AccountPage` use the shared editor/display for it when the toggle is on and the old components when it is off. No other layout props or refactor.
- **API contract.** Read endpoints return both `about` (plain, as today) and `about_html` (translated with the same fallback chain as `about`); the edit serializer returns both untranslated, and translations expose both `about_translation` and `about_html_translation`. The frontend picks by toggle. Writes accept `about_html` (new editor) or `about` (old form, see Q3).
- **Toggle**: `ORGANIZATION_ABOUT_RICH_TEXT`, created by data migration, on for development only. The backend needs no toggle check: it accepts both inputs at all times.

---

## Acceptance Criteria

### AC-1: Storage
1. `Organization.about_html` and `OrganizationTranslation.about_html_translation` exist (nullable text, no DB length limit), next to the unchanged legacy columns (D1). The migration does not backfill.
2. Django admin shows `about_html` readably for organisations (like `description_html` for projects).

### AC-2: Writes (create, edit, translations)
1. Create and edit accept `about_html`. The server checks the About limit (8 000 text characters without markup, 40 000 raw HTML characters), sanitises with the project description allowlist, and resolves images (on create only the saving user's own images, since the organisation does not exist yet; on edit also images already used in this organisation's About), before anything is saved. Over the limit → 400 with a translated message; nothing is saved.
2. Hand-written translations of `about_html` (create and edit) get the same check, sanitising and image resolution. DeepL output is not checked (D3).
3. DeepL translates `about_html` in HTML mode on create and edit into `about_html_translation`.
4. Legacy `about` without `about_html` is converted on save (Q3 rules above), for source and translations.
5. The length check is shared code used by projects and organisations; project behaviour (4 000 / 20 000, same messages) is unchanged.
6. An empty editor (`<p></p>` or whitespace only) is stored as empty, and counts as "no About" (F8).
7. No other field's behaviour changes (`short_description`, `get_involved` stay plain text).

### AC-3: Reads
1. Organisation detail returns `about_html` in the requested language with the same fallback as `about` today: if a translation row for that language exists, its value is returned as-is (no extra fallback to the source HTML).
2. Edit endpoint and translations return `about_html` / `about_html_translation` untranslated.
3. `about` keeps being returned unchanged while the toggle exists.

### AC-4: Images (D6)
1. Everyone who can edit the organisation page can add images to About.
2. An image may be linked if the saving user owns it, or it is already used in the About of **this** organisation; others are removed (same rule as projects).
3. `RichTextImageUsage` records About usage per organisation (new organisation reference, new field choice e.g. `organization_about`). One row per image, organisation and field covers all languages. Usages are kept in sync after every save that can change the About HTML or its translations (incl. the legacy path).
4. The constraints change from "project must be set" to **exactly one entity set**, with a uniqueness rule per entity. Existing project rows stay valid. Deleting an organisation removes its usage rows, not the images.
5. Project image behaviour is unchanged.

### AC-5: Conversion command (F7, D5)
1. A management command (suggested: `migrate_organization_about_to_tiptap`) converts `about` → `about_html` and `about_translation` → `about_html_translation` with the existing v2 converter, unchanged.
2. `--dry-run` reports counts (and changes nothing). `--deployed-at <timestamp>` restricts re-runs to rows not updated since then. Writes don't change `updated_at`. Re-running gives the same result (idempotent).
3. Texts over the limit are converted unchanged (D11); with the 8 000 limit no current source text is affected, only DeepL translations may exceed it (org 247: 8 763), which is allowed. Empty sources produce empty HTML.
4. Usage rows: none needed (legacy texts contain no images).

### AC-6: Frontend editor (F1, F2, F5, D9)
1. With the toggle on, the create flow and edit flow show the shared editor for About: same toolbar as projects (bold, italic, bullet list, numbered list, link, YouTube, image), text-only counter that turns red and blocks typing at the About limit.
2. The translation step (create: `pages/createorganization.tsx`; edit: `EditOrganizationRoot.tsx`) shows the rich-text editor for About source and target (`richText` on the About entry), and auto-translate keeps formatting, videos and images.
3. With the toggle off, everything looks and works as today.
4. Project description editor, translation step and display are unchanged (existing tests pass).

### AC-7: Frontend display (F4, F8, D8)
1. With the toggle on, the org page renders `about_html` in the About section's current place with the shared display component: project description styles, YouTube 16:9, image sizes, in full (no collapse), on mobile and desktop.
2. Empty About → no About section.
3. With the toggle off, the page shows `about` as today.

### AC-8: Toggle and rollout (F10, D12)
1. Toggle `ORGANIZATION_ABOUT_RICH_TEXT` exists after migrate: development on, staging and production off.
2. Rollout follows brief section 9b: deploy → dry run → convert → staging on, view on `slot2` only → fix/re-run with `--deployed-at` if needed → production on.
3. Choosing `--deployed-at` for a re-run (operator note):
   - **First run**: no `--deployed-at`; converts every row.
   - **Re-run while the toggle is off in production**: use the current time, not the deploy time. Admins still save through the old form, and each save bumps `updated_at` and converts with the converter version of that moment (convert-on-save). With the deploy time these rows would be skipped and keep the old conversion. Nobody writes in the new editor yet (`slot2` is view-only), so re-converting every row from `about` is safe.
   - **Re-run after the toggle is on in production**: use the moment the production toggle was switched on. Rows saved in the old form before that are re-converted from `about`; texts written in the new editor afterwards are skipped.
   - Always run with `--dry-run` first.

### AC-9: Texts and docs (F9)
1. New UI texts (help text, limit message, labels) in English and German.
2. Docs updated where the project description/rich-text images are described (API docs, entity docs under `doc/mosy/` if they list `RichTextImageUsage` or org fields).

### AC-10: Tests
1. Backend: limit at 8 000 text / 40 000 HTML, with projects still at 4 000 / 20 000 (text and HTML, source and hand-written translation, DeepL exempt), sanitising, empty editor, legacy conversion on save, read fallback, image linking rule and usage sync for organisations, constraint behaviour (exactly one entity; project rows unaffected), conversion command (dry run, `--deployed-at`, `updated_at` unchanged, idempotent). Project tests stay green.
2. Tests that hit DeepL, email or notification paths patch them; no real emails are sent.
3. No automated migration tests; migrations are checked by hand on the dev DB.
4. Frontend: shared editor (counter, limit, toolbar, project still works), display component, toggle on/off for org edit and display, translation step with `richText`.
5. The full backend suite passes before reporting green.

---

## Out of scope
- `short_description`, `get_involved`, profile bio, other `MessageContent` users.
- Headings, tables, emoji, mentions (D4); image library / cross-entity reuse.
- The `organization_translation` command (D10, separate issue). It is an obsolete 2021 backfill that writes no About column; the follow-up will most likely delete it rather than fix it.
- Removing the toggle, the legacy-path conversion and the `about` / `about_translation` columns (follow-up issue).

---

## System impact

_Drafted by Taskie, reviewed and corrected by Archie on 2026-12-15 against `richt-text-editor-org-about` (= master 7a58759e4)._

### Actors
- **Organisation admin** (anyone who passes `OrganizationReadWritePermission` on edit, or the creator on create): writes About in the new editor, adds images, writes hand-written translations.
- **Visitor**: reads the rendered About.
- **Platform admin**: runs the conversion command, switches the toggle, views converted texts on `slot2`.
- No new actors. The upload endpoint (`POST /api/rich-text-images/`) is entity-agnostic and unchanged.

### Flows affected
- Create organisation, edit organisation, translate organisation texts (create step and edit step), view organisation page.
- Rich-text image upload and usage flow (`doc/mosy/flows/core-flows.md` §12): extended from project description to organisation About.
- New one-off operator flow: convert legacy About (command, dry run, `--deployed-at` re-run).

### Entity changes
- `Organization`: + `about_html` (nullable text). `OrganizationTranslation`: + `about_html_translation` (nullable text). Legacy `about` / `about_translation` unchanged.
- `RichTextImageUsage`:
  - + `organization` FK, nullable, `on_delete=CASCADE` (deleting the organisation removes its usage rows, the images stay with their owner, same as projects).
  - + field choice `organization_about`.
  - Unique constraint `(image, organization, field)` conditional on `organization IS NOT NULL`, next to the existing project one.
  - Check constraint `rich_text_image_usage_has_entity` changes from "project set" to "exactly one of project / organization set". Replacing it is a remove + add in one migration; Postgres validates the new check against existing rows, which all have `project` set and no `organization`, so it passes. The table is small, the brief lock is harmless.
  - The owner-deletion signal (`climateconnect_api/signals.py`, deletes the owner's images with no usages) needs no change: it counts usages of any entity.
- New feature toggle `ORGANIZATION_ABOUT_RICH_TEXT` (data migration, development on).

### Rules confirmed against the code
- **Image linking**: `resolve_rich_text_images` already allows "owner, or already used in this field of this entity". Generalising means passing the entity (project or organisation) plus field instead of `project=`. On **create** the organisation does not exist yet, so only the saving user's own images are allowed (same as project create, which calls it without `project`). Images used by another admin in the About of the same organisation stay allowed on edit via the existing usage rows.
- **Usage sync**: `sync_project_description_usages` reads `project.description_html` and `translation_project`; an organisation equivalent reads `about_html` and `about_html_translation` of `translation_org`. It must run after create, edit (incl. the legacy conversion path) and translation edits.
- **Same image in a project and an organisation**: possible when the user owns it; each entity gets its own usage row; deleting one leaves the other. No cross-entity reuse for non-owners (out of scope).
- **Image limit message**: `resolve_rich_text_images` raises "A description can contain at most %d images." — wording must fit About too (neutral text or per field).

### Touches (areas, not a design)
Backend
- `organization/models/organization.py`, `organization/models/translations.py` + migration (organization app).
- `climateconnect_api/models/rich_text_image.py` + migration (climateconnect_api app, depends on the organization migration above).
- `climateconnect_api/utility/rich_text_image_html.py` (entity-generic resolve; organisation usage sync).
- `climateconnect_api/admin.py` (`RichTextImageUsageInline` shows the organisation too).
- `climateconnect_api/utility/translation.py`: the HTML key is hard-coded as `description_html` in **six** places, not two: `get_translations` (DeepL HTML mode), `edit_translations` (sanitising hand-written values and DeepL HTML mode) and the internal `edit_translation` (same two again, plus one more HTML-mode switch). All must recognise the About HTML key. `/api/translate_many/` takes `html_keys` from the client and needs no change.
- Shared length check: `_check_description_html_length` and the inline copy in project create (`project_views.py:801, 816–817`) become one helper that takes the limits per field; project behaviour unchanged.
- `organization/views/organization_views.py` (create: texts to DeepL, `fields_to_set`, translations; edit: `pass_through_params`, `items_to_translate`, check/resolve of source and hand-written translations before any write, then sync).
- `organization/utility/organization.py` (`get_organization_about_section` or an HTML twin; `create_organization_translation` writes `about_html_translation`). Today `create_organization_translation` stores whatever `get_translations` returns; hand-written translations come back verbatim, so the create view must check, sanitise and resolve them **before** calling it.
- `organization/serializers/organization.py` (`OrganizationSerializer`, `EditOrganizationSerializer`), `organization/serializers/translation.py` (`OrganizationTranslationSerializer`).
- `organization/admin.py`.
- `organization/management/commands/` (new conversion command). `organization_translation.py` stays untouched (D10).
- `feature_toggles/migrations/` (new toggle).

Frontend
- `frontend/src/components/richText/` already exists (image extension, upload dialog, `richTextImageStyles.ts`, `OrganizerMessageEditor.tsx`); the shared editor and display go there. Inputs: limit, labels/help texts. **No entity input for uploads**: the upload is not tied to an entity; linking happens on save.
- `editProject/ProjectDescriptionEditor.tsx` (+ its test), `project/ProjectContent.tsx`; callers `EnterDetails.tsx`, `EditProjectContent.tsx`, `TranslateProject.tsx`, `general/TranslateTexts.tsx` (imports `ProjectDescriptionEditor` for every `richText` entry; needs the per-field limit).
- `account/AccountPage.tsx`, `account/EditAccountPage.tsx`, `account/DetailledDescription*.tsx`, `public/data/organization_info_metadata.ts`.
- `public/lib/organizationOperations.ts`, `public/lib/translationOperations.ts`, `src/types.ts`.
- `pages/createorganization.tsx` (initial value, `textsToTranslate`, payload), `organization/EditOrganizationRoot.tsx` (`textsToTranslate`; the edit payload is a diff of the flattened `info` object, so `about_html` must live in `info` to be sent).
- `public/texts/organization_texts.*`.

Reader/writer list: complete. The grep over backend and frontend (excluding tests and migrations) finds no further users of `about` / `about_translation` beyond the table in "Current state".

### Risks
- **Constraint migration**: see entity changes; safe on existing rows. Migration order across the two apps must be explicit.
- **Translation helpers**: missing one of the six `description_html` switches gives either plain-text DeepL output (broken markup) or unsanitised hand-written HTML. Test DeepL mode and sanitising for About on create and edit.
- **Unsanitised create path**: `create_organization_translation` has no HTML handling (see Touches); without the pre-check, hand-written About translations on create are stored raw.
- **Shared-editor extraction** can regress projects: project editor and display tests are the safety net; `TranslateTexts` is shared by both.
- **Different limits** (4 000 / 20 000 vs 8 000 / 40 000): editor, translation step and server check must all take the limit per field.
- **`slot2` writes to production**: view only.
- **DeepL volume** and **rollback window**: accepted (Q3, brief 9b).

## AI Agent Insights and Additions
- `create_organization_translation` sets the About translation without any HTML handling; hand-written About translations on create must go through the same check/sanitise/resolve as edit (AC-2.2), otherwise the create flow is an unsanitised write path.
- Projects resolve images of translations before any write (`_resolve_translated_descriptions`); the org edit view should keep the same order so a 400 leaves nothing half-saved.
- With the 8 000 limit no organisation is blocked today. The limit message should still say how long the text is and what the limit is. The shared length check must take the limits as input, since projects (4 000 / 20 000) and organisations (8 000 / 40 000) differ.

---

## Log
- 2026-12-15: Spec drafted by Taskie from the brief; code references verified on 7a58759e4; Q3 decided (convert on save); Q4 open.
- 2026-12-15: Harald decided Q4 = 8 000 text / 40 000 HTML and confirmed no limit on the legacy path. Next: Archie reviews System impact.
- 2026-12-15: Archie reviewed System impact: rewrote it (actors, flows, entity changes, confirmed rules, touches, risks); corrected the translation-helper count (six places), the upload-context claim in "Other design choices" and the create-path image rule in AC-2.1; updated `doc/mosy/` (Organization, RichTextImageUsage, flow 12). Correction (Harald): the `organization_translation` command writes no About column, so Archie's "missing HTML translations" risk was removed; no new fallback, an existing translation row is returned as-is (today's behaviour). Status set to READY FOR IMPLEMENTATION.

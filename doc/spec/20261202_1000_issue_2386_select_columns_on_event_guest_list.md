# Event guest list: let organisers choose which columns to show (incl. custom registration fields)

**Status**: READY (open questions decided, see below)
**Type**: Feature, small, frontend only (no backend change, no API change, no migration)
**Date created**: 2026-12-02
**GitHub Issue**: [#2386](https://github.com/climateconnect/climatehub/issues/2386) "Allow user to select which column to display on the event guest list"

**Touches** (areas, not a design):
- `frontend/src/components/project/ProjectRegistrationsContent.tsx` (guest list `DataGrid`, toolbar, column definitions)
- `frontend/src/utils/resolveRegistrationFieldAnswer.ts` (existing string resolver, reused; comment only)
- `frontend/src/components/project/ProjectRegistrationsContent.test.tsx`
- `frontend/src/components/project/ProjectPageRoot.tsx` (registrations tab hidden without `display:none`)
- `frontend/pages/projects/[projectId]/index.tsx` (`minWidth: 0` on the main column)
- `frontend/public/texts/project_texts.tsx` (checkbox "Yes" label, localised inventory column suffixes)
- Docs: any `doc/mosy/` flow for event registration that Archie identifies

---

## Problem Statement

Organisers of an event with registration see the guest list on the project's registrations tab. To read what guests answered in the custom registration fields (for example "vegetarian?", "t-shirt size", "which workshop slot"), they must export a CSV first, or open each guest's answers one by one with the eye icon. This makes it hard to get a quick overview of the state of registrations.

All data is already in the browser: the registrations endpoint returns every guest's `field_answers`, and the event's field definitions come with `eventRegistration.fields`.

### Current state (verified in the code, 2026-12-02)

- The guest list is an MUI X `DataGrid` (`@mui/x-data-grid` ^7.29) in `ProjectRegistrationsContent.tsx`.
- One grid column already exists per custom field (two for inventory fields: `-item` and `-amount`), named `custom_field_<fieldId>[suffix]`. They exist **only for CSV/print export**: they are hidden through `initialState.columnVisibilityModel`, have `disableColumnMenu: true`, and their cell value is a plain string from `resolveAnswerToStrings` (checkbox gives `"TRUE"`/`"FALSE"`, time slots a formatted range, and so on).
- There is **no UI to show a hidden column**: the toolbar has only search, "email guests" and export, and `CustomColumnMenu` deliberately removes the "Columns" item (`columnMenuColumnsItem: null`).
- Other hidden export-only columns exist too: `registered_at_iso`, `cancelled_at_iso`, `cancellation_reason`. Showing these to the user would be confusing (an ISO duplicate of a visible date).
- Field types in the system: `checkbox`, `option_select`, `inventory`, `time_slot_select`, `text` (max 15 custom fields per event).
- Export and print use explicit `fields` lists (`csvFields`, `printFields`), so they do not depend on what is visible.

## What we want

1. The organiser can choose which columns the guest list shows, including every custom registration field.
2. Custom field values are shown in a form that fits a grid cell, depending on the field type (checkbox as a check mark, and so on).
3. The set of selectable columns is limited to the ones that make sense for a user (no technical duplicates).
4. CSV export and print keep working exactly as today.

**Why it matters**: organisers get the overview they need in the page, without a round trip through a spreadsheet.

---

## User Stories

- As an **event organiser**, I can open a column selector on the guest list and tick the custom fields I want to see, so that I see guests' answers without exporting.
- As an **event organiser**, I see a checkbox answer as a check mark (or an empty cell) and other answers as readable text, so the grid stays compact and scannable.
- As an **event organiser**, I can still export a CSV with all data, regardless of which columns I show.

---

## Acceptance Criteria

### AC-1: Column selector

1. The guest list offers a way to open the MUI column selection panel (for example `GridToolbarColumnsButton` in the toolbar, and/or re-enabling the "Columns" item in the column menu). Either is acceptable; one clearly discoverable entry point is required.
2. The selector lists: first name, last name, seats (visible by default only when seats are relevant, as today; always selectable, which is harmless), registration date, status, and **one entry per custom field column**.
3. The selector does **not** list technical columns: avatar, row actions, `registered_at_iso`, `cancelled_at_iso`, `cancellation_reason`. These stay hidden/non-toggleable (`hideable: false`), and keep being included in CSV export as today.
4. The panel's labels are localised (en/de) through the DataGrid locale text already in use.
5. Toggling a column shows/hides it immediately, without reloading data.
6. The panel has no search field (MUI shows one by default; an event has at most 15 custom fields, so it is not needed). It is hidden via `searchInputProps` and `autoFocusSearchField: false`, which also keeps the mobile keyboard from popping up.

### AC-2: Custom field cells fit the grid

For a visible custom field column, the cell renders by field type:

| Field type | Cell |
|---|---|
| `checkbox` | check icon when true; empty (or a subtle "no" mark) when false/unanswered; accessible label (e.g. `aria-label`/tooltip) so the value is not conveyed by the icon only |
| `option_select` | selected option title |
| `time_slot_select` | formatted time range (as in the export today) |
| `inventory` | two columns, as today: item title and amount |
| `text` | single line with ellipsis; full text in a tooltip |

1. Unanswered fields render an empty cell, never `undefined`/"null".
2. Cells of cancelled registrations use the existing disabled styling.
3. Column header is the field `label` (organiser-chosen, unique per event, max 30 characters; the same name used in the CSV), never the guest-facing title or description. Inventory columns get a localised suffix: `{label} - item` / `{label} - amount` (de: `Artikel` / `Menge`). Long labels truncate without breaking the layout.
   - MUI uses `colDef.headerName` for the grid header, the column panel and the CSV/print header alike, so the localised suffix is in the CSV header too. This is the one intended export change: `Food-item` becomes `Food - item` (de `Food - Artikel`), matching the CSV's already localised first/last name headers. The internal column ids keep `custom_field_<id>-item` / `-amount`.
4. The **exported value stays the plain string** from `resolveAnswerToStrings` (e.g. `TRUE`/`FALSE`), not the icon. Rendering is done in `renderCell`; the `valueGetter` keeps returning the string.

### AC-3: Defaults

1. With nothing selected, the guest list looks as today (custom fields not shown) **unless** the maintainer decides otherwise (Open Question 1).
2. Columns the organiser shows or hides do not change the CSV/print output (`csvFields`/`printFields` unchanged). The only export change is the inventory header suffix (AC-2.3).

### AC-4: Layout and responsiveness

1. With many columns visible the grid scrolls horizontally inside its container; the page itself does not overflow.
2. On narrow screens the toolbar still fits (search, email button, columns button, export) without breaking the existing mobile layout.
3. The per-row "view answers" icon and cancel menu keep working and stay at the end of the row.

### AC-5: Tests (Jest, `ProjectRegistrationsContent.test.tsx`)

1. A custom field column is hidden by default and appears after toggling it in the column panel.
2. Technical columns (ISO dates, cancellation reason) are not listed in the panel.
3. A checkbox answer renders a check mark for true and nothing for false/unanswered; an option and a text answer render their text.
4. Inventory field produces item and amount columns.
5. Export field lists are unchanged (technical columns and all custom columns still included).

Run `yarn lint`, `yarn format`, `yarn check-types` and `yarn test` before reporting green.

### AC-6: Documentation

1. If a `doc/mosy/` flow covers event registration management, add one line about the column selector. No `doc/api-documentation.md` change (no API change).

---

## Constraints

- **Frontend only.** No backend, serializer, API or migration change; the data is already delivered.
- Keep `@mui/x-data-grid` v7 (community edition). Do not rely on Pro/Premium features.
- User-facing strings go through `public/texts` (en/de); prefer DataGrid's built-in locale texts.
- Styling with `styled()`/`sx`, no `@mui/styles`.
- Do not change export behaviour or file format (exception: localised inventory header suffix, AC-2.3).

---

## Open Questions (for the maintainer)

**Decisions (2026-12-14, Harald):** 1. hidden by default. 2. not persisted (state kept while on the page). 3. only technical columns are withheld; `cancellation_reason` stays export-only. 4. export always contains everything. 5. false/unanswered checkbox renders an empty cell, true a check mark with an accessible "Yes" label. Additionally: column names use the field `label` (AC-2.3), inventory suffix is localised everywhere incl. CSV, the panel search is removed, seats stay selectable.

1. **Default visibility**: keep all custom fields hidden by default (today), or show them by default (up to some number)? Showing all up to 15 fields makes the grid very wide. Recommendation: keep hidden by default.
2. **Persistence**: should the chosen columns survive a page reload (e.g. `localStorage` per project/event), or reset on every visit? Recommendation: not in v1; the grid state is kept while on the page. Persisting is an easy follow-up.
3. **Limit selectable columns** (issue: "if we don't want to offer all"): the proposal in AC-1.3 offers all user-meaningful columns and hides only technical ones. Is there anything else to withhold, for example `cancellation_reason` (currently export-only) as a selectable column?
4. **Export follows visibility?** Today export always contains everything. Keep that (recommended, less surprise), or export only the visible columns?
5. **Checkbox false state**: empty cell, or an explicit "no" mark? Recommendation: empty, with an accessible label.

---

## Out of Scope / Non-goals

- Backend or API changes, new endpoints, server-side filtering or sorting by custom fields.
- Sorting/filtering by custom-field values (columns stay `sortable: false`, `filterable: false`) unless the maintainer asks for it.
- Reordering or resizing persistence, saved column presets.
- Changes to the "view answers" modal, the email-to-guests modal, or the guest-facing registration form.

---

## Risks

- **Wide grid**: up to 15 custom fields (plus inventory doubling) can make the grid hard to read; mitigated by hidden-by-default and horizontal scroll.
- **Mobile toolbar** is already tight (search, email, export); one more button needs a check at narrow widths.
- **Icon-only values** are an accessibility risk; mitigated by accessible labels (AC-2).

---

## Task Log

| Date | Entry |
|---|---|
| 2026-12-02 | Spec drafted from issue #2386 and a review of `ProjectRegistrationsContent.tsx` and `resolveRegistrationFieldAnswer.ts`. Finding: custom field columns already exist as hidden export-only columns, but no UI can show them (no toolbar columns button; column menu "Columns" item removed). Open questions listed for the maintainer. |
| 2026-12-14 | Implemented. Review found the first implementation used the field title/checkbox description as `headerName`, which also changed the CSV headers (long, possibly duplicate). Changed back to `label`; added localised inventory suffix and removed the panel search. |
| 2026-12-14 | Layout fixes found in browser testing. (1) Pre-existing (also on master): the grid is rendered in a `display:none` tab when the page opens on another tab; it measures width 0 and its flex column headers stay collapsed (~20px) after switching to the registrations tab, and again after every round trip. The registrations tab is now hidden with `visibility:hidden; height:0` so the grid keeps its width. (2) With many visible columns the main column grew and squeezed the sidebar (AC-4.1); `MainContent` got `minWidth: 0` so the grid scrolls inside. Checked at 1400px and 390px. |

## Revision History

| Version | Date | Changes |
|---|---|---|
| 0.1 (Draft) | 2026-12-02 | First draft. |
| 0.2 | 2026-12-14 | Open questions decided; header naming by `label`, localised inventory suffix (also in CSV), no panel search. |

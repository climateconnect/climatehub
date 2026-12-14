# UI Guidelines

The start of a small design system for the Climate Connect app. It records the decisions we have made so that new features follow them. Add to it whenever a UI decision is made or a deviation is found.

## Baseline: Material Design

The frontend uses MUI, which implements [Material Design](https://m3.material.io/). Material Design is the guiding principle for all design decisions: when this document says nothing about a case, follow Material Design and MUI's defaults.

We may deviate from it. A deviation is a conscious decision and is written down here with its reason, so that it is applied everywhere and not only in one place.

## Dialogs (modals)

- **Close with the close icon.** Every dialog has a close icon (`CloseIcon` in an `IconButton`) on the left of the title. Escape and a click on the backdrop also close it. There is no separate "Cancel", "Back" or "Close" button for dismissing the dialog. Examples: `EventRegistrationModal`, `JoinRequestDialog`, `OwnJoinRequest` (withdraw confirmation), `GenericDialog`.
- **One main action.** The dialog has one contained (primary) button for its action. Its label must not wrap (`whiteSpace: "nowrap"`); on small screens it may take the full width.
- **Short titles.** The title names the action in a few words, ideally as a question for confirmations ("Leave team?"). Explanations go into the text, not the title. A title should fit on one line on a phone.
- **While sending:** disable the main button and the close icon and show a spinner in the button, so the action can't be sent twice and the dialog can't be closed half-way.
- **After an error the user can retry:** keep the dialog open, show the error, and let the user try again. Close it on success, or when the action can no longer be done (e.g. "already decided").

Known deviations still in the code (new dialogs must not copy them; move existing ones to the pattern above when they are touched):
- `ConfirmDialog` (used e.g. for leave team, unfollow, unlike, leave organisation) has two contained "Yes" / "No" buttons in addition to the close icon.
- `HubSupportersDialog` puts the close icon on the right (`GenericDialog`'s `closeButtonRightSide`).

## Feedback after an action

- **Use the snackbar.** After an action (sent, saved, left, withdrawn, failed), show the result with `showFeedbackMessage` from `FeedbackContext` (`success: true` or `error: true`).
- Don't pass feedback through the URL (`redirect(..., { message })` → `?message=…`). The message reappears on reload, stays in shared links and breaks when the URL has a tab hash (`#team`).
- Prefer updating the page in place (reload the data that changed) over a navigation, so the user stays where they were (same tab, same scroll position).

## Colours and themes

- **Use theme colours, never hard-coded ones,** for anything that carries meaning or branding: `primary`, `secondary`, `error`, `warning`, `success`, `info`, `background`, and our additions `contrast` and `header`.
- **Custom hub themes:** hubs can have their own theme (`hubThemeData` → `transformThemeData`). It replaces `primary`, `secondary`, `background.default`, `contrast` and `header`. So:
  - A colour taken from these palettes looks different on a custom hub. Check a new component on at least one custom hub, not only with the default theme.
  - Pair a background colour with its matching `contrastText`, so the text stays readable whatever colour the hub picks.
  - Don't rely on `primary` or `secondary` having a specific hue (e.g. for "positive" or "negative"); use the status colours (`success`, `error`, …) for meaning.
- **Always give MUI components with a `color` prop an explicit colour.** Example: a `Chip` without a colour gets the theme's `action.selected` (`#387077`, dark teal) as background with dark text, which is unreadable. For a neutral chip use `color="secondary"` (our theme variant: light grey with dark text).

## Texts and wording

- **Use terms consistently.** The same thing has the same name everywhere: in the button, the dialog title, the confirmation text and the feedback message. If the button says "Leave team", the dialog asks "Leave team?" and the feedback says "You have left the project team.", not "…left the project". Users connect the steps by the words; a different word suggests a different action.
- Every text exists in English and German (`frontend/public/texts/`).
- Keep texts short; don't repeat in the text what the title or the button already says.
- Don't put "successfully" in success messages; the snackbar's success style already says it.

## Responsive and checking

- Use MUI breakpoints (`theme.breakpoints`) for layout changes.
- Check new UI at phone width (about 360px) and in German, which usually has the longest texts. Look for wrapping buttons, titles over more than one line and text covered by buttons.
- In lists, put action buttons in the row's normal layout (flex), not in `ListItem`'s `secondaryAction`: that is absolutely positioned, reserves little space and lets long labels cover the text.

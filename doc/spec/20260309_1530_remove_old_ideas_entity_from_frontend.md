# Remove Old Ideas Entity from Frontend

**Status**: DRAFT (revalidated 2026-12-15 against master; decisions confirmed by Harald; System impact done by Archie; D3 revised and unread-badge point closed 2026-12-15)
**Type**: Cleanup / Technical Debt (frontend only, plus doc updates)
**Date and time created**: 2026-03-09 15:30 UTC
**Last revalidated**: 2026-12-15
**Date Completed**: TBD
**Related GitHub Issue**: https://github.com/climateconnect/climatehub/issues/1817
**Related Specs**:
- [`doc/mosy/architecture_overview.md`](../mosy/architecture_overview.md)
- [`doc/mosy/entities/system-entities.md`](../mosy/entities/system-entities.md): already marks "Innovation & Ideas" as deprecated
- [`20260814_1845_clean_up_orphaned_notification_references.md`](20260814_1845_clean_up_orphaned_notification_references.md): assumes the backend ideas app stays
- [`20260826_1129_remove_climate_match_backend.md`](20260826_1129_remove_climate_match_backend.md): assumes the backend ideas app stays

## Problem Statement

The old standalone "ideas" entity (the backend `ideas` app: `Idea`, `IdeaComment`, `IdeaSupporter`, `IdeaRating`, with its own idea board, idea group chats and idea notifications) is no longer used or reachable in the Climate Connect frontend. The idea board was removed long ago (722cfe0f9, #1375). But frontend code, texts, settings and UI branches that serve this dead entity are still there. Some of it is still rendered: the Settings page shows two email toggles for it, the chat page has an idea-specific branch, and the notification list has a fallback that builds broken links. This dead code confuses developers and users and should be removed. The Settings toggles are handled by a separate email-settings task (see D3).

**Important**: the **"idea" project type** (a `Project` with `project_type` = idea, type code `ID`) is a separate, active feature and must be preserved. This cleanup only targets the old standalone ideas entity.

**Core Requirements (User/Stakeholder Stated):**

1. Remove all frontend code, texts and UI related to the old standalone ideas entity. Exception: the two idea email settings on the Settings page stay for now (D3)
2. Preserve all "idea" project type functionality
3. No regression in browse, project, chat, settings and notification flows. The Settings page is not changed by this task
4. The cleanup must be verifiable: the verification searches (see below) return zero hits, apart from the listed exceptions
5. Produce a clear summary of every file changed
6. Mark the ideas entity as deprecated in the developer docs (frontend removed, backend still present, cleanup pending)

### Non Functional Requirements

- No new dependencies
- `yarn lint` passes
- Affected Jest tests pass (see Verification)
- Manual regression test of the live touchpoints (see Risk Assessment)

## Decisions (confirmed by Harald, 2026-12-15)

- **D1: Old idea notifications are hidden.** Notifications of the three old idea types render nothing. The current fallback in `Notification.tsx` goes. It links to `/projects/<idea slug>`, which is wrong: `notification.idea` is the old `Idea` entity, not a project. The hard-coded English "commented on your idea" text goes with it. The three entries stay in `NOTIFICATION_TYPES` as reserved placeholders, with a comment explaining why.
- **D2: Old idea group chats lose their special handling.** Chats that still have a `related_idea` then behave like normal group chats.
- **D3 (revised 2026-12-15 after Archie's analysis): The two old idea email settings are out of scope for this task.** `email_on_comment_on_your_idea` and `email_on_idea_join` only cover the old `Idea` entity: `IdeaComment` notifications (`climateconnect_api/utility/notification.py`) and `IdeaSupporter` joins (`ideas/utility/email.py`). Comments on projects of type idea use `email_on_comment_on_your_project`. They still cannot be removed from the frontend alone. The backend `settings_views.py` requires both keys in every save that includes `send_newsletter`, so removing the toggles would make every email-preferences save fail with a 400. A separate email-settings task already exists and will clean up the frontend (`SettingsPage.tsx`, `settings.json`) and the backend together. This task leaves the Settings page unchanged.
- **D4: Scope stays frontend-only**, plus the doc updates. The backend `ideas` app is a follow-up (see Out of Scope).
- **D5: Docs** mark the ideas entity as deprecated in this task.

## Scope Items

Status legend: **Done** = already removed on master, **To do** = part of this task.

### 1. Ideas components and texts

| Item | Status |
|---|---|
| `frontend/src/components/ideas/` (`IdeaRatingIcon`, `IdeaHubIcon`), nothing imports them | To do: delete |
| `frontend/public/texts/idea_texts.tsx` (`getIdeaTexts`) | To do: delete |
| `frontend/public/texts/texts.ts`: `getIdeaTexts` import, `"idea"` page type, the `idea` parameter (it feeds both `getIdeaTexts` and `getNotificationTexts`), and parameters that only served idea texts | To do |

### 2. Browse system: old ideas tab

| Item | Status |
|---|---|
| `BrowseContent` `ideas` ref | Done: 99507ee06 (#2229). The file was replaced by `BrowseContentBase.tsx` |
| `TabContentWrapper` `type === "ideas"` | Done: 99507ee06 (#2229). The file was removed |
| `MobileBottomMenu` `ideas` icon mapping | Done: e36de0ba2 (#2189) |
| `frontend/public/data/possibleFilters.ts`: `"ideas"` key branch and `getIdeasFilters` | To do |

### 3. Data operations

| Item | Status |
|---|---|
| `frontend/public/lib/parsingOperations.ts`: `"ideas"` branch and `parseIdeas` | To do |
| `frontend/public/lib/getDataOperations.ts`: `idea` parameter of `getDataFromServer` (no caller passes it) | To do |
| `frontend/public/lib/urlOperations.ts`: `idea` parameter of `getFilterUrl` (no caller passes it) and the `"idea"` filter-key exclusion | To do |
| `frontend/public/lib/filterOperations.ts`: `"ideas"` in the JSDoc type list | To do |

### 4. API calls and notifications

| Item | Status |
|---|---|
| `frontend/public/lib/messagingOperations.ts`: `joinIdeaGroupChat` (calls `/api/ideas/<slug>/join_chat/`, has no callers) and the `idea: resp.data.related_idea` mapping | To do |
| `CommentNotifications.tsx`: `IdeaCommentNotification` / `IdeaCommentReplyNotification` | Done: 99507ee06 (#2229) |
| `Notification.tsx`: the old `#ideas` URL construction | Done: replaced in 99507ee06 (#2229) by the fallback below |
| `Notification.tsx`: the idea-type rendering branch (fallback link to `/projects/<idea slug>`, hard-coded "commented on your idea") and the `idea` argument passed to `getTexts` | To do: remove, idea notifications render nothing (D1) |
| `Notification.tsx` `NOTIFICATION_TYPES`: `idea_comment`, `reply_to_idea_comment`, `person_joined_idea` | **Keep** as reserved placeholders. Add a comment saying the list is matched by index to the backend `Notification.NOTIFICATION_TYPES`, so the entries must stay until the backend changes (D1) |
| `frontend/public/texts/notification_texts.ts`: `joined_your_idea` key and the `idea` parameter | To do |
| `frontend/public/texts/notification_texts.ts`: `send_a_Message_to_welcome_them_in_the_group_chat` (added with the idea notifications in 8c76912c5, last use removed in #2229; found during implementation) | To do |
| `frontend/pages/_app.tsx`: `idea_supporter_chat` check | To do (D2) |

### 5. Chat: old idea group chats (D2)

| Item | Status |
|---|---|
| `relatedIdea` / `idea` prop chain: `pages/chat/[chatUUID].tsx` (`chat.idea`) → `MessagingLayout` → `ChatContent` → `Messages` (idea empty-chat text) | To do |
| `frontend/public/texts/chat_texts.json`: `here_you_can_discuss`, `everybody_who_clicked_join_is_in_this_group` | To do |
| Test mocks with `related_idea: null` in `ProjectPageRoot.test.tsx` and `ChatDrawer.test.tsx` | To do |

### 6. Profile navigation

| Item | Status |
|---|---|
| `ProfileRoot.tsx` `ideasRef` and `#ideas` fragment handling | Done: 99507ee06 (#2229) |

### 7. Settings (D3): out of scope

| Item | Status |
|---|---|
| `frontend/src/components/account/SettingsPage.tsx`: `email_on_comment_on_your_idea` and `email_on_idea_join` toggles | Out of scope: separate email-settings task |
| `frontend/public/texts/settings.json`: `email_on_comment_on_your_idea_text`, `email_on_new_idea_join_text` | Out of scope: separate email-settings task |

Constraint: this task must not change `SettingsPage.tsx` or `settings.json`. The backend requires both keys on every email-preferences save.

### 8. Unused texts

| Item | Status |
|---|---|
| `general_texts.json`: `ideas` | To do |
| `dashboard_texts.ts`: `create_idea`, `my_ideas` | To do |
| `profile_texts.tsx`: `your_ideas`, `this_users_ideas`, `not_involved_in_any_ideas_yet` | To do |
| `getHubTexts.ts`: `search_ideas_in_location` | To do |

Before removing a text key, confirm it has no dynamic usage.

### 9. Documentation (D5)

Mark the ideas entity as **deprecated** (frontend removed, backend still present, backend cleanup pending, link to issue #1817) in:
- `doc/architecture.md` (ideas app in the module tree, the module table, the `/api/ideas/` route list; also remove the frontend tree entries `pages/ideas/` and `src/components/ideas/`, which no longer exist)
- `doc/api-documentation.md` (the "Ideas" feature bullet and the Ideas endpoint section)
- `doc/domain-entities.md` (the Idea entities section and the references)

## Legitimate "idea" project type code (KEEP)

Do **not** change these:
- `src/types.ts`: `ProjectType` union containing `"idea"`
- `public/data/projectTypeOptions.ts`, `public/data/projectTypes.ts`, `public/data/projectTypeTexts.ts`
- `public/texts/project_texts.tsx`: all `*_idea` project type texts
- `public/texts/notification_texts.ts`: the project type label for `"idea"` (only `joined_your_idea` goes)
- `src/components/project/ProjectContent.tsx`, `src/components/profile/MiniProfileInput.tsx`, `src/components/shareProject/*` (idea type handling)
- `src/components/communication/chat/Message.tsx`, `public/lib/messageOriginOperations.ts`, `chat_texts.json` `chat_message_origin_idea` (`ID` is the idea project type code)
- Unrelated uses of the word "idea" (`about_texts.tsx`, `ExplainerBox.tsx`, feedback text in `communication_texts.tsx`, "projects & ideas" marketing copy, `LoggedOutLocationHubBox` / `dashboard_texts` `find_collaborators_for_your_idea`)

## AI Agent Insights and Additions

- **Revalidation 2026-12-15**: most of the browse, profile and comment-notification work was done in 99507ee06 (#2229) and e36de0ba2 (#2189). That refactor also added the idea notification fallback. Its comment wrongly assumes `notification.idea` is a project of type idea. The backend `get_idea` serializer method returns the old `Idea` entity's slug, so the link is broken.
- The notification type list is index-based on both sides (frontend `NOTIFICATION_TYPES`, backend `Notification.NOTIFICATION_TYPES`). Removing entries would shift every later type, from `organization_follower` onwards, and break the join-request notifications.
- Hidden idea notifications still count toward the unread badge. Closed 2026-12-15: there are 23 unread rows on prod, all from 2023 or earlier. This is an accepted minor impact, and the backend follow-up cleans them up (see System impact and Out of Scope).
- There are no `next.config.js` redirects for old idea URLs, and none are needed.

## Out of Scope / Follow-up: backend ideas app removal

The backend part is a separate task. On master (2026-12-15), these backend leftovers remain:
- The `ideas` app: in `INSTALLED_APPS` (`climateconnect_main/settings.py`), with all `/api/ideas/*` routes (`ideas/urls.py`, included in `climateconnect_main/urls.py`), models, serializers, views and utilities (including `ideas/utility/email.py`)
- `api/member/<slug>/ideas/` (`ListMemberIdeasView` in `climateconnect_api/views/user_views.py`); the frontend no longer calls it
- `Notification` model: `IDEA_COMMENT` / `REPLY_TO_IDEA_COMMENT` / `PERSON_JOINED_IDEA` types, `idea_comment` and `idea_supporter` FKs
- Notification serializer: `idea`, `idea_comment`, `idea_comment_parent`, `idea_supporter`, `idea_supporter_chat`
- `climateconnect_api/utility/notification.py`: IdeaComment notification and email handling
- `organization/utility/email.py`: idea comment email (builds `/hubs/<hub>?idea=<slug>#ideas` links)
- `UserProfile` fields `email_on_comment_on_your_idea` and `email_on_idea_join`, plus `settings_views.py` and the user serializer. These are covered by the **separate email-settings task**, which also removes the frontend toggles and texts (D3)
- **Unread idea notifications**: on prod (read-only count, 2026-12-15) there are 23 unread `UserNotification` rows of types 13–15, all from 2023 or earlier. After this task they can no longer be cleared from the UI. The backend ideas cleanup must mark them as read or delete them (see System impact, "Unread badge")
- `get_idea_supporter_chat` uses `.get(related_idea=...)`. It raises an error if the idea chat is missing (see System impact)
- `chat_messages`: `MessageParticipants.related_idea`, `chat_setup.py`, the `related_idea` field in the message serializer
- `ContentShares.idea` (`climateconnect_api/models/content_shares.py`, `utility/content_shares.py`)
- Management commands `cleanup_locations` and `create_location_reference_test_data`, which use `Idea`

**Dependencies to watch**: `20260814_1845_clean_up_orphaned_notification_references.md` and `20260826_1129_remove_climate_match_backend.md` both assume the ideas app stays. The follow-up must be coordinated with them.

## Verification

### Searches (frontend `src/`, `pages/`, `public/`)

These must return zero hits:
- `getIdeaTexts`, `idea_texts`, `IdeaRatingIcon`, `IdeaHubIcon`
- `parseIdeas`, `getIdeasFilters`
- `/api/ideas/`, `joinIdeaGroupChat`
- `#ideas`, `?idea=`
- `relatedIdea`, `related_idea`, `idea_supporter_chat`
- `joined_your_idea`, `commented on your idea`, `send_a_Message_to_welcome_them_in_the_group_chat`
- `here_you_can_discuss`, `everybody_who_clicked_join_is_in_this_group`
- `your_ideas`, `this_users_ideas`, `not_involved_in_any_ideas_yet`, `search_ideas_in_location`, `my_ideas`

Expected exceptions:
- `idea_comment`, `reply_to_idea_comment`, `person_joined_idea`: only as the reserved placeholders in `NOTIFICATION_TYPES`
- `email_on_comment_on_your_idea`, `email_on_idea_join`, `email_on_comment_on_your_idea_text`, `email_on_new_idea_join_text`: expected hits, only in `SettingsPage.tsx` and `settings.json` (D3, separate email-settings task)
- `create_idea`: none expected (`create_idea_*` keys disappear with `idea_texts.tsx`)

### Automated

- `yarn lint`
- Jest: `Notification.joinRequests.test.tsx` and other notification tests, `ChatDrawer.test.tsx`, `ProjectPageRoot.test.tsx`, `Message.test.tsx`, browse tests (`BrowseContentBase.test.tsx`, `components/browse/__tests__`)

### Manual

See the live touchpoints in the Risk Assessment.

## Risk Assessment

**Low to medium risk.** Most of the code is dead, but these **live touchpoints** still render or process idea-related data and need regression checks:
- **Chat page** (`/chat/[chatUUID]`): a chat with no messages (empty-chat text), a group chat, a private chat, and, if one exists in the test data, an old idea group chat
- **`_app.tsx`**: notification handling while a chat is open. Notifications for the open chat must still be suppressed or marked as before.
- **Notifications**: the bell list, including the join-request notifications (types 18–21, which depend on the index mapping), with idea notifications present and hidden. Accepted minor impact: unread idea notifications still count toward the badge (23 rows on prod, all from 2023 or earlier; the backend follow-up cleans them up)

Not a touchpoint of this task: the **Settings page** stays unchanged (D3).
- **Browse**: projects, organisations and members tabs, and filtering
- **Idea project type**: creating, viewing and editing a project of type idea

**Mitigation**: keep the notification type placeholders, preserve the keep-list, run the Jest suites above.

## Impact Assessment

**Positive**: less code, no broken idea notification links, a clear line between the idea project type and the old entity, and docs that show the current state.

**No impact**: the idea project type, project and event browsing, notifications for projects and organisations, and backend behaviour.

## System impact

Analysed by Archie on 2026-12-15 against master.

### Actors, flows and entities

| Area | Impact |
|---|---|
| Actors | Logged-in user only. No admin or organisation actor flow changes. |
| Flows (`doc/mosy/flows/`) | None. No Mosy flow describes the old Idea entity. The "Project/Event/Idea Creation" flow, the "Contact" flow (origin chip for project/idea/event) and the join request flow refer to the **idea project type** and stay unchanged. |
| Entities | No entity changes. `Idea`, `IdeaSupporter`, `IdeaRating`, `MessageParticipants.related_idea` and notification types 13–15 stay in the backend. The frontend stops reading them. `system-entities.md` gets a deprecation note (see below). |
| REST API | No contract change. No OpenAPI / AsyncAPI spec exists under `doc/mosy/`. The frontend stops calling `/api/ideas/<slug>/join_chat/` (it already had no callers). |
| Backend | Untouched (D4). |

### Live touchpoints and what changes for the user

1. **Notification bell (D1)**: notifications of types 13–15 render nothing. `NOTIFICATION_TYPES` keeps all 22 entries, so types 16–21 (organisation follower, org project published, join request outcomes) keep their index. Confirmed: the backend `get_project` returns nothing for idea notifications and `get_idea` returns the old `Idea` slug, so the current fallback always links to `/projects/<Idea slug>`, which is a broken or wrong link.
2. **Chat page (D2)**: a chat with `related_idea` and no messages shows the normal group-chat empty text. Private chats, group chats and the message origin chip (`ID` = idea project type) are not affected. `ChatDrawer` also calls `getChat` but never used `idea`.
3. **`_app.tsx` (D2)**: open-chat notifications are still matched by `chat_uuid`. Only the `idea_supporter_chat` match goes, which only `person_joined_idea` (type 15) notifications carry.
4. **Settings page (D3)**: no change in this task. The conflict below was resolved by deferring the setting to the separate email-settings task.
5. **Browse, profile, hub texts**: dead code only, no visible change. The `"idea"` filter-key exclusion in `urlOperations.ts` is redundant: filters are pre-filtered to keys from `possibleFilters`, and no filter has the key `idea`. Old `?idea=` URLs (still produced by old idea comment emails) are ignored as before.

### Resolved: Settings save breaks if the two keys are removed (D3)

`SettingsPage.tsx` builds the email preferences payload only from `possibleEmailPreferences`. The backend `/api/account_settings/` (`settings_views.py`) returns **400 "Required parameter missing"** when `send_newsletter` is present and any key in its list is missing. That list includes `email_on_comment_on_your_idea` and `email_on_idea_join`. If the two toggles are removed as specified, **every save of email preferences fails**. That breaks the constraint in section 7 and core requirement 3.

This needs a decision before implementation. The options all touch an approved decision (D3 or D4) or the verification list:
- (a) The frontend still sends the two keys with their current values from the loaded settings, but hides the toggles. Then `email_on_idea_join` and `email_on_comment_on_your_idea` must become expected exceptions in the verification searches.
- (b) The backend validation stops requiring the two keys. This is a small backend change and contradicts D4.
- (c) Move the Settings part of D3 to the backend follow-up.

**Resolution (Harald, 2026-12-15)**: none of (a), (b) or (c) as written. The Settings part is deferred to the **separate email-settings task** that already exists. That task cleans up the frontend and the backend together. D3 was revised, and this task leaves `SettingsPage.tsx` and `settings.json` unchanged.

### Unread badge (closed 2026-12-15)

Yes, hidden idea notifications still count, and after this task they can no longer be cleared from the UI:
- Backend: `ListNotificationsView` returns every `Notification` whose `UserNotification.read_at` is null for the user. It does not filter by type, and the page size is 20 (`NotificationsPagination`).
- Frontend: `_app.tsx` `getNotifications` stores `results` (first page only). `Header.tsx` shows `notifications.length` as the badge and renders the list. When the list is not empty, no placeholder is shown.
- Today an idea notification can be marked read in two ways: by clicking the fallback (`GenericNotification` calls `set_user_notifications_read`), or for type 15 by opening the old idea chat (`_app.tsx` `idea_supporter_chat`). **This task removes both.**
- Result: unread idea notifications stay unread forever. They inflate the badge count and take slots on the 20-item first page. A user whose only unread notifications are idea notifications sees a badge number and an empty dropdown.
- Not affected: the unread email reminder (`climateconnect_api/tasks.py`) only counts `PRIVATE_MESSAGE`.
- Recommendation: count unread `UserNotification` rows with `notification_type` 13–15 on prod before release. If there are any, mark them read (or delete them) as a data cleanup in the backend follow-up, or schedule that cleanup together with this release. A frontend badge filter would be a scope extension and is not proposed.

**Prod count (read-only, 2026-12-15)**, unread `UserNotification` rows by type:

| Type | Rows | Users | Newest |
|---|---|---|---|
| 13 `idea_comment` | 6 | 5 | 2023-07-16 |
| 14 `reply_to_idea_comment` | 0 | 0 | none |
| 15 `person_joined_idea` | 17 | 12 | 2023-11-14 |

Two users have only idea notifications unread. They will see a badge number with an empty dropdown.

**Decision (Harald, 2026-12-15)**: these are few, and all date from 2023 or earlier (23 rows). The badge effect is an **accepted minor impact** of this task. The backend ideas cleanup marks these notifications as read or deletes them. Nothing is scheduled with this release, and nothing more is open on this point.

### Data contract: fields the backend still sends

- `related_idea` on `GET /api/chat/<uuid>/`: `getChat` maps fields one by one. Once the `idea: resp.data.related_idea` mapping is gone, the field is simply not read. No TypeScript type declares it.
- `idea`, `idea_comment`, `idea_comment_parent`, `idea_supporter`, `idea_supporter_chat` on notifications: notifications are untyped (`any`). After this task, nothing reads these fields. Extra JSON fields are harmless.
- Jest: removing `related_idea: null` from the mocks in `ProjectPageRoot.test.tsx` and `ChatDrawer.test.tsx` changes no behaviour, because no code under test reads it. The mocks then differ slightly from the real backend response, which is acceptable.
- Existing backend risk, not changed by this task: `get_idea_supporter_chat` uses `.get(related_idea=...)`. It raises an error if the idea chat is missing, which would make `/api/notifications/` fail. Note this for the backend follow-up.

### Old Idea entity vs. idea project type

All "To do" items in sections 1–8 were checked. They belong to the old `Idea` entity. Keep these:
- `urlOperations.ts`: the `BROWSE_TYPE_TO_PATH` JSDoc ("the projects page also includes ideas and events") means the idea project type.
- `notification_texts.ts`: the `"idea"` label in `getProjectTypeTerms`.
- The `ID` origin code in `messageOriginOperations.ts` / `Message.tsx`.
- `dashboard_texts` `create_idea` / `my_ideas` and `general_texts` `ideas` have no static or dynamic use (checked browse, hub and header for `texts[...]` lookups).

### Mosy spec changes

- `doc/mosy/entities/system-entities.md`: the "Innovation & Ideas (deprecated)" section now says the frontend no longer uses the entity, the backend is still present, and the cleanup is tracked in #1817. A note was added that the `MessageParticipants` → `Idea` link is ignored by the frontend. A note was added that notification types 13–15 are reserved placeholders.
- No other Mosy files are affected.

## Log

- 2026-03-09: Spec created (DRAFT).
- 2026-12-15: Revalidated against master. Items done in 99507ee06 (#2229) and e36de0ba2 (#2189) are marked. The new idea notification fallback (broken link), the settings toggles, the chat idea chain, the `_app.tsx` check and unused texts were added. Line numbers were replaced with file + symbol. Decisions D1–D5 were confirmed by Harald. The GitHub issue (#1817) was linked. Backend leftovers were moved to Out of Scope. Next step: Archie for system impact analysis.
- 2026-12-15: Archie filled in System impact and updated `doc/mosy/entities/system-entities.md`.
- 2026-12-15: D3 revised. The Settings email toggles are out of scope, because the backend requires both keys on every save; the separate email-settings task handles them. Archie's options (a)/(b)/(c) were resolved by deferring to that task. Unread-badge point closed after a prod count (23 rows, all from 2023 or earlier): accepted minor impact, cleaned up in the backend follow-up.
- 2026-12-15: Implemented on branch `remove-old-ideas-frontend`. Also removed the unused `send_a_Message_to_welcome_them_in_the_group_chat` key and the stale `pages/ideas/` / `src/components/ideas/` lines in `doc/architecture.md` (both approved by Harald). Lint, type check and full Jest suite pass.

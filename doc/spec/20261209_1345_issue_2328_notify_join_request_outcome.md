# Project Join Requests: Notify the requester and the other admins about the outcome of a request

**Status**: READY FOR IMPLEMENTATION (scope, texts, links, System impact and all open questions settled 2026-12-09)
**Type**: Feature, small to medium, full-stack, **in-app notifications only** (no new emails): new notification types (backend + frontend display and texts), project-type-aware texts, a fix to when join request outcome notifications are marked as read, and toggle-dependent links for the existing "wants to join" notification and email. No new endpoint. Additive fields on the notification payload.
**Date created**: 2026-12-09
**GitHub Issue**: [#2328](https://github.com/climateconnect/climatehub/issues/2328) "Project join request - Notify user and other admins about outcome of request" (milestone "Join Requests v2")
**Based on**: `master` after the merge of `project-join-request-v2-improvements` (#2458). That branch changed the chat, the join button, the team tab and the dialog, not the approve / reject endpoint or the notification code.

**Part of Epic**: "Join Requests v2". **Built for feature toggle `PROJECT_JOIN_REQUEST_CONFIRMATION` = on** (still off in production). With the toggle off nothing new must break, and the existing "wants to join" links stay as they are (AC-10).

**Related**:
- #2080 (`20261201_1000_issue_2080_clear_join_request_notifications_after_decision.md`): deletes the admins' "wants to join" notifications when a request is decided. Already done. This task adds the outcome notifications and must not be affected by that clean-up.
- #2309 (`20261026_1000_issue_2309_store_admin_who_decided_join_request.md`): stores `decided_by` on the request. That is how we know who decided.
- #2310 (`20261109_1000_issue_2310_show_join_request_dialog.md`): the request dialog and the `?join_request={id}` deep link.
- #2308 (`20261126_1000_issue_2308_join_request_message_in_admin_email.md`): the "wants to join" admin email whose link changes here.
- #2377, #2350: delete requests (and, by cascade, their notifications) on direct add / leave. See Risks.
- #2424: cancelling a join request. Notifications about a cancellation belong there, **not here**.

**Touches** (areas, not a design):
- `backend/organization/views/project_views.py`: `ManageJoinProjectView.post` (approve / reject endpoint)
- `backend/organization/utility/notification.py` (`create_project_join_request_approval_notification`, `clear_project_join_request_notifications`)
- `backend/organization/utility/email.py` (`send_join_project_request_email`, link only)
- `backend/climateconnect_api/models/notification.py` (notification types; a new choice needs a migration)
- `backend/climateconnect_api/serializers/notification.py` and `ProjectNotificationSerializer` in `backend/organization/serializers/project.py` (notification payload)
- `backend/feature_toggles/utility.py` (existing helper, used, not changed)
- `frontend/src/components/communication/notifications/Notification.tsx` and `GenericNotification.tsx` (type list, rendering, links, click behaviour)
- `frontend/src/components/project/ProjectTeamContent.tsx` (marks type 10 read on mount, see "Mark-as-read bug")
- `frontend/public/texts/notification_texts.ts`
- Backend tests next to `backend/organization/tests/test_rejoin_project_team.py` and `test_join_request_email_message.py`; frontend tests for the notification renderers and `ProjectTeamContent`
- Docs: `doc/mosy/flows/project-join-request-flow.md`, `doc/mosy/entities/system-entities.md` (`Notification`), `doc/api-documentation.md` (notification payload); details in System impact §8

---

## Deviation from the issue

Decided by the maintainer (Harald) on 2026-12-09:

- **No new emails in this task.** The issue asks for an approval email and a rejection email to the requester. Both are dropped here, together with the Mailjet templates, template settings / env variables and the email setting question. First the in-app notifications must be reliable (see the mark-as-read bug below, which is pulled into scope). Requester emails may follow in a later task.
- **Added to scope**: the existing "wants to join" notification and email link directly to the request when the toggle is on (was open question D6), and the requester's existing approval text is replaced (fixes the DE typos "Project" / "in's").
- **Added to scope**: lock and re-check the request inside the decision transaction, so two admins deciding at the same moment cannot both succeed (Decision 13).

---

## Problem Statement

When a project admin decides on a join request, the people involved are hardly told:

- **Requester, approved**: gets an in-app notification, but in practice **never sees it** (see the bug below).
- **Requester, rejected**: gets **nothing**. From their side the request just stays unanswered.
- **Other project admins**: when a request comes in, every admin gets the "wants to join" notification. When one admin decides, #2080 now removes that notification for everyone, but the other admins are **not told what happened**. A request they knew about simply disappears.

In addition, the "wants to join" notification and email lead to the general list of open requests (`?show_join_requests=true`) instead of the request itself, although the request dialog (`?join_request={id}`) exists since #2310.

### Mark-as-read bug (in scope)

`ProjectTeamContent` marks every `project_join_request_approved` (type 10) notification of the project as read as soon as the team content mounts, for whoever is viewing the page. The requester's "accepted" notification is therefore marked read within seconds to minutes of being created, before they ever open the bell. Local evidence (maintainer, 2026-12-09): the three most recent type 10 `UserNotification` rows on project `ux-demo-projek1` have `read_at` 15 s, 73 s and about 5 min after `created_at`, and the maintainer never saw them. The bell only lists unread notifications, so a notification marked read this way is gone.

**What we want**:
1. On approval, the requester keeps getting an in-app notification (new text), and it actually reaches them.
2. On rejection, the requester gets an in-app notification.
3. On approval or rejection, every **other** current admin of the project gets an in-app notification that says who decided and what, linking to that request.
4. These join request outcome notifications stay unread until the user deals with them in the bell, not merely because they visited a page.
5. With the toggle on, the "wants to join" notification and email open the request itself.

**Why it matters**: requesters learn the outcome, a rejection is not met with silence, admins keep track of their team's decisions without stepping on each other, and admins land directly on the request they were told about.

### Current state (verified in the code on master, 2026-12-09)

- `ManageJoinProjectView.post` checks the request (404 / 409 / 400), then inside one `transaction.atomic()` block:
  - approve: `approve_request(decided_by=...)`, then `create_project_join_request_approval_notification(request_id)` (type 10, one `UserNotification` for the requester);
  - reject: `reject_request(decided_by=...)`, no notification;
  - both: `clear_project_join_request_notifications(request_id)` (#2080).
- `clear_project_join_request_notifications` deletes only `UserNotification` rows whose notification is of type `JOIN_PROJECT_REQUEST` (9) for that request. Notifications of other types linked to the same request are not touched, whatever the order of the calls. The new notifications must keep it that way (AC-6).
- The "wants to join" notification goes to `get_project_admin_creators(project)` (roles "Super-Admin" and "Administrator"), together with an email per admin (`send_join_project_request_email`). The email's link is built in the backend: `/projects/{slug}?show_join_requests=true`, plus `&hub=` when `get_common_related_hub` finds a common hub, with the language prefix.
- `Notification` has a `membership_request` foreign key (cascade on delete) and a free `text` field. It has no field for the acting user. `MembershipRequests.decided_by` (#2309, `SET_NULL`) holds the deciding admin.
- `NotificationSerializer` exposes `project` (via `get_project_info` → `ProjectNotificationSerializer`: `name`, `url_slug`, `image` only) and `membership_requester`. It does **not** expose the request id, who decided, or the project type.
- Frontend: `NOTIFICATION_TYPES` in `Notification.tsx` is an index list that must match the backend type numbers. The join request notifications build their links in the frontend from the page's `hubUrl` (`?hub=...`): "wants to join" → `?show_join_requests=true`, approval → `#team`. The approval text is `project_accepted_you_as_a_member` in `notification_texts.ts` (DE has the typos "Project" and "in's").
- Type-aware texts already exist elsewhere, e.g. `contact_chat_context_term` in `frontend/public/texts/project_texts.tsx` reads `project?.project_type?.type_id` (`project` / `idea` / `event`).
- **How notifications are marked read today**:
  - The bell lists only unread `UserNotification` rows (`read_at` empty). Marking read goes through `POST /api/set_user_notifications_read/` (`setNotificationsRead` in `pages/_app.tsx`).
  - Clicking a notification in the bell (`GenericNotification`) only **navigates** to its link; it does not mark anything read. Only the close (X) button marks that one notification read and hides it.
  - Read state is otherwise set by the **destination page**, per type and project, via `handleReadNotifications` (in `ProjectPageRoot`, `pages/projects/[projectId]/index.tsx`, `AccountPage`) or, for comment notifications, by `getNotificationsToSetRead` in `_app.tsx` on page load.
- `JoinRequestDetailDialog` (opened by `?join_request={id}`, toggle on) shows status, "approved by / rejected by" and the date.
- **Backend toggle reads**: `feature_toggles/utility.py` has `is_feature_enabled(name, environment, default)` and the wrapper `is_feature_enabled_for_current_environment(name, default)`. The wrapper is already used outside the toggle app (`location/providers.py`, `LOCATIONIQ_AUTOCOMPLETE`). The environment comes from `settings.FEATURE_TOGGLE_ENVIRONMENT`: the env variable `FEATURE_TOGGLE_ENVIRONMENT`, else `ENVIRONMENT` (default `development`; `test` maps to `development`). The staging slot runs the production artifact, so it needs `FEATURE_TOGGLE_ENVIRONMENT=staging` to read the staging column. The frontend detects its environment from the request host, so frontend and backend agree only if that variable is set correctly. Results are cached for 5 minutes.

### Domain notes

- "Admin" means the roles that receive the request notification and can decide on requests: Super Admin ("creator", `ALL_TYPE`) and Administrator (`READ_WRITE_TYPE`). `get_project_admin_creators` and the decide permission select the same people (System impact §3); neither filters `is_active` (Decision 11).
- A "project" can be of type project, idea or event (`project_type.type_id`). Requester texts name the type; admin texts do not.
- German wording: "Mitmachanfrage" (never "Beitritt"), the English word "Event", German quotation marks „…".
- Only project join requests are reachable today; organisation join requests are out of scope.

---

## Decisions (maintainer, 2026-12-09)

1. **In-app only, no new emails** (see *Deviation from the issue*).
2. **Rejection is notified**: the requester gets an in-app notification; other admins are notified as for approval.
3. **Admins** = all current admins of the project (see Domain notes), **except the one who decided**. Cleaning up the old "wants to join" notification is #2080's job and is not re-implemented here.
4. **Feature toggle**: built for `PROJECT_JOIN_REQUEST_CONFIRMATION` = on. Only the "wants to join" links depend on the toggle (decision 7).
5. **Outcome links**:
   - requester, approved: `/projects/{slug}#team` (unchanged);
   - requester, rejected: the project page `/projects/{slug}`;
   - other admins: `/projects/{slug}?join_request={id}`;
   - all with `?hub=` when there is hub context, as for the existing join request notifications. The requester's notifications do not link to the request itself.
6. **Mark-as-read**: the outcome notifications stay unread until the user interacts with them in the bell. The mount-time marking of type 10 is a bug and is fixed here.
7. **"Wants to join" links follow the toggle** (was D6): toggle on → `/projects/{slug}?join_request={id}` (with hub); toggle off → `?show_join_requests=true` as today. The email reads the toggle in the backend, the in-app notification in the frontend.
8. **Texts** as in the next section (was D4).
9. **Cancellation** (requester withdraws) is #2424, not part of this task.
10. **Read behaviour of other notification types stays as it is** (was O1). Principle: a notification is marked read once the user has seen what it refers to, not merely because they visited a page. Checked locally by the maintainer: comments show on the main project tab and in the discussion tab, so marking them read on page load is correct; followers and likes are marked read when their list opens; the other types follow the same "seen" logic. The only violation is type 10 (team tab mount), fixed here (AC-7). No general "click marks read" change for all types.
11. **Admin set without `is_active` filter** (was OQ-1): use `get_project_admin_creators` unchanged (minus decider and requester). The `ProjectMember.is_active` debt keeps showing up in places like this; its removal gets higher priority, separately from this task.
12. **Seeing the team tab does not mark "wants to join" read** (was OQ-2). An admin can easily miss requests on the tab, and too many requests have gone unhandled already, likely because the old notification was cleared too early. The notification stays visible until the admin has actually looked at the individual request. This also applies to the open-requests side button and old `?show_join_requests=true` links: with the toggle on they only switch to the team tab and mark nothing read (was OQ-3).
13. **Lock and re-check the request inside the decision transaction** (System impact §4, beyond the issue). Two admins can decide at the same moment; as a multi-user application we handle that properly: `select_for_update` + still-pending check inside the transaction, 409 otherwise, nothing created.

---

## Texts (decided 2026-12-09)

`{name}` is the project's name, `{user}` the requester's full name, `{admin}` the deciding admin's full name. Where a text says `project|idea|event`, the wording follows the project type; when the type is missing, use the "project" wording.

| Notification | EN | DE |
|---|---|---|
| Requester, **accepted** (replaces `project_accepted_you_as_a_member`) | `Your request to join the team of the project\|idea\|event "{name}" was accepted.` | `Deine Mitmachanfrage für das Projekt\|die Idee\|das Event „{name}" wurde angenommen.` |
| Requester, **declined** (new) | `Your request to join the team of the project\|idea\|event "{name}" was declined.` | `Deine Mitmachanfrage für das Projekt\|die Idee\|das Event „{name}" wurde abgelehnt.` |
| Other admins (new, no type word) | `{admin} accepted\|declined {user}'s request to join "{name}".` | `{admin} hat die Mitmachanfrage von {user} für „{name}" angenommen\|abgelehnt.` |
| Other admins, **deciding admin unknown** (fallback) | `{user}'s request to join "{name}" was accepted\|declined.` | `Die Mitmachanfrage von {user} für „{name}" wurde angenommen\|abgelehnt.` |

The "wants to join" text is unchanged.

---

## User Stories

- As a requester whose request was accepted, I see the notification in my bell until I open it.
- As a requester whose request was declined, I am told instead of being met with silence.
- As a project admin, when a colleague accepts or declines a request, I am told who decided what, and I can open the request to see the details.
- As the admin who decided, I am not notified about my own decision.
- As a project admin, the "wants to join" notification and email take me straight to that request.

---

## Acceptance Criteria

### AC-1: Approval notification to the requester
On approval, the requester gets an in-app notification (type 10) with the new "accepted" text (see *Texts*), worded by project type, linking to `/projects/{slug}#team` (with `?hub=` when there is hub context). Existing type 10 notifications show the new text as well.

### AC-2: Rejection notification to the requester
On rejection, the requester gets a new in-app notification with the "declined" text, worded by project type, linking to the project page `/projects/{slug}` (with `?hub=` when there is hub context).

### AC-3: Outcome notification to the other admins
On approval or rejection, every current admin of the project except the deciding admin gets one in-app notification with the admin text (accepted / declined), linking to `/projects/{slug}?join_request={id}` (with `hub=` when there is hub context). Opening the link shows the request with its current state (approved / rejected, by whom, when). If the deciding admin is unknown (e.g. account deleted, `decided_by` empty), the fallback text is shown.

### AC-4: No notification for the deciding admin
The admin who approved or rejected gets no outcome notification. The requester gets only the requester notification, never the admin one.

### AC-5: Failed decisions notify nobody
If the decision fails (404, 409 already decided, 400 invalid, 500), no outcome notification is created. Two admins deciding at once: only the one who succeeds triggers notifications. Notifications are created atomically with the decision.

### AC-6: Not wiped by the #2080 clean-up
After a decision, the new outcome notifications (requester and admins) exist and are unaffected by `clear_project_join_request_notifications`. The #2080 behaviour (the "wants to join" notification removed for all admins) is unchanged. A test proves both in the same request.

### AC-7: Outcome notifications stay unread until the user interacts with them
- The requester's approval and rejection notifications and the admins' outcome notifications stay unread (and in the bell) until the user clicks that notification in the bell, or dismisses it there with the close button.
- Clicking the notification marks **that** notification read and then opens its link.
- Merely visiting the project page, the team tab, or opening the request in some other way, does **not** mark them read. In particular, the current mount-time marking of type 10 in `ProjectTeamContent` no longer happens.
- Other notification types keep their current read behaviour (Decision 10), except type 9 as described in AC-7b.

### AC-7b: "Wants to join" notification is marked read once the request has been seen (toggle on)
Principle: a "wants to join" (type 9) notification is marked read when the admin has actually seen the request, not when they merely land on the project page. With the toggle on, it is marked read when the admin:
- clicks it in the bell (same click handling as AC-7), or
- opens that request's detail dialog (`?join_request={id}` / `JoinRequestDetailDialog`), whether from a link or from the list.

Nothing else marks it read with the toggle on (Decision 12). In particular, `toggleShowRequests` (the open-requests side button and old `?show_join_requests=true` links) only switches to the team tab and no longer marks the project's type 9 notifications read. With the toggle off, `toggleShowRequests` keeps marking them read as today.

Opening the dialog of one request marks only that request's notification read. Decided requests are handled by #2080 (deleted), unchanged.

### AC-8: Notification payload
The notification payload gains, additively:
- the project type for notifications that carry a project (so the frontend can choose the wording); existing fields unchanged;
- the join request id for join request notifications ("wants to join" and outcome), so the frontend can link to `?join_request={id}`;
- the deciding admin's display name (or nothing, when unknown) for the admin outcome notification.

Exact shape: System impact §2.

### AC-9: Frontend display
The new notification types appear in the notification list with their texts (EN + DE) and a sensible icon / avatar, consistent with the existing join request notifications. `NOTIFICATION_TYPES` in the frontend matches the backend numbering. Missing data does not break the list.

### AC-10: "Wants to join" links follow the toggle
- **In-app** ("wants to join" notification, built in the frontend): toggle on → `/projects/{slug}?join_request={id}` (with `hub=` when there is hub context); toggle off → `/projects/{slug}?show_join_requests=true` (with hub) as today. The toggle is read with the frontend's existing toggle check (`PROJECT_JOIN_REQUEST_CONFIRMATION`, default off).
- **Email** ("wants to join" email to admins, built in the backend): toggle on → `/projects/{slug}?join_request={id}`, toggle off → `?show_join_requests=true`; hub parameter and language prefix as today. The toggle is read with the existing backend helper for the current environment (`settings.FEATURE_TOGGLE_ENVIRONMENT`), default off.
- Email subject, text and template variables are otherwise unchanged; only the value of `url` differs. No Mailjet template change.

### AC-11: Tests
- Backend: approve and reject; a project with at least two admins (decider excluded, other admin notified); 409 on a second decision (no extra notifications); the #2080 interaction (AC-6); the payload fields (AC-8), including a missing `decided_by` and a project of each type; the "wants to join" email `url` with the toggle on and off, with and without hub.
- Tests control the toggle explicitly (both states) rather than relying on the toggle table's content or cache.
- No real emails: tests that create a "wants to join" notification patch `send_join_project_request_email` (or create the rows directly); the email-link tests mock `send_email` at its import location; tests that don't assert on `UserNotification` rows patch `create_user_notification`. Details in System impact §6 and §8. Local `.backend_env` has Mailjet IDs that CI does not have.
- Frontend: the new renderers and texts (each project type, missing type, fallback admin text), links with and without hub, the "wants to join" link with the toggle on and off, click marks only the clicked notification read, and visiting the team tab does not mark type 10 read. For type 9 with the toggle on (AC-7b): bell click marks it read; opening the request's dialog marks only that request's notification read; the side button / `?show_join_requests=true` (team tab) and landing on the project page mark nothing read; toggle off unchanged (`toggleShowRequests` still marks type 9 read).

### AC-12: Documentation
`doc/mosy/flows/project-join-request-flow.md` describes who is notified about a decision, the texts' logic, the links (including the toggle-dependent "wants to join" links, replacing the note that this is "a separate task") and when the notifications are marked read. `doc/mosy/entities/system-entities.md` has an up-to-date `Notification` entry. `doc/api-documentation.md` describes the new payload fields and type numbers. Details in System impact §8.

---

## Constraints

- No new endpoint. Changes to the notification payload must be additive.
- Adding notification type choices needs a migration of the `Notification` model (choices only, no data change). New type numbers continue the existing sequence; frontend list updated in the same change.
- The mark-as-read fix must not change the read behaviour of other notification types (Decision 10).
- Use the existing toggle helpers; no new toggle, no change to the toggle app.
- Backend style per `backend/agent.md`; `make format`; `yarn lint` and `yarn format` for frontend.

---

## System impact

Archie, 2026-12-09, checked against the code on `master` (same code as this branch).

### Actors and flow

| | |
|---|---|
| **Actor** | Project admin (Super Admin or Administrator) who decides; requester; the other project admins |
| **Action** | Admin approves or rejects a pending join request; the system notifies the requester and the other admins in-app |
| **Entities** | `MembershipRequests` (status, `decided_by`), `Notification`, `UserNotification`, `Project` (`project_type`), `ProjectMember` / `Role` (admin set), `FeatureToggle` (read only) |
| **Metrics** | none new |
| **Technical components and APIs** | `POST /api/projects/<url_slug>/request_membership/<approve\|reject>/<request_id>/` (unchanged contract), `GET /api/notifications/` and `POST /api/set_user_notifications_read/` (additive payload fields), the "wants to join" email (`url` value only) |
| **Produced events** | Notification types 10 (existing), 18, 19, 20 (new); no live push (`send_out_live_notification` is not used by the join request notifications today, and that stays so) |
| **Triggered by** | Approve / Decline in `JoinRequestDetailDialog` (toggle on) or in the legacy `ProjectRequestersDialog` (toggle off). The backend behaviour does not depend on the toggle. |

### 1. Data model and migration

New `Notification.NOTIFICATION_TYPES` choices, continuing the sequence after `ORG_PROJECT_PUBLISHED = 17`:

| No. | Name | Recipient | Rows |
|---|---|---|---|
| 10 | `project_join_request_approved` (existing) | requester | 1 `Notification` + 1 `UserNotification` |
| 18 | `project_join_request_rejected` | requester | 1 `Notification` + 1 `UserNotification` |
| 19 | `project_join_request_approved_admins` | other admins | 1 shared `Notification` + 1 `UserNotification` per recipient |
| 20 | `project_join_request_rejected_admins` | other admins | 1 shared `Notification` + 1 `UserNotification` per recipient |

- All new rows set `membership_request` to the decided request; no other field is set (`text` stays empty, like type 10).
- **One type per outcome for the admins, not one type plus status lookup.** The outcome is fixed when the notification is created; text and link follow from the type alone, without reading the live request status at render time. It also mirrors the requester side (10 / 18).
- **"Who decided" is read from `MembershipRequests.decided_by` when the payload is built, not stored on the notification.** It is the same value for every admin sharing the one `Notification` row, so sharing stays correct. Storing it would need a new column (not "choices only"). `decided_by` is `SET_NULL`, so a deleted admin account gives an empty value, which is the fallback text case in AC-3.
- Migration in `climateconnect_api`: `AlterField` on `notification_type` choices only, no data migration. Also correct the model comment that points to `Notification.js` (now `Notification.tsx`).

### 2. Notification payload (additive)

| Field | Where | Value | Query cost |
|---|---|---|---|
| `project.project_type` | `ProjectNotificationSerializer` (all notifications that carry a `project`) | The same object other project payloads use (`ProjectTypesSerializer`: `type_id`, `name`, `original_name`, `icon`, `help_text`), so `project?.project_type?.type_id` works unchanged with `getTexts`. | None. `project_type` is a column on `Project`; the type objects are in memory. |
| `membership_request_id` | `NotificationSerializer`, top level | Request id (int) when `membership_request` is set (types 9, 10, 18, 19, 20), else `null` | None (FK column) |
| `membership_request_decided_by_name` | `NotificationSerializer`, top level | Deciding admin's `first_name + " " + last_name` (trimmed) **only for types 19 and 20**; `null` for every other type, when `decided_by` is empty, or when the name is blank | One `User` row per type 19/20 notification, removed by the `select_related` below |

- The requester's own notifications (10, 18) never carry the decider's name. This matches `JoinRequestDetailSerializer`, which hides `decided_by` from non-admins.
- The admin notification's `{user}` comes from the existing `membership_requester` field; nothing new is needed.
- Query cost: both `ListNotificationsView.get_queryset` and the response of `SetUserNotificationsRead` build `Notification` querysets without `select_related`, and every join request notification already costs separate queries for the request, the project and the requester's profile (page size 20). Add `select_related("membership_request__target_project", "membership_request__decided_by")` to both querysets. This replaces existing queries rather than adding any. A broader N+1 clean-up of the serializer is out of scope.

### 3. Admin set

- Recipients = `get_project_admin_creators(project)` minus the deciding admin (`request.user`) and, as a safeguard, minus the requester (AC-4).
- This matches the permission check of `ManageJoinProjectView` (`ReadWriteSensibleProjectDataPermission`): both select every `ProjectMember` of the project with role "Super-Admin" / "Administrator". The helper filters by role **name**, the permission by `role_type` `ALL_TYPE` / `READ_WRITE_TYPE`. These are the same people as long as the seeded roles are the only roles with those types (they are, see `create_test_data` and migration 0101). It is also the set that received the "wants to join" notification.
- **Neither filters `ProjectMember.is_active`**, neither for the decide permission nor for the "wants to join" recipients. Use the helper unchanged (Decision 11).
- The approved requester is added with role "Member", so they are not in the set after an approval anyway.

### 4. Hooks and order inside the transaction

**Required change (AC-5):** the "already decided" check in `MembershipRequestsManager` runs **before** and **outside** `transaction.atomic()` and does not lock the row. Two admins deciding at the same moment can both pass it: approve + approve both succeed (`add_project_member` uses `update_or_create`), and so do reject + reject and approve + reject. Then both create outcome notifications. To meet AC-5, the view must, inside the transaction and before any write, re-read the request with `select_for_update` and re-check that it is still pending, and return 409 if not. This is the same locking pattern as `start_response_chat`. Nothing is created in the 409 case.

Order inside the one `transaction.atomic()` in `ManageJoinProjectView.post`:

1. Lock the request and re-check that it is pending (new; 409 otherwise).
2. `approve_request(decided_by=request.user)` / `reject_request(...)`.
3. Requester notification: type 10 (approve, existing helper with the new text only in the frontend) or type 18 (reject).
4. Admin notification: type 19 or 20, one shared `Notification`, `UserNotification` for each recipient from §3. No row is created when there is no recipient.
5. `clear_project_join_request_notifications(request_id)` (#2080), unchanged and kept last.

The relative order of 3–4 and 5 does not affect correctness: the clean-up filters on `notification_type = JOIN_PROJECT_REQUEST` (9) and cannot match types 10, 18, 19 or 20. Keeping the clean-up last keeps the diff small. AC-6's test proves it. Any exception in 2–5 rolls the decision back and returns 500 (the existing outer `except`), which is the "atomic" requirement of AC-5. The new helpers sit next to `create_project_join_request_approval_notification` in `organization/utility/notification.py` and use `create_user_notification`. They send no emails.

### 5. Mark-as-read (frontend)

**Root cause of the bug, confirmed:** `ProjectTeamContent` is rendered inside a `TabContent` that only **hides** inactive tabs, so it is mounted on every project page load, whichever tab is shown. Its mount effect marks all type 10 notifications of the project read. That explains the 15 s to 5 min `read_at` values.

- **Remove** the mount-time `handleReadNotifications(... "project_join_request_approved")` effect in `ProjectTeamContent.tsx`. No replacement on the page side.
- **Bell click marks read (opt-in per renderer):** `GenericNotification` gets an opt-in "mark read on click" behaviour, used by types 10, 18, 19, 20, and by type 9 **only when the toggle is on**. All other renderers keep plain navigation (Decision 10).
  - Plain left click: prevent the default navigation, hide the item (`hideNotification`), `await setNotificationsRead(token, [notification], locale)` with a short upper time limit, then navigate to the same URL (full page load, as the current `<a href>` does). If the call fails or times out, navigate anyway; the notification then stays unread, which is safe.
  - Ctrl/Cmd/middle click (new tab): don't prevent the default; fire the same call. The current page stays, so nothing is lost.
  - `POST /api/set_user_notifications_read/` takes `Notification` ids and only updates the caller's own `UserNotification`. Sending the one clicked id therefore marks exactly that one, even for the shared admin `Notification` rows. No backend change.
  - The close (X) button is unchanged.
  - Why awaiting rather than a fire-and-forget call: `sendBeacon` cannot send the auth header, and the existing `apiRequest` (axios) has no keepalive option. Awaiting before navigating is the simplest reliable way.
- **AC-7b, type 9, toggle on:**
  - Bell click: as above.
  - Request dialog: while `JoinRequestDetailDialog` is open for request X, mark read the user's unread type 9 notification(s) whose `membership_request_id` = X. Only type 9: opening the dialog from a type 19/20 link must **not** mark those (AC-7). The notifications in `UserContext` may arrive after the dialog opened (deep link on page load), so the check runs again when the notification list changes. This uses the new `membership_request_id`.
  - Request list: with the toggle on, `toggleShowRequests` (`ProjectPageRoot.tsx`; side button and `?show_join_requests=true`) only switches to the team tab and scrolls there. It no longer calls `handleReadNotifications` for type 9 (Decision 12). No trigger on a plain team tab visit either.
  - Toggle off: no change (no dialog; `toggleShowRequests` as today; bell click navigates without marking).

### 6. Toggle-dependent "wants to join" links

- **Email** (`send_join_project_request_email`): `url_ending` = `/projects/{slug}?join_request={request.id}` when `is_feature_enabled_for_current_environment("PROJECT_JOIN_REQUEST_CONFIRMATION", default=False)` is true, else `?show_join_requests=true`. Then `&hub=` and the language prefix as today. Import the helper inside the function, as `location/providers.py` does. Update the docstring's `url` description. Subject, template and the other variables are unchanged.
- **Environment and cache:** `settings.FEATURE_TOGGLE_ENVIRONMENT` (env var, else `ENVIRONMENT`, `test` → `development`). The result is cached for 5 minutes in the Django cache (Redis). It is called once per admin email; after the first call that is a cache hit. The staging mismatch is accepted (Risks).
- **Tests** control the toggle by patching the helper at its source, `feature_toggles.utility.is_feature_enabled_for_current_environment`, with `return_value=True` / `False`. That works with the lazy import and ignores both the toggle table and the cache. The email is mocked at `organization.utility.email.send_email`, as in `test_join_request_email_message.py`. Four cases: on/off × with/without hub.
- **In-app** (`JoinProjectRequestNotification` in `Notification.tsx`): read `PROJECT_JOIN_REQUEST_CONFIRMATION` via `useFeatureToggles` (default off). On → `/projects/{slug}?join_request={membership_request_id}` (with `&hub=`). Off, or no `membership_request_id` → today's `?show_join_requests=true`. On pages without server-side toggles, the toggle is resolved on the client after the first render, so the link can briefly be the legacy one. That is harmless (it lands on the request list).

### 7. Cascade deletes (#2350, #2377)

**Recommendation: keep the cascade, no change.**

- #2350 (membership ends): only the approved request is deleted, and with it type 10 and type 19. The person has left; "you were accepted" and "X accepted Y" are outdated, and the admin link would open "not found".
- #2377 (direct add): every request is deleted, and with it type 18 and type 20. The person is now a member, which supersedes a declined request; the admin link would open "not found".
- So the bell never shows an outcome notification whose link is broken. Only the old "wants to join" emails can point to a deleted request, and the dialog already shows "not found" for those (existing behaviour).
- Update the cascade risk below accordingly.

### 8. Affected files and docs

Backend:
- `climateconnect_api/models/notification.py` + new migration (choices)
- `organization/views/project_views.py` (`ManageJoinProjectView.post`: lock and re-check, new hooks)
- `organization/utility/notification.py` (new helpers for 18 and 19/20; `clear_project_join_request_notifications` unchanged)
- `organization/utility/email.py` (`send_join_project_request_email` link and docstring)
- `climateconnect_api/serializers/notification.py` (two fields)
- `organization/serializers/project.py` (`ProjectNotificationSerializer.project_type`)
- `climateconnect_api/views/notifications_views.py` (`select_related`)
- New tests next to `test_rejoin_project_team.py` / `test_join_request_email_message.py`.
- Tests that create type 9 through `create_project_join_request_notification` patch `organization.utility.notification.send_join_project_request_email` (or create the rows directly). Decide-path tests assert on `UserNotification` rows, so they do not patch `create_user_notification`; any test that does not assert on it patches it. Nothing in these paths calls `create_email_notification`.

Frontend:
- `Notification.tsx`: append indices 18–20 to `NOTIFICATION_TYPES` (positional), add three renderers, change the type 10 text and the type 9 link. Icons: requester types use the existing `GroupIcon`; admin types use the requester's avatar (`membership_requester`), like type 9.
- `GenericNotification.tsx`: opt-in click-marks-read.
- `ProjectTeamContent.tsx`: remove the type 10 mount marking; add the type 9 dialog marking.
- `public/texts/notification_texts.ts`: new keys, replace `project_accepted_you_as_a_member`. The admin texts need `{user}` and `{admin}`, so `getNotificationTexts` gets optional name arguments forwarded from `getTexts` in `public/texts/texts.ts` (additive). Requester texts switch on `project?.project_type?.type_id` (`project` / `idea` / `event`, missing → project).
- Tests next to `ProjectTeamContent.joinRequests.test.tsx`, `ProjectPageRoot.joinRequest.test.tsx`, plus a new notification renderer test.

Docs (done with the implementation):
- `doc/mosy/flows/project-join-request-flow.md`: outcome notifications, recipients, links, mark-as-read rules; replace "Linking emails/notifications to the request's own dialog is a separate task"; correct "#2080 … requester's notification unaffected" to name all outcome types.
- `doc/mosy/entities/system-entities.md` → `Notification`: replace the stale "(18+ types)" / `is_read` line with "types 0–20; read state per recipient (`UserNotification.read_at`); join request notifications hang on `MembershipRequest` (cascade)".
- `doc/api-documentation.md`: there is no notification payload section yet, only the endpoint line. Add a short one under `GET /api/notifications/` with the three new fields and the new type numbers.

No new endpoint, no new toggle, no change to `feature_toggles`, no email template change.

---

## Reference: how other notification types are marked read today

Clicking a bell entry does not mark it read; every type relies on the destination page. Reviewed with the maintainer and found correct (Decision 10); recorded here for reference.
  - `org_project_published`: marked read in a `useEffect` on the project page (`pages/projects/[projectId]/index.tsx`) whenever the notification list changes, i.e. on page visit. Correct here, because the project page itself is what the notification refers to.
  - project comments / replies: marked read on page load by `getNotificationsToSetRead` in `_app.tsx` when the comments are on the page.
  - `project_follower`, `project_like`: marked read when the followers / likes dialog is opened (also on load via `?show_followers` / `?show_likes`, which the notification links set).
  - `join_project_request`: marked read when the requests are shown (`toggleShowRequests`, also on load via `?show_join_requests=true`). Since #2080 these are deleted on decision anyway. With the toggle on, this type is now covered by AC-7b (in scope): the list trigger is dropped, only bell click and request dialog mark it read.
  - `organization_follower`: same pattern on the organisation page (`AccountPage`).

---

## Out of Scope / Later

- **Emails** to the requester on approval or rejection: may be added once the in-app notifications are reliable (AC-7). Would need EN/DE Mailjet templates, template settings / env variables and the email setting decision (the issue proposed reusing `email_on_join_request`).
- Admin emails about the outcome.
- Notifications about a cancelled request (#2424).
- Changing the #2080 clean-up or the "wants to join" text.
- Changing the read behaviour of other notification types (not needed, Decision 10).
- Organisation join requests.

---

## Open Questions

None open.

Resolved 2026-12-09: OQ-1 (Decision 11), OQ-2 and OQ-3 (Decision 12; with the toggle on, the side button / `?show_join_requests=true` no longer marks type 9 read), concurrency lock (Decision 13), Q1 (type 9 is marked read when the request has actually been seen: bell click or request dialog; AC-7b), D1 (toggle: built for toggle on), D2 (email setting label: moot, no emails), D3 (mark-as-read: in scope as AC-7), D4 (texts: see *Texts*), D5 (rejection links to the project page), D6 ("wants to join" links follow the toggle: in scope as AC-10), O1 (other types' read behaviour is correct, no change; Decision 10).

---

## Risks

- **Low, accepted by design (Archie, System impact §7): cascade deletes remove outcome notifications.** Outcome notifications hang on the request (`membership_request`, cascade). #2350 deletes the approved request when the member leaves, #2377 deletes any request when an admin adds the person directly. The outcome notifications then vanish too (this already happens for type 10 today). That is the intended behaviour: the outcome is outdated by then, and the bell never shows a link to a request that no longer exists.
- **Medium: concurrent decisions (AC-5).** The "already decided" check runs outside the transaction without a lock, so two simultaneous decisions can both succeed and both notify. Mitigated by the required lock and re-check inside the transaction (System impact §4, Decision 13), with a test for the 409 path.
- **Low: a notification error blocks the decision.** The notifications are created inside the decision's transaction (AC-5), so an exception there rolls the decision back (500). Keep the helpers simple and covered by tests.
- **Low: bell click delays navigation.** The read call is awaited before navigating; it has a short upper time limit, and on failure the page navigates anyway, leaving the notification unread.
- **Low, accepted (maintainer, 2026-12-09): frontend and backend read the toggle for different environments.** The email link is decided by the backend (`FEATURE_TOGGLE_ENVIRONMENT`), the dialog by the frontend (request host). If the staging slot lacks `FEATURE_TOGGLE_ENVIRONMENT=staging`, staging emails follow the production toggle. Accepted because slot2 uses the production database and serves hands-on frontend previews, not logging in and joining projects. No deploy action needed. A toggle change also takes up to 5 minutes (cache) to reach the backend. A mismatch only means the email lands on the request list or on a page without the dialog; nothing breaks.
- **Low: index mismatch.** Frontend `NOTIFICATION_TYPES` is positional; a mismatch shows the wrong renderer. Covered by AC-9 and frontend tests.
- **Low: click-to-read race.** Marking read on click and then navigating away could lose the request if the page unloads first. Resolved in System impact §5: the read call is awaited before navigating (new-tab clicks don't unload the page). Covered by AC-7 tests.

---

## Task Log

- [x] Draft spec from the issue and the code on master (2026-12-09)
- [x] Maintainer decisions: in-app only, toggle on, links, mark-as-read in scope (2026-12-09)
- [x] Maintainer decisions: texts (D4), toggle-dependent "wants to join" links in scope (D6) (2026-12-09)
- [x] Q1 answered (AC-7b) and staging toggle risk accepted (2026-12-09)
- [x] O1 closed: other types' read behaviour is correct (Decision 10) (2026-12-09)
- [x] Archie: System impact (2026-12-09; OQ-1 and OQ-2 raised with defaults; Mosy docs to be updated with the implementation per AC-12)
- [x] OQ-1, OQ-2 and the concurrency lock decided (Decisions 11–13) (2026-12-09)
- [x] OQ-3 folded into Decision 12 / AC-7b (2026-12-09)
- [x] Implementation (backend, frontend, docs) (2026-12-09). Additions beyond §8: `frontend/src/utils/navigateTo.ts` (full-page navigation, mockable in tests); two older test fixtures used the role name "Admin", which `get_project_admin_creators` doesn't know, and now use "Super-Admin" like production.
- [ ] Code review, validation

---

## Revision History

- 2026-12-09: first draft (Taskie), based on `master` after the merge of `project-join-request-v2-improvements`.
- 2026-12-09: maintainer decisions applied: emails dropped (deviation from the issue, moved to "Later"), built for toggle on, link targets fixed, mark-as-read bug pulled into scope (AC-7), other types' read behaviour recorded as observation O1. D1, D2, D3, D5 resolved.
- 2026-12-09: D4 texts added (project-type-aware, replaces the approval text), D6 pulled into scope (toggle-dependent "wants to join" links, AC-10), payload fields (AC-8), Q1 added.
- 2026-12-09: Q1 resolved as AC-7b (type 9 marked read once the request has been seen); staging toggle risk accepted and downgraded to low.
- 2026-12-09: O1 closed as Decision 10 (other types' read behaviour checked by the maintainer and kept); observation turned into a reference section.
- 2026-12-09: System impact written (Archie): types 18–20, payload fields `project.project_type` / `membership_request_id` / `membership_request_decided_by_name`, lock and re-check for AC-5, hook order, click-marks-read design, email toggle read, cascade kept. Risks updated; OQ-1 (inactive admins) and OQ-2 (team tab with inline list) added with defaults.
- 2026-12-09: OQ-1, OQ-2 and the concurrency lock decided by the maintainer (Decisions 11–13); OQ-3 raised.
- 2026-12-09: OQ-3 resolved into Decision 12 / AC-7b: with the toggle on, `toggleShowRequests` no longer marks type 9 read; spec ready for implementation.
- 2026-12-09: consistency pass: removed leftovers from resolved questions (Domain notes, §3, AC-8), aligned the AC-11 test rules with §8, added `system-entities.md` to Touches / AC-12, base commit now #2458.

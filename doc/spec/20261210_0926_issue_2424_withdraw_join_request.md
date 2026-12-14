# Project Join Requests: The requester can withdraw a pending join request

**Status**: READY FOR IMPLEMENTATION (requirements, texts and all open questions settled by Harald, System impact by Archie, 2026-12-10)
**Type**: Feature, medium, full-stack: new request status, a change to the "one request per user and project" rule (constraint migration), a new requester-only endpoint, a new admin in-app notification type, a requester row on the team tab, and a "withdrawn" status in the request dialog. **In-app only, no emails.**
**Date created**: 2026-12-10
**GitHub Issue**: [#2424](https://github.com/climateconnect/climatehub/issues/2424) "Project join requests - Cancel join request" (epic "Join Requests v2"). Proposed new title: "Project join requests: withdraw a join request".
**Requirements brief**: `doc/requirements/project-join-request-cancel.md` (decisions D1–D8 confirmed by Harald, 2026-12-10). This spec takes its requirements (R1–R16) from the brief and checks the code claims against the branch.
**Based on**: branch `notify-users-abour-project-join-request-outcome` (#2328, spec `20261209_1345_issue_2328_notify_join_request_outcome.md`). #2328 must be merged first.

**Part of Epic**: "Join Requests v2". **Last change of the epic before go-live.** **Built for feature toggle `PROJECT_JOIN_REQUEST_CONFIRMATION` = on** (still off in production). With the toggle off there is no withdraw UI, and nothing else visible changes (AC-12).

**Related**:
- #2328 (`20261209_1345_issue_2328_notify_join_request_outcome.md`): notification types 18–20, `membership_request_id` in the payload, opt-in click-marks-read in the bell, lock and re-check in the decision view (Decision 13). This task builds on all four.
- #2080 (`20261201_1000_issue_2080_clear_join_request_notifications_after_decision.md`): deletes all admins' "wants to join" (type 9) notifications on a decision. The same clean-up runs on withdraw.
- #2310 (`20261109_1000_issue_2310_show_join_request_dialog.md`): `JoinRequestDetailDialog` and `?join_request={id}`. Gains the "withdrawn" status.
- #2311 (`20261117_1000_issue_2311_join_request_start_chat_response.md`): Respond chat. Stays available on a withdrawn request.
- #2309 (`20261026_1000_issue_2309_store_admin_who_decided_join_request.md`): `decided_by`. Stays empty for a withdrawal.
- #2377 (`20261130_1328_issue_2377_clear_join_requests_on_manual_add.md`) and #2350: delete requests on direct add / leave. Must keep working with several rows per user and project.
- #2308 (`20261126_1000_issue_2308_join_request_message_in_admin_email.md`): the admin email. Unchanged; no email about a withdrawal.

**Touches** (areas, not a design):
- `backend/organization/utility/__init__.py` (`RequestStatus`)
- `backend/organization/models/members.py` (`MembershipRequests`: status choice, withdrawal time, `unique_together`) + migration
- `backend/organization/utility/requests.py` (`MembershipRequestsManager` duplicate check; `remove_membership_requests`, `remove_approved_membership_request` unchanged but re-checked)
- `backend/organization/views/project_views.py` (`GetUserInteractionsWithProjectView` = `my_interactions`, `ListProjectRequestersView`, `RequestJoinProject`, `ManageJoinProjectView`, new withdraw endpoint)
- `backend/organization/urls.py` (new route)
- `backend/organization/serializers/project.py` (`JoinRequestDetailSerializer`)
- `backend/organization/utility/notification.py` (new admin notification helper; `clear_project_join_request_notifications` reused)
- `backend/climateconnect_api/models/notification.py` + migration (type 21)
- `backend/organization/management/commands/cleanup_decided_join_request_notifications.py`, `cleanup_stale_membership_requests.py`
- `backend/chat_messages/views/message_origin_views.py` (returns the status name; reads the enum, needs no change, but the frontend type does)
- `frontend/src/components/project/ProjectTeamContent.tsx`, `OpenJoinRequestsList.tsx` (or a sibling for the requester row), `JoinRequestDetailDialog.tsx`
- `frontend/pages/projects/[projectId]/index.tsx`, `frontend/src/components/project/ProjectPageRoot.tsx` (requested state, own open request)
- `frontend/public/lib/joinRequestOperations.ts`, `frontend/public/lib/messageOriginOperations.ts` (status type)
- `frontend/src/components/communication/notifications/Notification.tsx`, `GenericNotification.tsx` (type 21)
- `frontend/public/texts/project_texts.tsx`, `frontend/public/texts/notification_texts.ts`
- Docs: `doc/mosy/flows/project-join-request-flow.md`, `doc/mosy/entities/system-entities.md`, `doc/api-documentation.md`

---

## Problem Statement

A UserProfile that has sent a join request to a Project cannot take it back. If they change their mind, sent it by mistake, or no longer have time, the request stays open. Admins keep seeing it, keep being reminded of it, and may approve someone who no longer wants to join. The requester's only signal is a disabled "Requested" button with no way to act on it, and today any existing request blocks a new one forever.

**What we want**:
1. The requester can withdraw their own pending request from the project's team tab, after a short confirmation.
2. The request is kept with its own status "withdrawn" and can no longer be approved or declined. Admins can still use Respond (chat).
3. Admins stop being reminded of it ("wants to join" notifications removed) and are told once, in-app, that it was withdrawn.
4. The requester can send a new request later. The old request stays, and old links keep showing it as withdrawn.
5. A withdrawn request never counts as open anywhere.

**Why it matters**: requesters keep control over their own requests without contacting admins off-platform, and admins don't spend attention on (or approve) requests nobody wants anymore. It is the last missing piece before the join request v2 flow goes live.

### Current state (verified in the code on branch `notify-users-abour-project-join-request-outcome`, 2026-12-10)

All brief claims in section 3 were checked and hold. Details that matter for this spec:

- **Statuses**: `RequestStatus` is PENDING = 1, APPROVED = 2, REJECTED = 3. `MembershipRequests` stores `request_status`, `approved_at`, `rejected_at`, `decided_by` (`SET_NULL`), `response_chat` (`SET_NULL`).
- **One row per user and project, enforced twice**:
  - `Meta.unique_together = ("user", "target_project")`, created in migration `0093_auto_20220101_2232`. Organisation requests have `target_project` empty and are not constrained by it (NULLs are distinct in PostgreSQL).
  - `MembershipRequestsManager.__init__` (new-request branch) counts **all** rows for user + target and sets `duplicate_request` when there is any, whatever its status. `RequestJoinProject` answers 400 "Request already exists to join project" in that case, and also on `IntegrityError` from the create (the double-click case today).
- **"Open" from timestamps**: `GetUserInteractionsWithProjectView` (`has_requested_to_join`) and `ListProjectRequestersView` (admin list, side-button badge, legacy `ProjectRequestersDialog`, all via `getMembershipRequests`) filter `approved_at=None, rejected_at=None`.
- **Decision view**: `ManageJoinProjectView.post` already refuses any non-pending request with 409 "Request has already been decided", both in the manager pre-check and after `select_for_update` inside the transaction (#2328). A withdrawn request is therefore refused without change, provided the status is set (not only a timestamp).
- **Respond**: `RespondToJoinRequestView` / `start_response_chat` do not look at the status. Respond on a withdrawn request works without change.
- **Detail endpoint**: `JoinRequestDetailView` lets admins and the requester read a request (others: 403). `JoinRequestDetailSerializer` returns `request_status` as the lower-case enum name and `decided_at` = `approved_at or rejected_at`.
- **Dialog**: `JoinRequestDetailDialog` treats every non-pending status as "decided" (hides Approve / Decline, keeps Respond when `PROJECT_JOIN_REQUEST_RESPOND_CHAT` is on), looks up the label as `join_request_status_{status}` and the chip colour in `STATUS_COLOR` (pending / approved / rejected only).
- **Team tab**: `ProjectTeamContent` loads open requests only for admins with the toggle on and renders `OpenJoinRequestsList` (avatar, name, date · message, a "View" button) above the members. The requester gets only the Join button, driven by the boolean `requestedToJoinProject` (SSR from `has_requested_to_join`, set to `true` after a successful send). The request endpoint returns `{"requestId": ...}`, which the frontend currently ignores.
- **Code that assumes one row per user + project** (complete list from a search for `MembershipRequests` outside tests and migrations):
  - `MembershipRequestsManager` duplicate check (must change, R12/R13).
  - `GetUserInteractionsWithProjectView` (`.exists()`; must filter by status, and must return the open request, see TR-4).
  - `remove_approved_membership_request` (#2350): filters status APPROVED and loops; correct with several rows.
  - `remove_membership_requests` (#2377): filters user + project and loops; deletes withdrawn rows too, as the brief wants.
  - `cleanup_stale_membership_requests`: filters by status and loops; withdrawn rows fall into neither category today. It calls `RequestStatus(req.request_status).name` only for the rows it selects, so status 4 works once the enum has `WITHDRAWN`; it must also select withdrawn rows of active members (TR-9, Decision 11).
  - Everything else (`ListProjectRequestersView`, detail, decide, respond, chat origin, notifications) works on request ids, not on user + project.
- **Notification types**: 0–20 are taken (18–20 by #2328). The frontend `NOTIFICATION_TYPES` list is positional. #2328's bell click-marks-read is opt-in per renderer (types 9 with toggle on, 10, 18, 19, 20).
- **Chat origin**: `MembershipRequestOriginView` returns `request_status` as the enum name; the frontend type `MembershipRequestOriginContext.request_status` lists only pending / approved / rejected. The chat message does not render the status, so only the type needs the new value.

### Domain notes

- "Admin" = Super Admin ("creator", `ALL_TYPE`) and Administrator (`READ_WRITE_TYPE`), selected by `get_project_admin_creators`, as for type 9 and #2328 (no `is_active` filter, #2328 Decision 11).
- "Open request" = a request with status pending. After this task, "open" is defined by status everywhere withdraw needs it, not by timestamps.
- German wording: "Mitmachanfrage" (never "Beitritt"), "zurückziehen", German quotation marks „…", the English word "Event".
- Only project join requests are in scope; organisation join requests are untouched.

---

## Decisions (Harald, 2026-12-10, from the brief)

1. **D1 Re-request after withdraw is allowed.** The withdrawn request is kept and a new request is created. Rule: at most one open request per user and project. Rejection still blocks. Spam from request / withdraw cycles is accepted, not handled in v1.
2. **D2** A withdrawn request cannot be approved or declined. Respond stays available. No system message in the chat.
3. **D3** On withdraw: delete all admins' type 9 notifications for that request; one new in-app notification to all admins linking to `?join_request={id}`, marked read on bell click / dismiss; no email.
4. **D4** The requester sees their open request as a row on the team tab with "Withdraw request"; short confirmation; Join button active again afterwards; no requester detail dialog; the team tab is the only entry point in v1. The "Requested" button as a second entry point is future work (brief, Could).
5. **D5** No admin list or history of withdrawn requests; reachable only through old links.
6. **D6** No special race UX. Backend allows withdraw only while pending, first action wins, same locking as the decision; only the requester can withdraw.
7. **D7** No notification to the requester about their own withdrawal, only success feedback.
8. **D8** Built for toggle on; with it off, no withdraw UI, but withdrawn requests are hidden from legacy views.

Spec-level decisions (proposed by Taskie, confirmed by Harald 2026-12-10):

9. **The withdraw endpoint does not read the toggle**, like the approve / reject endpoint (#2328 System impact, "backend behaviour does not depend on the toggle"). Only the UI is behind the toggle.
10. **Approved and rejected requests keep blocking a new request**, as today (an approved requester is a member; #2350 deletes the approved request when they leave). Only withdrawn requests stop blocking. (Confirmed, open question 3.)
11. **Withdrawn requests of members are cleaned up like on a direct add.** Once the person is an active member of the project, their withdrawn requests are obsolete: direct add (#2377) deletes them, and `cleanup_stale_membership_requests` also deletes withdrawn requests of users who are active members (TR-9). Withdrawn requests of non-members are kept as history. (Harald, 2026-12-10, changed from the first proposal, open question 4.)
12. **(Harald, 2026-12-10) The team tab gets the requester's own open request id from the existing `my_interactions` endpoint**, not a new endpoint, and only the own pending request's id (or `null`) is added there (scope choice: minimal data for the team tab, TR-4). **Privacy is a hard requirement**: no response the requester can reach reveals who decided on a request (AC-17). The status itself is not private.
13. **Requester row placement**: same place as the admins' open-requests list (below the Join button, above the members), heading "Your join request". (Confirmed, open question 2.)

---

## Texts (approved by Harald, 2026-12-10)

`{name}` = project name, `{user}` = requester's full name. Admin text follows the #2328 admin texts (no project-type word).

| Key (purpose) | EN | DE |
|---|---|---|
| Requester row heading | `Your join request` | `Deine Mitmachanfrage` |
| Row button | `Withdraw request` | `Anfrage zurückziehen` |
| Confirmation title | `Withdraw your request?` | `Anfrage zurückziehen?` |
| Confirmation text | `The admins will be informed. You can send a new request later.` | `Die Admins werden informiert. Du kannst später eine neue Anfrage senden.` |
| Confirmation buttons | `Withdraw` / `Back` | `Zurückziehen` / `Zurück` |
| Success feedback | `Your join request has been withdrawn.` | `Deine Mitmachanfrage wurde zurückgezogen.` |
| Already decided (409) | `Your request has already been decided.` | `Über deine Anfrage wurde bereits entschieden.` |
| Other error | `Your request could not be withdrawn. Please try again.` | `Deine Anfrage konnte nicht zurückgezogen werden. Bitte versuche es erneut.` |
| Status label in the dialog (with the existing "on {date}" / "am {date}") | `Withdrawn` | `Zurückgezogen` |
| Admin notification (type 21) | `{user} withdrew their request to join "{name}".` | `{user} hat die Mitmachanfrage für „{name}“ zurückgezogen.` |

---

## User Stories

- As a requester, I can take back a join request I no longer want, without contacting the admins.
- As a requester, after withdrawing I can join the project later with a new request.
- As a project admin, I am no longer reminded of a request that was withdrawn, and I am told once that it happened.
- As a project admin, an old link to a withdrawn request shows me it was withdrawn, and I can't approve it by mistake, but I can still reply in the chat.

---

## Acceptance Criteria

### AC-1: Requester row on the team tab (toggle on)
A logged-in user with an open request for the project sees, on the team tab, one row for that request, styled like the admins' open-requests list (their own avatar and name), with a **"Withdraw request"** button where admins have "View". Request date and message preview are shown only if they are available without a new endpoint (see TR-4). No other user sees this row or button. The row appears right after sending a request as well, without a page reload. No detail dialog opens for the requester from this row.

### AC-2: Confirmation and success
Clicking "Withdraw request" opens a short confirmation (texts above) with confirm and back. Back changes nothing. On confirm and success: success feedback, the row disappears, and the Join button is active again ("Join" instead of "Requested") without a page reload.

### AC-3: Only the requester, only while pending
- Only the requester of the request can withdraw it. Any other user, including project admins, is refused and nothing changes.
- Unknown request, or a request that doesn't belong to the given project: "not found", nothing changes.
- Request not pending (approved, rejected, already withdrawn): refused with a conflict response, nothing changes. The frontend shows the "already decided" text and then shows the real state (row gone; Join button state matches the backend).
- Network or server error: error feedback, the request stays pending, the row stays.

### AC-4: First action wins
Withdraw and approve / reject use the same locking and still-pending re-check inside one transaction. When they race, exactly one succeeds; the other gets the conflict response and creates, changes or deletes nothing. Tests cover both orders (withdraw after a decision → 409; decision after a withdraw → 409).

### AC-5: Withdrawn state
A withdrawn request has status "withdrawn" and records when it was withdrawn. `decided_by` stays empty. Its message, request date and response chat are kept.

### AC-6: Notifications on withdraw
Atomically with the withdrawal:
- every admin's "wants to join" (type 9) notification for this request is deleted (as #2080 does on a decision);
- every current admin of the project (as for type 9) gets one in-app notification of a **new type 21**, with the admin text above, linking to `/projects/{slug}?join_request={id}` (with `hub=` when there is hub context);
- no email is sent to anyone; the requester gets no notification (D7).

A failed withdraw creates and deletes nothing.

### AC-7: Type 21 read behaviour
Type 21 stays unread until the admin clicks it in the bell (marks that one read, then opens the link) or dismisses it, using #2328's opt-in click-marks-read. Opening the request dialog does **not** mark type 21 read (only type 9, AC-7b of #2328). The frontend type list matches the backend numbering; missing data does not break the list.

### AC-8: Withdrawn request in the dialog
Opening a withdrawn request (old email, type 9 link the admin still has, type 21, deep link) shows the status chip "Withdrawn on {date}" (EN/DE) with its own colour, no Approve / Decline, no "approved by / declined by" line. Respond is available to admins when `PROJECT_JOIN_REQUEST_RESPOND_CHAT` is on. The requester opening their own withdrawn request through a deep link sees the same read-only state.

### AC-9: Approve / reject refused
Approve or reject on a withdrawn request (stale tab, API) returns the existing 409 "Request has already been decided" and changes nothing. Respond keeps working and does not change the status or the chat participants.

### AC-10: Withdrawn is never open
A withdrawn request does not appear in the admin open-requests list, the side-button badge, or the legacy requesters modal, and does not make `has_requested_to_join` true.

### AC-11: Re-request and blocking rules
- After withdrawing, the user can send a new request (with optional message). A new request row is created; the withdrawn row is unchanged, and links to it still show "withdrawn". Admins get the normal "wants to join" notification and email for the new request.
- At most one open request per user and project, also under concurrency: two near-simultaneous join requests result in exactly one new request; the other gets the existing "already exists" response.
- A rejected request still blocks a new request (unchanged). An approved request still blocks too (Decision 10).
- A user may have any number of withdrawn requests for the same project.

### AC-12: Toggle off
No requester row and no withdraw button. The legacy modal and badge don't show withdrawn requests (AC-10). Everything else behaves as before.

### AC-13: Direct add, leave and clean-up commands
- Direct add (#2377, also via `ChangeProjectCreator`) deletes all of the person's requests for the project, including withdrawn ones, with their notifications by cascade (unchanged behaviour, now tested with several rows).
- Leaving the team (#2350) deletes only the approved request; withdrawn rows stay, and the person can request again (tested with a withdrawn + approved pair).
- `cleanup_decided_join_request_notifications` also removes type 9 notifications of withdrawn requests (i.e. of every non-pending request).
- `cleanup_stale_membership_requests` also deletes withdrawn requests of users who are active members of the project (Decision 11), keeps withdrawn requests of non-members, and keeps working when a user has several rows for a project.

### AC-14: Texts
All new texts exist in EN and DE, as in *Texts* (approved).

### AC-15: Tests
- Backend: withdraw success (status, timestamp, `decided_by` empty, type 9 gone for all admins, type 21 for every admin, no email); 403 for an admin and for another user; 404 unknown / wrong project; 409 for approved / rejected / withdrawn; both race orders (AC-4); approve / reject on withdrawn → 409; respond on withdrawn works; `has_requested_to_join` and the requesters list exclude withdrawn; re-request after withdraw creates a second row; rejected and approved still block; concurrent create yields one open request; direct add / leave / both commands with several rows; `cleanup_stale_membership_requests` deletes a withdrawn request of an active member (dry run lists it with status `WITHDRAWN`, no error), keeps a withdrawn request of a non-member, and keeps a member's withdrawn row out of the "approved without membership" category; the privacy cases of AC-17. (No automated migration test, Harald 2026-12-14: the constraint behaviour is tested; the migration was applied, reversed and re-applied by hand on a dev database with existing rows.)
- No real emails (memory "Tests never send real emails", #2328 AC-11): patch `send_join_project_request_email` where type 9 is created; patch `create_user_notification` where tests don't assert on `UserNotification`.
- Frontend: requester row visible only to the requester with toggle on; confirmation (back / confirm); success, 409 and error paths; Join button active again; row appears after sending; dialog with status withdrawn (no decision buttons, Respond present when its toggle is on); type 21 renderer (EN/DE, link with and without hub, click marks read).

### AC-17: Privacy: the requester never learns who decided (Harald, 2026-12-10, hard requirement)
The **status** of a request is not private: the requester is told about approval and rejection anyway (#2328). Only **who decided** (`decided_by`, the deciding admin's name, id or slug) must never reach the requester, through any response they can get.
- **`my_interactions`** (TR-4) does not expose `decided_by` or any admin identity. (It adds only the own pending request id; that is a scope choice for minimal team-tab data, see TR-4, not a privacy rule.)
- **Withdraw endpoint**: no response (success, 403, 404, 409) contains `decided_by` or the deciding admin's identity.
- **`JoinRequestDetailView`** keeps showing status and date to the requester and keeps hiding `decided_by` (and `response_chat_uuid`) from them, as today (#2310; confirmed by Harald, 2026-12-10). Unchanged by this task. This is also why the requester gets no detail dialog from the team-tab row.
- **Other responses the requester can reach stay as they are**: the requester's notifications (types 10, 18) carry no decider name (`membership_request_decided_by_name` is filled only for admin types 19 / 20, #2328, verified); `MembershipRequestOriginView` returns the status name to chat participants but no decider.
- **Tests** (part of AC-15): `my_interactions` for a requester with (a) a pending request → its id; (b) only a rejected request → `null`; (c) only an approved request (still a member) → `null`; (d) a withdrawn request plus a newer pending one → the pending id; (e) only withdrawn requests → `null`; in every case the response contains no `decided_by` key and no name, id or slug of the deciding admin. Withdraw on a rejected request decided by a named admin → 409 whose body contains neither the admin's name, id nor slug. `JoinRequestDetailView` as the requester on a rejected and on a withdrawn request → no `decided_by` key.

### AC-16: Documentation
`doc/mosy/flows/project-join-request-flow.md` (withdraw flow, statuses, "open" = pending, re-request rule, notifications), `doc/mosy/entities/system-entities.md` (`MembershipRequest` statuses and the one-open-request rule; `Notification` types 0–21), `doc/api-documentation.md` (withdraw endpoint, status value, user-interactions field, type 21).

---

## Technical requirements (what, not how)

The brief leaves these points to the spec. They state required outcomes; where a direction is already clear it is marked **Hint**. The exact design is for Archie's System impact.

### TR-1: New status and withdrawal time
A fourth request status "withdrawn" and the time of withdrawal are stored on the request. The API exposes the status as `"withdrawn"` (lower-case name, like the others). **Hint**: `RequestStatus.WITHDRAWN = 4` and a nullable timestamp next to `approved_at` / `rejected_at`; the dialog's date can come from it.

### TR-2: Replace "one row per user and project" with "at most one non-withdrawn row"
- The database must still guarantee uniqueness for the rows that matter, so that the concurrency requirement in AC-11 holds without relying on application checks alone. The rule must also keep rejected (and approved) requests blocking.
- **Hint**: replace `unique_together (user, target_project)` with a conditional uniqueness on (user, target_project) for all rows that are not withdrawn. That keeps today's behaviour for pending / approved / rejected exactly, and only lets withdrawn rows coexist. The application duplicate check in `MembershipRequestsManager` then ignores withdrawn rows, and the existing `IntegrityError` → 400 path in `RequestJoinProject` covers the double-click race.
- Organisation requests (`target_project` empty) must stay unaffected.

### TR-3: "Open" means status pending
`has_requested_to_join` and `ListProjectRequestersView` decide "open" by status pending, not by empty timestamps. No other timestamp-based filters are changed (brief, Not in v1).

### TR-4: The requester's own open request for the team tab (decided by Harald, 2026-12-10)
- **Extend the existing project user-info endpoint, no new endpoint.** That is `GET /api/projects/<url_slug>/my_interactions/` (`GetUserInteractionsWithProjectView`, route name `am-i-following-view`), fetched in `getServerSideProps` of `pages/projects/[projectId]/index.tsx`. Today it returns `liking`, `following`, `has_requested_to_join`, `is_registered`, `has_attended`, `admin_cancelled`.
- Add **one** field: the id of the caller's own open (pending) request for this project, or `null` (field name for Archie, e.g. `open_join_request_id`). Nothing else about requests is added: a scope choice to keep the team-tab data minimal, not a privacy rule (the privacy rule, AC-17, is only about the decider). Additive: `has_requested_to_join` keeps its meaning (now "has a pending request", TR-3).
- The admin-only requesters endpoint is not reused.
- After a successful new request the frontend uses the returned `requestId` (and the message it just sent) so the row appears without reload (AC-1). After a withdraw, a 409 or a reload, the row and Join button follow the fresh `my_interactions` values.
- Row details (request date, message preview): optional. If wanted, they may come from the existing `JoinRequestDetailView` for that pending id (requester-readable; a pending request has no decision data, and `decided_by` is hidden from the requester anyway). Archie decides whether this extra call is worth it; otherwise the row shows avatar and name only.

### TR-5: Withdraw endpoint
- New authenticated endpoint scoped to a project and a request id, under the existing `projects/<url_slug>/request_membership/...` family. **Constraint**: it must not collide with the catch-all `request_membership/<request_action>/<request_id>/` route or with `request_membership/<user_slug>/` (route order and shape matter).
- Responses: success; 404 unknown request or wrong project; 403 not the requester; 409 not pending (one simple message, the same as the decision view: "Request has already been decided"). No response body carries `decided_by` or the decider's identity (AC-17).
- Inside one transaction: lock the request, re-check pending, set status and time, delete type 9 notifications (reuse `clear_project_join_request_notifications`), create type 21. Same pattern as `ManageJoinProjectView` after #2328.
- Does not read the toggle (Decision 9).

### TR-6: Notification type 21
New `Notification` type 21 (name for Archie, e.g. `project_join_request_withdrawn_admins`), choices-only migration in `climateconnect_api`. One shared `Notification` linked to the request (`membership_request`, cascade), one `UserNotification` per admin from `get_project_admin_creators` (excluding the requester as a safeguard). The payload needs nothing new: `membership_request_id`, `membership_requester` and `project` exist since #2328. Frontend: append index 21, a renderer like the #2328 admin types (requester avatar), opt in to click-marks-read.

### TR-7: Dialog and status types
`JoinRequestDetailSerializer` returns the withdrawal date where the dialog reads the decision date (or a clearly named field; Archie decides). Frontend status types (`JoinRequestStatus`, `MembershipRequestOriginContext.request_status`), `STATUS_COLOR`, and the status label key accept "withdrawn". The dialog's existing "non-pending hides Approve / Decline, Respond stays" logic already gives the required behaviour.

### TR-8: Legacy views (toggle off)
Covered by TR-3: the legacy modal and badge read `ListProjectRequestersView`. No frontend change needed for them.

### TR-9: Clean-up commands
- `cleanup_decided_join_request_notifications`: target type 9 notifications of every non-pending request (approved, rejected, withdrawn).
- `cleanup_stale_membership_requests`: also deletes withdrawn requests of users who are active members of the project, consistent with direct add (Decision 11). Withdrawn requests of non-members are kept. Its help text names the statuses it touches. Its output already prints the status name via `RequestStatus(...)`, which handles status 4 once the enum has it.

### TR-10: Migration and production safety
- No data migration needed: no existing row can be withdrawn, and the old constraint (one row per user + project) is stricter than the new one, so all existing rows already satisfy it.
- The constraint swap must not leave a window without uniqueness: remove the old and add the new constraint in the same migration (PostgreSQL runs it in one transaction). Table is small (a few thousand rows at most); a brief lock during the index build is acceptable.
- Migrations ship to production even though the toggle is off there. That is safe: without the UI nobody withdraws, and the endpoint only works on the caller's own pending request.
- **Rollback**: once withdrawn rows coexist with a newer row for the same user + project, reversing the migration fails on the old unique constraint. A rollback after go-live would need those withdrawn rows removed first. Archie to confirm and note in System impact.

---

## Constraints

- No emails, no Mailjet change, no new feature toggle.
- Changes to existing API responses are additive (`has_requested_to_join` keeps its meaning; new fields only).
- New notification type continues the numbering (21); frontend list updated in the same change.
- No change to #2080, #2328 read behaviour except opting type 21 in.
- Backend style per `backend/agent.md`; `make format`; frontend `yarn lint` and `yarn format`.

---

## System impact

Archie, 2026-12-10, checked against the code on branch `notify-users-abour-project-join-request-outcome` (#2328). TR-1 to TR-10 are confirmed. The details they left open are decided below. None of the spec's decisions change.

### Actors and flow

| | |
|---|---|
| **Actor** | Requester (UserProfile with a pending project join request); project admins (Super Admin, Administrator) as recipients |
| **Action** | Requester withdraws their own pending join request from the team tab; the system closes the request, removes the admins' "wants to join" notifications and tells the admins once in-app |
| **Entities** | `MembershipRequests` (new status, withdrawal time, new uniqueness rule), `Notification`, `UserNotification`, `ProjectMember` / `Role` (admin set, read only) |
| **Metrics** | none new |
| **Technical components and APIs** | New `POST /api/projects/<url_slug>/request_membership/<request_id>/withdraw/`; `GET /api/projects/<url_slug>/my_interactions/` (one additive field); `GET /api/projects/<url_slug>/join_requests/<id>/` (status value `withdrawn`, `decided_at` semantics widened); `GET /api/projects/<url_slug>/requesters/` (filter by status); `POST .../request_membership/<user_slug>/` (duplicate rule); `GET /api/notifications/` (type 21) |
| **Produced events** | Notification type 21 (new, admins); deletion of type 9 for the request; no email, no live push, nothing to the requester |
| **Triggered by** | "Withdraw request" plus confirmation in the requester row on the team tab (toggle `PROJECT_JOIN_REQUEST_CONFIRMATION` on). The backend does not read the toggle (Decision 9). |

Re-request after withdraw is the existing "Send join request" flow, now allowed by the changed uniqueness rule (AC-11). Approve / reject / respond flows are unchanged (AC-9).

### 1. Data model and migration (TR-1, TR-2, TR-10)

`organization`, **one migration**, in this order:
1. `RequestStatus.WITHDRAWN = 4`; `AlterField` on `request_status` (choices only).
2. `AddField withdrawn_at`: nullable timestamp next to `approved_at` / `rejected_at`, default `None`. `decided_by` stays empty on withdrawal.
3. `AlterUniqueTogether(name="membershiprequests", unique_together=set())`.
4. `AddConstraint`: `UniqueConstraint(fields=["user", "target_project"], condition=~Q(request_status=4), name="unique_non_withdrawn_request_per_user_project")`. This is a partial unique index in PostgreSQL.

- **Why this constraint:** for pending, approved and rejected rows it is exactly today's rule, so R13 (rejection blocks) and Decision 10 (approval blocks) hold at database level without new code. Only withdrawn rows may coexist. Organisation requests have `target_project` NULL and stay unconstrained, as today (NULLs are distinct).
- **Not chosen:** "unique only among pending rows". That would weaken the database guarantee for rejected / approved rows and move R13 into application code.
- **No window without uniqueness:** steps 3 and 4 run in the same migration transaction (PostgreSQL has transactional DDL). The index build holds a write lock on a table with at most a few thousand rows for well under a second. That is acceptable, no `CONCURRENTLY` needed.
- **No data migration.** No row has status 4, and every existing row already satisfies the stricter old rule, so the new index cannot fail to build.
- The condition uses the literal value 4 in the migration. Do not renumber the enum later.

`climateconnect_api`, separate migration: `AlterField` on `notification_type` choices, adding `21 = project_join_request_withdrawn_admins` (name kept parallel to 19 / 20, which also name their recipients).

### 2. Rollback (TR-10, confirmed and extended)

- **Reverse migration:** removing the partial index and re-adding `unique_together` **fails** as soon as one user has a withdrawn row and another row for the same project. Before reversing, delete withdrawn rows that have a sibling row for the same user and project. Deleting **all** withdrawn rows is simpler and also needed for the next point. Type 21 notifications go with them by cascade.
- **Code-only rollback (migration kept):** old code calls `RequestStatus(obj.request_status)` in `JoinRequestDetailSerializer`, `MembershipRequestOriginView` and `cleanup_stale_membership_requests`. A row with status 4 raises `ValueError` there (500 on the detail and chat-origin endpoints). Old code also counts withdrawn rows as open, because it filters by empty timestamps. So delete withdrawn rows before or together with a code rollback.
- Before go-live (toggle off in production), no withdrawn rows exist and both rollbacks are free.
- One SQL statement covers both cases: `DELETE FROM organization_membershiprequests WHERE request_status = 4;`. Put it in the PR description as the rollback note.

### 3. Uniqueness in the application (TR-2)

- `MembershipRequestsManager` (new-request branch): the duplicate count excludes `request_status = WITHDRAWN`. The filter applies to organisation requests too, which never get status 4, so nothing changes for them.
- **Double-click / concurrent create:** both requests can pass the application check. The partial index lets only one insert through, and the other raises `IntegrityError` inside the existing `transaction.atomic()` in `RequestJoinProject`. That path already answers 400 "Request already exists to join project" and creates no notification, because the notification is created after the atomic block. No change needed; it needs a test (AC-11).
- The "already exists" response stays one simple message for every blocking status (simplicity, unchanged). It carries no `decided_by` or admin identity (AC-17).

### 4. "Open" means pending (TR-3)

- `GetUserInteractionsWithProjectView` and `ListProjectRequestersView`: replace `approved_at=None, rejected_at=None` with `request_status=PENDING`.
- **Pre-deploy data check (read-only, production):** today the decision view already trusts the status, and the lists trust the timestamps. Rows where the two disagree would change visibility. Run once and expect 0 rows: `SELECT count(*) FROM organization_membershiprequests WHERE target_project_id IS NOT NULL AND ((request_status = 1 AND (approved_at IS NOT NULL OR rejected_at IS NOT NULL)) OR (request_status = 2 AND approved_at IS NULL) OR (request_status = 3 AND rejected_at IS NULL));`. `approve_request` / `reject_request` have always set both, and `request_status` has existed since migration 0086, so 0 rows is expected. Any other result needs a decision before release.
- The side note about `ListProjectRequestersView` (`Response` from `get_queryset`, `print`) is left out, because it is not needed for this task.

### 5. `my_interactions` field (TR-4, AC-17)

- New field **`open_join_request_id`**: integer id of the caller's own request for this project with status pending, or `null`. The constraint allows at most one such row.
- `has_requested_to_join` = `open_join_request_id is not null`. That is one query instead of an `.exists()` plus a lookup, and the two fields can never disagree.
- Nothing else about requests is added. A user with only rejected, approved or withdrawn rows gets `null` / `false`, the same as a user who never requested.
- **Row details: not fetched.** The requester row shows avatar and name only (from the logged-in user's own profile, already on the client). An extra call to `JoinRequestDetailView` would add a client loading / error state and a second request for little value, and it would make a requester endpoint part of the team-tab render path. After a new request, the frontend sets the row from the returned `requestId`. After a withdraw (success or 409), it clears the row and the "Requested" state. On reload, both come from `my_interactions`.
- Frontend: `pages/projects/[projectId]/index.tsx` passes `open_join_request_id` next to `hasRequestedToJoin`. Page state keeps `requestedToJoinProject` and the open id together and hands both to `ProjectTeamContent`. Avoid a second, separately derived boolean.

### 6. Withdraw endpoint (TR-5)

**Route:** `POST projects/<str:url_slug>/request_membership/<int:request_id>/withdraw/`, name `withdraw-join-request`.
- It must be listed **before** the catch-all `request_membership/<str:request_action>/<str:request_id>/`, right next to the existing `.../<int:request_id>/respond/`. Otherwise the catch-all captures it with `request_action="<id>"` and `request_id="withdraw"`. It cannot collide with `request_membership/<str:user_slug>/`, because that route has one segment and this one has two.
- Test: `reverse("withdraw-join-request")` resolves to the withdraw view, and `.../approve/<id>/`, `.../reject/<id>/` and `.../<id>/respond/` still resolve to their views.

**Order of checks** (ownership before status is good practice; it is not needed for AC-17, which only concerns the decider):
1. Not authenticated → 401 (`IsAuthenticated`).
2. Request with this id and `target_project.url_slug` = `url_slug` does not exist → 404. This also covers organisation requests and wrong projects.
3. `request.user` is not the request's `user` → 403. This check runs **before** any status check, so other users can't probe other people's requests. Project admins also get 403 (AC-3).
4. `transaction.atomic()`: `select_for_update(of=("self",))` re-read, then status not pending → 409 with the same single message and body shape as `ManageJoinProjectView` ("Request has already been decided"), whatever the actual status (a simplicity choice; the status is not private). Then set `request_status = WITHDRAWN` and `withdrawn_at = now`, call `clear_project_join_request_notifications(request_id)`, create type 21 (§7).
5. Success: a fixed success response, shaped like `ManageJoinProjectView`'s, with no request data (simplicity) and no `decided_by` (AC-17).

- A separate pre-check before the transaction is not needed. The locked re-check is the only status check, which avoids the #2328 issue where the pre-check sat outside the lock.
- **Race with approve / reject (AC-4):** both paths lock the same row with `select_for_update` and re-check pending under the lock, so the second one waits and then gets 409 with no writes. Race with respond: `start_response_chat` locks the same row but never changes the status, so the two only serialise. Race with direct add (#2377): the delete waits for the lock. If the withdraw commits first, the add deletes the withdrawn row and its type 21 by cascade. If the add commits first, the withdraw gets 404 or, under the lock, `DoesNotExist`. Map `DoesNotExist` inside the transaction to 404 as well, not 500.
- Any exception after the lock rolls back everything (status, type 9 deletion, type 21) and returns 500. That is the "failed withdraw creates and deletes nothing" requirement of AC-6.

### 7. Notification type 21 (TR-6)

- One shared `Notification(notification_type=21, membership_request=<request>)`. One `UserNotification` per recipient through the existing `create_user_notification`. Recipients are `get_project_admin_creators(project)` minus the requester, with no `is_active` filter (#2328 Decision 11). If there is no recipient, nothing is created.
- New helper next to the #2328 helpers in `organization/utility/notification.py`. It sends no emails and calls neither `send_join_project_request_email` nor `create_email_notification`.
- **Payload:** nothing new. `membership_request_id`, `membership_requester` and `project` (with `project_type`) exist since #2328. `membership_request_decided_by_name` stays `null` for type 21, because it is filled only for 19 / 20. The `select_related` added in #2328 covers it.
- **Cascade:** type 21 is deleted with the request (direct add, #2377). This is consistent with #2328 §7: no bell entry ever points to a deleted request.
- **Frontend:** append index 21 to the positional `NOTIFICATION_TYPES` in `Notification.tsx`. The renderer is like 19 / 20 (requester avatar, `{user}` from `membership_requester`, link `/projects/{slug}?join_request={membership_request_id}` plus `&hub=`) and opts in to click-marks-read in `GenericNotification`. The dialog-open marking in `ProjectTeamContent` stays type 9 only (AC-7).

### 8. Detail serializer and dialog (TR-7)

- **`decided_at` = `approved_at or rejected_at or withdrawn_at`.** The field keeps its name and now means "when the request left pending". `request_status` tells the cases apart. The dialog's existing "{status} on {date}" line works without change, and no new field is added to the contract.
- The requester already sees their own `request_status` and `decided_at` (#2310, open question 5). They now also see "withdrawn" and its date for their own request. That is not a decision detail, so AC-17 holds. `decided_by` and `response_chat_uuid` stay removed for non-admins.
- Dialog: `STATUS_COLOR.withdrawn` (a neutral colour, e.g. `default`, so it is not read as a rejection), label key `join_request_status_withdrawn`. The "decided by" line already renders only when `decided_by` is set, so it stays hidden for withdrawn requests without change.
- Frontend types: `JoinRequestStatus` (`joinRequestOperations.ts`) and `MembershipRequestOriginContext.request_status` (`messageOriginOperations.ts`) gain `"withdrawn"`. Backend `MembershipRequestOriginView` needs no change.

### 9. Clean-up commands (TR-9)

- `cleanup_decided_join_request_notifications`: change `request_status__in=[APPROVED, REJECTED]` to "not pending" (exclude PENDING), and update the help text. Withdrawn requests normally have no type 9 left, because the endpoint deletes them. This only covers the case where the endpoint's clean-up failed in some way, and keeps the command's meaning ("every non-pending request").
- `cleanup_stale_membership_requests` (Decision 11, changed by Harald 2026-12-10): withdrawn requests of users who are active members of the project are deleted too, like on a direct add (#2377). Simplest: add `WITHDRAWN` to the existing "open or rejected request of active member" category (and rename its reason text accordingly). Withdrawn requests of non-members stay. Help text: name all statuses it deletes and state that withdrawn requests of non-members are kept. Status 4 is safe in the output: `RequestStatus(req.request_status).name` is only called on selected rows and works once the enum has `WITHDRAWN`. It already loops per row, so several rows per user and project are fine.
- `remove_membership_requests` / `remove_approved_membership_request`: no change (they loop over a queryset). Tests with several rows only.

### 10. Privacy check (AC-17), what the requester can reach

| Response | Exposes to the requester | OK |
|---|---|---|
| `my_interactions` | `open_join_request_id` (pending only), `has_requested_to_join` | yes |
| Withdraw endpoint | fixed success / 403 / 404 / 409 texts (simplicity); no `decided_by`; ownership checked before status (good practice) | yes |
| `join_requests/<id>/` (own) | status name, `decided_at`, message; no `decided_by`, no chat uuid | yes (confirmed by Harald) |
| Request endpoint "already exists" | single 400 text, no decider | yes |
| Notifications 10, 18 | no decider name | yes |
| Chat origin | status name to chat participants, no decider | yes |

**Known gap, not caused by this task and out of scope:** a rejected user sees an enabled Join button (`has_requested_to_join` false), then gets "already exists", which the frontend treats as success. That is the separate bug the brief lists. This task does not make it worse.

### 11. Affected files

Backend:
- `organization/utility/__init__.py` (`RequestStatus.WITHDRAWN`)
- `organization/models/members.py` (`withdrawn_at`, `Meta.constraints` instead of `unique_together`) + migration
- `organization/utility/requests.py` (duplicate count excludes withdrawn)
- `organization/views/project_views.py` (`GetUserInteractionsWithProjectView`, `ListProjectRequestersView`, new withdraw view)
- `organization/urls.py` (route before the catch-all)
- `organization/serializers/project.py` (`get_decided_at`)
- `organization/utility/notification.py` (type 21 helper)
- `climateconnect_api/models/notification.py` + migration (type 21)
- `organization/management/commands/cleanup_decided_join_request_notifications.py`, `cleanup_stale_membership_requests.py` (filter / help text)
- Tests next to `test_rejoin_project_team.py` and the #2328 tests: the AC-15 / AC-17 list, plus a migration test (existing rows survive; the constraint rejects a second non-withdrawn row and accepts several withdrawn rows; organisation requests unaffected), and the route-resolution test from §6. Race tests: the AC-4 cases can be written as "decide, then withdraw → 409" and "withdraw, then decide → 409" in sequence. The lock itself does not need a threaded test (same pattern as #2328). Patch `send_join_project_request_email` wherever type 9 is created (re-request tests), per memory "Tests never send real emails".

Frontend:
- `pages/projects/[projectId]/index.tsx`, `ProjectPageRoot.tsx` (open id plus requested state, set from `requestId`)
- `ProjectTeamContent.tsx` + a requester row (sibling of `OpenJoinRequestsList` or a variant of it), confirmation, withdraw call, 409 / error handling
- `JoinRequestDetailDialog.tsx` (`STATUS_COLOR`)
- `public/lib/joinRequestOperations.ts` (status type, withdraw call), `public/lib/messageOriginOperations.ts` (status type)
- `Notification.tsx`, `GenericNotification.tsx` (type 21)
- `public/texts/project_texts.tsx`, `public/texts/notification_texts.ts`

### 12. Mosy and API docs (updated with the implementation, after the texts are final)

- `doc/mosy/flows/project-join-request-flow.md`: new section "Requester withdraws a request" (team-tab row, confirmation, endpoint, check order, lock / first action wins, type 9 removed, type 21 to admins, no email, no requester notification). "Viewing a join request": add the requester row and the `withdrawn` status, and keep "Requester" deep-link access read-only. "Request clean-up": direct add also deletes withdrawn rows; leave keeps them; both commands as in §9. Add a short statuses line: pending → approved / rejected (admin) / withdrawn (requester); open = pending; at most one non-withdrawn request per user and project; re-request allowed only after withdraw. The "Toggle on" steps 5–6 gain "the requester row appears".
- `doc/mosy/entities/system-entities.md` → `MembershipRequest`: status enum adds Withdrawn; properties add the decision and withdrawal timestamps; replace "At most one request per user and project" with "At most one non-withdrawn request per user and project (database constraint); withdrawn requests are kept as history"; lifecycle adds "withdrawn rows are deleted on direct add and by `cleanup_stale_membership_requests` for active members, kept on leave". → `Notification`: "types 0–21"; the join request list adds 21.
- `doc/api-documentation.md`: the withdraw endpoint (responses, privacy), `open_join_request_id` on `my_interactions`, `withdrawn` as a status value and the widened `decided_at` in the detail endpoint, the line at 964 (a withdrawn request no longer blocks), type 21.
- `doc/mosy/flows/core-flows.md` and `architecture_overview.md` don't cover join requests today. No change.
- There is no `openapi-spec.yaml` / `asyncapi-spec.yaml` in `doc/mosy/`, so there is nothing to update there.

No new toggle, no email or Mailjet change, no change to `feature_toggles`.

---

## Out of Scope / Later

From the brief (section 9):
- Re-request after rejection, and the "rejected user sees an enabled Join button that fakes success" bug (separate issue).
- Protection against request / withdraw spam (accepted risk, D1).
- The "Requested" button as a second entry point ("Edit join request" + modal, like event registrations).
- Admin list or history of withdrawn requests.
- A requester detail dialog.
- Emails about a withdrawal, to anyone.
- A system message in the Respond chat, or closing the chat.
- Organisation join requests.
- Withdraw UI with the toggle off.
- A broader clean-up of timestamp-based "open" filters.

---

## Open Questions

None open.

Resolved by Harald, 2026-12-10: (1) texts approved as proposed; (2) requester row placement accepted (Decision 13); (3) approved and rejected requests keep blocking (Decision 10); (4) changed: `cleanup_stale_membership_requests` also deletes withdrawn requests of active members (Decision 11); (5) `JoinRequestDetailView` keeps showing status and date to the requester, never `decided_by` (AC-17).

---

## Risks

- **Medium: several rows per user and project break code that assumes one** (brief K2). Mitigated by the complete list in *Current state* and the tests in AC-13 / AC-15.
- **Medium: withdraw racing a decision** (brief K3). Mitigated by AC-4 (same lock and re-check as #2328 Decision 13).
- **Low: route collision.** The new route sits next to two catch-all routes (TR-5). Covered by tests that hit all routes.
- **Low: rollback after go-live** needs data cleanup (TR-10).
- **Low, accepted (D1): request / withdraw cycles spam admins** with type 9 notifications and emails.
- **Low: positional notification type list** mismatch shows the wrong renderer. Covered by AC-7 and tests.
- **Low: #2328 not merged first** (brief K4): this task depends on its types, payload and click handling. Sequence after #2328.

---

## AI Agent Insights and Additions

- **The decision view needs no change for AC-9.** Since #2328 it already refuses every non-pending status (manager pre-check and the locked re-check). Setting the status is enough; a timestamp-only withdrawal would not be.
- **The conditional constraint keeps today's behaviour exactly** for pending / approved / rejected and only frees withdrawn rows. That makes R13 (rejection blocks) and Decision 10 fall out of the constraint, and the existing `IntegrityError` path already turns a double click into "already exists".
- **`remove_membership_requests` and `remove_approved_membership_request` already loop over a queryset**, so they handle several rows without code change. They still need tests with several rows.
- **The frontend already gets `requestId` back** from the join request call but drops it. Using it lets the requester row appear immediately (AC-1).
- **Chat origin** returns the status name automatically via the enum; only the frontend type needs the new value, since the chat doesn't render the status.
- **Side note, not in scope**: `ListProjectRequestersView` returns a `Response` from `get_queryset` when the project doesn't exist, and prints the count on every call. Leave as is unless Archie wants it fixed alongside TR-3.

---

## Task Log

- [x] Brief written and decisions D1–D8 confirmed by Harald (2026-12-10)
- [x] Draft spec from the brief, code claims verified on the #2328 branch (Taskie, 2026-12-10)
- [x] Harald: team-tab data from `my_interactions`, privacy requirement (AC-17, TR-4, Decision 12) (2026-12-10)
- [x] Harald: AC-17 narrowed to "never expose the decider"; open question 5 resolved (2026-12-10)
- [x] Harald: texts approved, open questions 1–4 resolved (Decision 11 changed) (2026-12-10)
- [x] Archie: System impact
- [x] Implementation (backend, frontend, docs) (2026-12-14)
- [ ] Code review, validation

---

## Revision History

- 2026-12-10: first draft (Taskie), based on the brief and branch `notify-users-abour-project-join-request-outcome` (#2328). Texts proposed for review; System impact left for Archie.
- 2026-12-10: Harald's input applied: the requester's own open request id comes from the existing `my_interactions` endpoint (TR-4, Decision 12); privacy hard requirement and tests added (AC-17), withdraw responses never carry decision details (TR-5); AC-1 row content reduced to avatar and name, details optional; open question 5 added.
- 2026-12-10: Harald's correction applied: AC-17 narrowed to "the requester never learns who decided" (status is not private); `my_interactions` adding only the pending id is now a scope choice (TR-4, Decision 12); the 409 stays one simple message without a privacy rationale (TR-5); status assertions dropped from the AC-17 tests, decider assertions kept; open question 5 resolved (detail view keeps status and date for the requester).
- 2026-12-10: System impact written (Archie).
- 2026-12-10: Harald's answers applied: texts approved; row placement (Decision 13) and blocking rule (Decision 10) confirmed; Decision 11 changed: `cleanup_stale_membership_requests` also deletes withdrawn requests of active members (Current state, AC-13, AC-15, TR-9, System impact §9 / §12). System impact §3, §6, §10 reworded: the generic 409 / "already exists" / withdraw texts are a simplicity choice; privacy covers only `decided_by` / the admin's identity. Open questions cleared; status READY FOR IMPLEMENTATION.

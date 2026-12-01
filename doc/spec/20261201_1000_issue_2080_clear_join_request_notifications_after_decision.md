# Project Join Requests: Clear the join request notification of all admins once one admin has decided

**Status**: READY (decisions confirmed by the maintainer 2026-12-01)
**Type**: Bug fix, small, backend only (no model change, no migration, no API contract change), plus a one-off clean-up of existing data
**Date created**: 2026-12-01
**GitHub Issue**: [#2080](https://github.com/climateconnect/climatehub/issues/2080) "Bug: Join request notification for a project not cleared after one admin accepted the request"

**Related**:
- #2328: notify the admins about the *outcome* of a join request. This spec removes the stale "wants to join" notification; #2328 adds the replacement ("Jane Doe joined your team for Project X"). The two are independent, but see *Decisions* for how they fit.
- #2377 (`doc/spec/20261130_1328_issue_2377_clear_join_requests_on_manual_add.md`): same family of problem (stale request state after a team change), same clean-up helper module and clean-up command.
- #2310: open-requests list for admins (already hides decided requests).

**Touches** (areas, not a design):
- `backend/organization/views/project_views.py`: `ManageJoinProjectView.post` (approve / reject endpoint)
- `backend/organization/utility/notification.py` (home of `create_project_join_request_notification`)
- `backend/organization/management/commands/` (one-off clean-up of existing stale notifications)
- Backend tests next to `backend/organization/tests/test_rejoin_project_team.py`
- Docs: `doc/mosy/flows/project-join-request-flow.md`

---

## Problem Statement

When a user asks to join a project, every admin of the project gets an in-app notification (type `JOIN_PROJECT_REQUEST`) and an email. When one admin approves or rejects the request, the other admins keep seeing that notification as unread, although there is nothing left for them to do. If they click it they land on a request that is already decided (the endpoint answers `409 Request has already been decided`).

### Current state (verified in the code, 2026-12-01)

- `create_project_join_request_notification` creates **one** `Notification` (linked to the `MembershipRequests` row through `membership_request`) and one `UserNotification` per admin (`create_user_notification`). The read state lives on `UserNotification.read_at`, per admin.
- `ManageJoinProjectView.post` (approve / reject) updates the request through `MembershipRequestsManager.approve_request` / `reject_request` and, on approve, creates the "request approved" notification for the requester. It does **not** touch the admins' `UserNotification` rows.
- The admin open-requests list and `has_requested_to_join` already treat a request as open only while `approved_at` and `rejected_at` are both empty, so only the notification is stale.
- `Notification.membership_request`, `UserNotification.notification` and `EmailNotification.notification` all cascade on delete. Deleting a *request* removes its notifications (used by #2350 / #2377), but a decided request must stay (it records who decided, #2309).

**What we want**: as soon as a join request is decided (approved or rejected), the "wants to join your project" notification disappears from the notification list of **every** admin, including the admin who decided it.

**Why it matters**: admins are not asked to act on something that is done, the unread counter stays truthful, and admins do not click into a dead end.

---

## Decisions

Decisions 1 and 2 confirmed by the maintainer on 2026-12-01; the clean-up is its own command.

1. **Delete the admins' `UserNotification` rows, do not mark them read.** The issue asks to "remove the unread notifications". A read notification that still says "wants to join your project!" next to a decided request is misleading too. The shared `Notification` row and its `EmailNotification` records stay (email delivery bookkeeping, and the request keeps its history).
2. **Applies to approve and reject alike**, and to the deciding admin as well as the others.
3. **The requester's "request approved" notification (type 10) is not touched.**
4. **#2328 is out of scope here.** If it lands, its outcome notification is created *after* this clean-up and is not affected by it.

---

## User Stories

- As a project admin, when a colleague has already accepted or rejected a join request, I no longer see the "wants to join" notification, so I don't try to handle it again.
- As a project admin, my unread notification count only includes things I can still act on.

---

## Acceptance Criteria

### AC-1: Approving removes the notification for all admins
Given a project with two admins and a pending request by a user, both admins have an unread `JOIN_PROJECT_REQUEST` notification. When admin A approves, neither admin has a `UserNotification` for that request any more. The requester still gets the "request approved" notification.

### AC-2: Rejecting removes the notification for all admins
Same as AC-1 with reject. The requester gets no notification (unchanged).

### AC-3: Read notifications are removed too
If admin B had already read the notification before A decided, it is removed as well.

### AC-4: Other requests and users are untouched
Notifications of other requests, of the same user for other projects, and any other notification type of the admins are unchanged.

### AC-5: Failed decisions leave notifications alone
If the request is already decided (409), not found (404) or invalid (400), no notification is removed.

### AC-6: Atomic
Status change, member creation (approve), requester notification and notification clean-up succeed or fail together (`transaction.atomic`). A failure must not leave an approved request with the admins' notification still showing, nor the reverse.

### AC-7: Existing stale notifications are cleaned up once
A new, separate management command (not an extension of `cleanup_stale_membership_requests`) removes `UserNotification` rows of type `JOIN_PROJECT_REQUEST` whose request is already decided. Supports `--dry-run`, logs each affected row, is idempotent.

### AC-8: Tests
Backend tests cover AC-1 to AC-7, including a project with two admins, an already-read notification, a 409 on double decision, and the command (dry-run and real run).

### AC-9: Documentation
`doc/mosy/flows/project-join-request-flow.md` states that a decision clears the admins' request notifications. Deploy note: run the clean-up command once after release.

---

## Constraints

- No model change, no migration, no new endpoint, no change to request or response shapes.
- Frontend needs no change: the notification list and unread counter read from `UserNotification`. Verify that the open notification list refreshes on next fetch (no client-side cache that needs invalidating).
- Backend code style per `backend/agent.md`; dispatch Celery work (none expected here) via `transaction.on_commit`.

---

## System impact

- **Actors**: all admins of the project (notification list, unread count, email links), the requester (unchanged).
- **Data**: `UserNotification` rows deleted for decided requests. `Notification` rows are left behind without recipients, which is the same shape as the orphan clean-up in `doc/spec/20260814_1845_clean_up_orphaned_notification_references.md`; check that spec so these are not reported as new orphans.
- **Concurrency**: two admins deciding at the same moment are already serialized by the `already_decided` check (second gets 409). The clean-up is idempotent, so a repeat is harmless.
- **Emails**: already sent emails cannot be recalled. The link in them leads to the decided request, which is handled by the existing 409 / decided state.

---

## Out of Scope / Non-goals

- Notifying admins about the outcome (#2328).
- Changing what happens to notifications when a request is deleted (#2350, #2377).
- Organization join requests (not reachable today).
- Recalling or rewording emails.

---

## Open Questions

None. Resolved 2026-12-01: notifications are deleted (not marked read); the one-off clean-up is its own command.

---

## Risks

- **Low**: deleting `UserNotification` rows by `notification__membership_request` and type; a too-broad filter would remove unrelated notifications. Covered by AC-4 test.
- **Low**: orphaned `Notification` rows accumulate (see System impact).

---

## Task Log

- [x] Confirm Decisions 1 and 2 with the maintainer
- [ ] Add helper in `organization/utility/notification.py` that deletes the admins' `JOIN_PROJECT_REQUEST` user notifications for a request
- [ ] Call it from `ManageJoinProjectView.post` inside a `transaction.atomic` block, for approve and reject
- [ ] New separate clean-up command for existing data (`--dry-run`)
- [ ] Backend tests (AC-1 to AC-8)
- [ ] Update `doc/mosy/flows/project-join-request-flow.md`

---

## Revision History

- 2026-12-01: first draft.
- 2026-12-01: maintainer confirmed delete (not mark read) and a separate clean-up command; open questions closed.

# Project Join Requests: Clear join requests when an admin adds a member manually

**Status**: IMPLEMENTATION (spec finalised 2026-11-30; problem statement, decisions and System impact reviewed by the maintainer)
**Type**: Bug fix, small, mostly backend: request clean-up on the two "add member" endpoints, extended clean-up command for existing data, and a small frontend fix to the Manage members save flow (no model change, no migration, no API contract change)
**Date created**: 2026-11-30
**GitHub Issue**: [#2377](https://github.com/climateconnect/climatehub/issues/2377) (label "backend / Python", milestone "Join Requests v2")

**Part of Epic**: "Join Requests v2".
**Related**: #2350 "Joining to the team again" (added the clean-up of the *approved* request when a membership ends, and the command `cleanup_stale_membership_requests`), #2309 (stores the admin who decided a request), #2310 (join request dialog and open-requests list for admins).

**Touches** (areas, not a design):
- `backend/organization/views/project_views.py`: `AddProjectMembersView` ("add team members" endpoint) and `ChangeProjectCreator` ("change creator" endpoint, branch that creates a new member)
- `backend/organization/utility/requests.py` (home of the existing request clean-up helper `remove_approved_membership_request`)
- `backend/organization/management/commands/cleanup_stale_membership_requests.py`
- Backend tests next to `backend/organization/tests/test_rejoin_project_team.py`
- `frontend/src/components/project/ManageProjectMembers.tsx` (save flow on the Manage members page)
- Frontend test for `ManageProjectMembers` (new or adjusted, if practical)
- Docs: `doc/mosy/flows/project-join-request-flow.md` and any other `doc/mosy/` file Archie identifies; deploy note for the one-off clean-up run

---

## Problem Statement

A user can ask to join a project team (a join request, stored as `MembershipRequests`). A project admin can also add a person to the team directly, without going through a request. Today the direct add leaves any join request of that person for that project untouched. The membership and the request then disagree:

- **Pending request**: the person is a member, but their request is still open.
  - The project page reports `has_requested_to_join = true` for them, so they see the "requested" state instead of the member state.
  - Admins still see the request in the open-requests list. Approving it fails with "User is already a member of the project", so the admin cannot get rid of it.
  - The in-app notification about the request stays in the admins' notification lists.
- **Rejected request**: invisible while the person is a member, but it survives. If the person later leaves, the leave clean-up only removes *approved* requests (#2350), so the rejected request is still there and blocks them from requesting to join again ("Request already exists").

There are two ways an admin adds someone directly on the Manage members page:
- the normal "add member" save, which calls the "add team members" endpoint;
- adding a new person **and** making them Super Admin in the same save. The frontend then sends that person only to the "change creator" endpoint, which creates the membership itself. The bug is the same there.

Production data already contains such leftover requests from people who are members now.

Separately, the Manage members save flow redirects to the project page **before** its API calls have finished, and it hides failures. The team tab can therefore load stale members and stale open requests right after a save (which makes this bug look worse), and the existing "not all your updates have worked" message can never be shown.

**What we want**:
- Adding a person to the team directly, by either endpoint, overrides any join request of that person for that project. Afterwards no join request exists for that person and project, whatever its status, and the notifications that belong to those requests are gone.
- Existing leftover pending and rejected requests of active members can be cleaned up once with the existing clean-up command.
- After saving on the Manage members page, the user lands on the project page only once all changes have been processed, and sees the existing error message if any of them failed.

**Why it matters**: members see the right state on the project page, admins are not left with requests they cannot act on, a person who was added directly and later leaves can request to join again (as anyone else who left can since #2350), and admins see the true team and request state right after saving.

### Current state (verified in the code, 2026-11-30)

- `AddProjectMembersView` loops over the submitted team members. For each person it either creates a new `ProjectMember` row or, if an inactive row exists (the person left before, soft delete), reactivates it. It does not touch `MembershipRequests` and does not use a database transaction.
- `ChangeProjectCreator`: if the new creator has no `ProjectMember` row yet, it creates one with the creator role (the `else` branch, around line 1500 of `project_views.py`). It does not touch `MembershipRequests` and does not use a transaction.
- The existing helper `remove_approved_membership_request(user, project)` in `organization/utility/requests.py` deletes only *approved* requests and logs one `logger.info` line per deleted request (request id, user id, project id, reason). It is called when a member leaves (`LeaveProject`) and when an admin removes a member (`UpdateProjectMemberView.perform_destroy`), both inside `transaction.atomic()`.
- The duplicate check when creating a request (`MembershipRequestsManager`) counts requests of **any** status. That is why a leftover rejected (or pending) request blocks a new request.
- `has_requested_to_join` and the admin open-requests list both treat a request as open when neither `approved_at` nor `rejected_at` is set.
- Deleting a request removes its notifications by cascade: `Notification.membership_request` is `on_delete=CASCADE`, and `UserNotification.notification` and `EmailNotification.notification` are both `on_delete=CASCADE`. Emails that were already sent cannot be recalled, which is fine.
- The command `cleanup_stale_membership_requests` removes only *approved* project requests whose user has no active membership. It supports `--dry-run`, prints each affected request, logs it, and warns about duplicate `ProjectMember` rows.
- `ManageProjectMembers.tsx`: `onSubmit` runs `Promise.all` over a `map` whose callback returns nothing, and the request helpers (`deleteMember`, `updateMember`, `createMembers`, `updateCreator`) catch and only log their own errors. `Promise.all` therefore resolves at once, `handleSubmit` redirects with the success message straight away, and its error branch (`not_all_your_updates_have_worked`) is unreachable. `ProjectTeamContent` already loads members and open requests when it mounts, so a correctly timed redirect is enough for a fresh view.

### Domain notes

- Only project join requests are reachable today. `MembershipTarget.ORGANIZATION` exists in the model and in `MembershipRequestsManager`, but no endpoint creates organisation join requests.
- Approving a request (`approve_request`) keeps the request (status approved) and adds the member; that is the intended record of an accepted request while the person is a member. An approved request of someone who is added directly can only be leftover legacy data (leaving, removal and the clean-up command already delete it once a membership ends). The direct add is the relevant latest state, so it is deleted like any other status.
- Known debt, **out of scope**: `ProjectMember` soft delete (`is_active`) is not respected everywhere. This task must work with both the "new member" and the "reactivated member" branch of the add endpoint, but does not change how `is_active` is handled.

---

## Decisions (maintainer, 2026-11-30)

1. **`ChangeProjectCreator` is in scope.** Its member-creating branch applies the same request clean-up, in the same transaction as the member creation.
2. **Existing bad data is in scope.** `cleanup_stale_membership_requests` is extended to also delete pending and rejected project requests of users who have an active membership in that project. It is run once after release, dry run first.
3. **Approved requests are deleted on direct add**, regardless of status (legacy leftovers only; the manual add is the relevant latest state). There is no record of who added a member manually (`ProjectMember` has no "added by"); that is a non-goal (see Out of Scope), with no follow-up action from this task.
4. **The frontend save-flow fix is in scope**, kept tight: the redirect waits for all calls, failures reach the existing generic error message. No per-member error details, no broader error-handling refactor.
5. **One transaction per person**, not all-or-nothing for the whole save.

---

## User Stories

- As a **person who asked to join and was then added directly by an admin**, I see that I am a member, not that my request is pending.
- As a **project admin**, after adding someone directly (as a member or as the new Super Admin) I no longer see their join request in the open requests or my notifications, and I am never stuck with a request I cannot approve.
- As a **person who was added directly and later left**, I can request to join again, even if an earlier request of mine had been rejected.
- As a **project admin saving the Manage members page**, I land on the project page only when my changes are done, see the current team and requests there, and am told if something did not work.
- As the **maintainer**, I can clean up leftover requests created by this bug with the existing command, checking a dry run first.

---

## Acceptance Criteria

### AC-1: A direct add via "add team members" removes the person's join requests for that project

1. When an admin adds a person through the "add team members" endpoint, every join request of that person for **that** project is deleted, whatever its status (pending, approved, rejected).
2. This applies to both cases of the endpoint: a newly created membership and a reactivated (previously inactive) membership.
3. Requests of the same person for **other** projects, and requests of other people for this project, are not touched.
4. Adding a person who has no join request works exactly as today, with no error.
5. For each person, the membership change and the request deletion succeed or fail together (one transaction per person). A failure for one person must not leave a member with a leftover request, nor a deleted request without the membership. Other people in the same save are not rolled back.
6. Each deleted request is logged in the same way and at the same level as the existing approved-request clean-up (request id, user id, project id, and a reason such as "added directly by an admin").
7. Notifications linked to a deleted request (the admins' "wants to join" notification and, where present, the requester's "approved" notification) are gone afterwards, together with their per-user and email notification records.

*Hint (suggestion, not a requirement)*: a helper next to `remove_approved_membership_request` that clears all requests of a user for a project, reused by both endpoints, keeps the clean-up rules in one place. Whether to generalise the existing helper or add a second one is the implementer's call.

### AC-2: A direct add via "change creator" removes the person's join requests for that project

1. When the "change creator" endpoint creates a new membership for a person who was not a member yet (the person is added and made Super Admin in one save), every join request of that person for that project is deleted, whatever its status, with the same scope, logging and notification behaviour as AC-1.3, AC-1.6 and AC-1.7.
2. The member creation and the request deletion happen in one transaction.
3. The branch for a person who already has a membership row is unchanged by this task (see Out of Scope: `is_active` debt).
4. Request and response of the endpoint are unchanged.

### AC-3: Clean-up command covers leftover pending and rejected requests

1. `cleanup_stale_membership_requests` additionally deletes **pending and rejected project** join requests whose user has an **active** `ProjectMember` row for the request's project.
2. Its existing behaviour stays: approved requests of users without an active membership are still deleted; requests of non-members that are pending or rejected are **not** deleted (they are legitimate); approved requests of active members are **not** deleted (they are the record of an accepted request).
3. `--dry-run` reports what would be deleted without deleting, for the new category too.
4. Each affected request is printed and logged as today, in a way that lets the operator tell the two categories apart (e.g. status in the output), and the final count covers both categories.
5. Notifications linked to deleted requests are removed by cascade, as in AC-1.7.
6. The command's help text describes both categories.

### AC-4: Manage members page waits for the save and shows failures

1. After pressing Save on the project's Manage members page, the redirect to the project page happens only after **all** API calls of that save (delete, update, add, change creator) have finished.
2. If all calls succeed, the existing success message is shown, as today.
3. If any call fails, the user is redirected with the **existing** generic error message (`not_all_your_updates_have_worked`). No per-member details and no new texts.
4. The validation that stops a save before any call (exactly one creator) behaves as today.
5. No new reload mechanism: the project page's team tab already loads members and open requests on mount.
6. The calls of one save are still sent as today (same endpoints, same payloads); only the waiting and error propagation change.

### AC-5: Observable results

1. After a direct add of a person with a pending request (via either endpoint), the project page reports `has_requested_to_join = false` for that person, and the admin open-requests list no longer contains the request.
2. After a direct add of a person with a rejected request, and the person then leaving the team, the person can create a new join request successfully.
3. After saving the Manage members page with a direct add, the team tab shows the new member and no longer shows their request, without a manual reload.

### AC-6: Tests

Backend (Django test framework, existing patterns in `test_rejoin_project_team.py`):
1. Add endpoint, rejected request: cleared on direct add; after leaving, the person can request to join again.
2. Add endpoint, pending request: cleared; `has_requested_to_join` is `false`; the linked notification and its user notifications are gone.
3. Add endpoint, reactivated member with a pending request: request cleared.
4. Add endpoint, no request: succeeds and changes nothing else.
5. Scope: a request of the same person for another project, and of another person for the same project, survive.
6. Change creator endpoint: a non-member with a pending (or rejected) request is made creator; the membership exists and the request and its notification are gone.
7. Clean-up command: pending and rejected requests of an active member are deleted; pending/rejected requests of a non-member and approved requests of an active member survive; existing approved-request behaviour still works; `--dry-run` deletes nothing and reports the new category.
8. Existing tests in `test_rejoin_project_team.py` and `test_membership_requests_admin.py` still pass (in particular the rule that **leaving** keeps a rejected request).

Frontend (Jest, if practical):
9. A test for `ManageProjectMembers` showing that the redirect happens only after the API calls have finished, with the success message on success and the generic error message when a call fails.

Run the full local backend suite and the frontend tests before reporting green; `yarn lint` and `yarn format` for the frontend, `make format` for the backend.

### AC-7: Documentation and deploy note

1. The join request flow documentation states the rule: a direct add by an admin (as member or as new Super Admin) removes any join request of that person for that project. Exact file(s) and wording to be confirmed by Archie (System impact).
2. The helper's docstring and the command's help text describe what they delete and when.
3. A deploy note (in the PR description and this spec's task log) says: after release, run `cleanup_stale_membership_requests --dry-run` once on production, check the output (expected: about 19 requests, 12 existing category + 7 new category, see System impact, "Deploy and operations"), then run it without `--dry-run`.

---

## Constraints

- **No model change, no migration.**
- **No API contract change** for the add, change-creator, request and project user-info endpoints.
- **Leave and remove behaviour stay as they are**: leaving or being removed still deletes only the approved request and keeps rejected ones (existing test `test_leave_keeps_rejected_request`). This task changes only what happens on a direct add, plus the one-off clean-up.
- **Not behind a feature toggle**: this is a data-consistency fix and is correct with `PROJECT_JOIN_REQUEST_CONFIRMATION` on or off.
- Do not change the `is_active` soft-delete handling (known debt, separate tasks).
- Frontend: keep the change to the save flow of `ManageProjectMembers.tsx`; reuse the existing success and error texts.

---

## System impact

*Written by Archie, 2026-11-30. Based on `doc/mosy/flows/project-join-request-flow.md`, `doc/mosy/entities/system-entities.md`, `doc/mosy/flows/core-flows.md` and the current code. `doc/mosy/` has no OpenAPI or AsyncAPI file, so there is no API spec to update.*

### Summary

A consistency fix inside the existing "project team membership" area. No new actor, entity, field, endpoint or event. One rule is added to the join request lifecycle: **a direct add by an admin is the latest state and removes the person's join request for that project.** The clean-up command gets one more category for existing data. The frontend save flow waits for its calls.

### Actors and flows affected

| Flow | Actor | Change |
|---|---|---|
| Add team members (Manage members page, "add member" save) | Project admin | For each added person (new or reactivated membership), the person's join request for this project is deleted in the same transaction as the membership change. |
| Change creator, new-member branch (add a person and make them Super Admin in one save) | Project admin | Same clean-up, in the same transaction as the member creation. Existing-row branch unchanged. |
| Manage members save (frontend) | Project admin | Redirect waits for all calls; any failure leads to the existing generic error message. |
| Join request lifecycle (request, approve, reject, view) | Requester, project admin | Behaviour unchanged. Effect: after a direct add, the person no longer shows as "requested", the request leaves the admin's open list and the admins' notification list, and approving it is no longer possible (it is gone). |
| Leave team / admin removes member | Member, project admin | **Unchanged.** Still deletes only an approved request and keeps a rejected one. After a direct add there is no request left, so this clean-up is a no-op for those people. |
| One-off data repair | Maintainer (operator) | `cleanup_stale_membership_requests` gets a second category (see below). |

Not affected: organisation member adds (`ManageOrganizationMembers.tsx`, organisation endpoints), organisation join requests (no endpoint creates them), event registration, chat, hubs.

### Data and state changes

- **Entities touched**: `MembershipRequest` (deleted), `ProjectMember` (created or reactivated, as today). No model change, no migration.
- **At most one request per person and project**: the model enforces uniqueness on (user, project). "All requests of the person for the project" is therefore at most one row; the clean-up should still not assume it exists.
- **Notification cascade on request deletion**: deleting a request deletes its `Notification` rows (the admins' "wants to join" notification and, for an approved request, the requester's "approved" notification), and by cascade their `UserNotification` and `EmailNotification` rows. This is permanent; emails already sent stay sent. Rejections have no notification.
- **Status scope**:
  - Runtime clean-up (direct add): all statuses (pending, approved, rejected).
  - Command, existing category: approved requests of people **without** an active membership (unchanged).
  - Command, new category: pending and rejected requests of people **with** an active membership in that project.
  - Kept by the command: approved requests of active members (record of an accepted request) and pending/rejected requests of non-members (legitimate).
- **Logging**: one info line per deleted request (request id, user id, project id, reason), at the same level as the existing approved-request clean-up. The reason should tell a direct add apart from "membership ended".
- **Relation to `remove_approved_membership_request`**: the existing helper is for "membership ended" and must keep deleting only approved requests (rule from #2350, covered by `test_leave_keeps_rejected_request`). The direct-add clean-up has a different rule (all statuses). Whether this becomes a second helper or a status parameter on a shared one is the implementer's call; the two call sites for "membership ended" must not change behaviour.

### API contract

**No change.** `POST /api/projects/<url_slug>/add_members/`, `POST /api/projects/<url_slug>/change_creator/`, the request/approve/reject endpoints, the open-requests list and the project user-info endpoint keep their request and response shapes and status codes. Observable effects only through data: `has_requested_to_join` becomes `false` for the added person and the request disappears from the open-requests list.

Approving a request that a direct add has just deleted now fails as "request not found" instead of "User is already a member of the project". Both are error responses the admin dialog already handles; not a contract change.

### Transactions and concurrency

- **Per person, not per save** (Decision 5). In the add endpoint, each person's membership change and request deletion form one transaction. In change creator, the member creation and request deletion form one transaction. The old creator's demotion in change creator stays outside that transaction, as today (not in scope).
- **Failure of one person in the add endpoint**: the endpoint has no per-person error response today (it returns 201 or fails as a whole). **Decided (maintainer, 2026-11-30):** an unexpected error for one person fails the request with a 500, so the frontend shows its generic error message (AC-4). People processed before stay committed (one transaction per person), people after are not processed. Not ideal, but accepted as rare; Sentry provides the details. Catching and continuing (201) is rejected because it would hide the failure. The partial-failure behaviour itself is pre-existing and out of scope beyond this decision.
- **Race: admin approves while another admin adds directly.** If the add commits first, the request is gone and the approval fails with "not found". If the approval commits first, the person is a member and the add then creates a duplicate `ProjectMember` row (existing, out-of-scope duplicate issue) and deletes the approved request. The end state is consistent in both cases (member, no request).
- **Race: person sends a join request while being added.** If the request is created after the add's transaction committed, it survives. Request creation does not check existing membership today (the duplicate check only looks at existing requests). This is rare, pre-existing and not fixed by this task; the clean-up command's new category would catch such rows if it is ever run again.
- **Frontend parallel calls**: delete, update, add and change creator still run in parallel within one save (no ordering introduced). The add and change-creator calls never contain the same person, so the two clean-ups do not overlap.

### Known gaps (consistent with Out of Scope)

- Change creator, existing-row branch: a former member with an inactive row who is made Super Admin keeps any leftover request, and the inactive row is not reactivated. Belongs to the `is_active` debt.
- The command's new category only covers people with an **active** row. Leftover pending/rejected requests of people in the case above are not cleaned.

### Data consistency note for the clean-up command

The command selects by status (`request_status`), while "open request" on the project page and in the admin list is decided by the timestamps (`approved_at` / `rejected_at` both empty). Current code sets both together, but older rows might not. A row with status approved and no `approved_at` would appear open in the UI but is neither deleted at runtime by leave/remove nor by the new command category. Recommended: in the dry-run output, print the status (AC-3.4) and, before the real run, check once on production that no project request has a status that disagrees with its timestamps. If such rows exist, bring them back to the maintainer before deleting anything; do not widen the command on the spot.

**Resolved (maintainer, 2026-11-30):** the new category is defined by `request_status`, as AC-3 says. The production check has already been done (read-only, 2026-11-30, project requests grouped by status, timestamps and membership):

| Status | Timestamps | Membership | Rows | Command effect |
|---|---|---|---|---|
| pending | none | not a member | 311 | kept (legitimate open requests) |
| pending | none | **active** member | 7 | deleted by the **new** category |
| approved | `approved_at` | no member row | 10 | deleted by the **existing** category |
| approved | `approved_at` | inactive member row | 2 | deleted by the **existing** category |
| approved | `approved_at` | active member | 98 | kept (normal record) |
| approved | `approved_at` **and** `rejected_at` | not a member | 1 | deleted by the existing category (only status/timestamp mismatch; the UI does not treat it as open) |
| rejected | `rejected_at` | not a member | 3 | kept |

There are no rejected requests from active members, no approved rows without `approved_at`, and no pending rows with timestamps. Status and timestamps agree, so the risk described above does not apply to current data, and no extra pre-run check is needed beyond the normal dry run. The 12 stale approved rows show that the existing category has apparently never been run on production.

### Deploy and operations

1. Deploy normally. No migration, no feature toggle, no configuration change.
2. After release, run on production `cleanup_stale_membership_requests --dry-run` once. Check the listed requests per category (status visible) and the total count. **Expected dry-run result (based on the 2026-11-30 data check): 19 requests** = 12 approved requests of people without an active membership (existing category, incl. the one row with both timestamps) + 7 pending requests of active members (new category). Small differences from data created since then are normal; a large difference should go back to the maintainer before the real run.
3. No separate status-vs-timestamp check is needed (done on 2026-11-30, see above).
4. Run the command without `--dry-run`. The deleted requests are in the command output and the log (only trail, since notifications are removed by cascade).
5. Record the counts in this spec's task log and in the PR description (AC-7.3).

### `doc/mosy/` updates (apply during implementation)

1. **`doc/mosy/flows/project-join-request-flow.md`**: add a section after "Notification of project admins", for example:

   > ## Request clean-up (independent of the toggle; spec `20261130_1328_issue_2377_clear_join_requests_on_manual_add.md`)
   >
   > - **Direct add by an admin**: when an admin adds a person to the team directly (Manage members: add as member, which also reactivates a former member, or add as new Super Admin), any join request of that person for that project is deleted, whatever its status, together with its notifications. Membership change and deletion happen together per person.
   > - **Membership ends** (leave or removal by an admin): only an approved request is deleted, so the person can request to join again; a rejected request is kept (#2350).
   > - **One-off repair**: the management command `cleanup_stale_membership_requests` deletes approved requests of people who are no longer active members, and pending or rejected requests of people who are active members. Run with `--dry-run` first.

2. **`doc/mosy/entities/system-entities.md`**, `MembershipRequest`: add under Relationships/notes:
   - At most one request per user and project.
   - Deleting a request deletes its notifications (cascade).
   - Lifecycle: deleted when the user is added to the team directly by an admin; the approved request is deleted when the membership ends.

3. **No change** to `doc/mosy/flows/core-flows.md` (it has no join request or project team flow; adding one would be scope creep), `doc/mosy/architecture_overview.md` (no new component), `doc/mosy/metrics/` (no new metric or event). No OpenAPI or AsyncAPI file exists in `doc/mosy/`, and none is needed for this task.

### Maintainer decisions on Archie's open points (2026-11-30)

1. **Error behaviour of the add endpoint for one failing person**: confirmed. An unexpected error for one person fails the request with a 500 and the frontend shows its generic error message; people already processed stay committed (one transaction per person). Accepted as rare; Sentry gives the details.
2. **Status vs timestamps**: confirmed. The new command category is defined by `request_status` (AC-3). The production data check is done (see "Data consistency note"); only the normal dry run is needed before the real run.
3. **Confirmed out of scope**:
   - Members can still create join requests (request creation does not check membership). Out of scope; no follow-up issue (maintainer decision).
   - A former/inactive member made Super Admin via change creator (existing-row branch): `is_active` debt; the maintainer wants to remove `is_active` as soon as possible.
   - Partial failure in the add endpoint: pre-existing, out of scope beyond decision 1.

---

## Out of Scope / Non-goals

- **Audit record of who added a member manually.** `ProjectMember` has no "added by"; the maintainer is considering a generic audit logging system separately. No follow-up action from this task.
- **Error handling beyond AC-4**: no per-member error details, no partial-success reporting, no broader refactor of error handling in the frontend (generally weak in this project; deliberately not tackled here).
- The same save-flow pattern in `ManageOrganizationMembers.tsx` (organisation members page) is not changed.
- `ProjectMember` `is_active` debt (admin checks ignoring `is_active`, hard vs soft delete differences between leave and admin removal, and the `ChangeProjectCreator` branch for an existing, possibly inactive, membership row). Handled by [#2431](https://github.com/climateconnect/climatehub/issues/2431), which removes the flag.
- Duplicate `ProjectMember` rows when the add endpoint is called for someone who is already an active member.
- Organisation join requests (no endpoint creates them today).
- **Members can still create join requests**: request creation does not check existing membership. Confirmed out of scope 2026-11-30; the maintainer decided no follow-up issue is needed.
- **Partial failure in the add endpoint** (earlier people committed, later ones not processed): pre-existing; only the 500 behaviour in System impact, "Transactions and concurrency", is decided here.
- Unrelated quirks in `AddProjectMembersView` (e.g. the availability lookup cannot raise its "not found" error).

---

## Open Questions

None. All five questions were decided by the maintainer on 2026-11-30 (see Decisions), and Archie's two open points as well (see System impact, "Maintainer decisions on Archie's open points").

---

## Risks

- **Notification deletion is permanent**: admins lose the "wants to join" notification once the person is added. Intended, but irreversible.
- **One-off clean-up on production deletes data**: mitigated by the mandatory dry run and the logged list of deleted requests.
- **Changed timing on the Manage members page**: the redirect now waits for the slowest call, and failures that were silently ignored before now show the error message. Both are intended, but users may notice them.
- **Parallel calls in one save**: delete, update, add and change creator still run in parallel, as today; this task does not introduce ordering.

---

## Task Log

| Date (UTC) | Entry |
|---|---|
| 2026-11-30 | Spec drafted from issue #2377 and code review (`project_views.py`: `AddProjectMembersView`, `UpdateProjectMemberView`, `LeaveProject`, `ChangeProjectCreator`, user-info and open-requests endpoints; `utility/requests.py`; `models/notification.py`; `models/members.py`; `cleanup_stale_membership_requests`; `organization_views.py` add paths; `test_rejoin_project_team.py`). Discrepancies with the issue's proposal recorded under "AI Agent Insights". |
| 2026-11-30 | Maintainer decisions on all five open questions: `ChangeProjectCreator` in scope; existing data cleaned via the extended command (dry run first); approved requests deleted on direct add, audit of manual adds a non-goal; frontend save-flow fix in `ManageProjectMembers.tsx` in scope with tight error handling; one transaction per person. Folded into Decisions, ACs (AC-2, AC-3, AC-4 new), tests, Out of Scope, Touches. Verified the frontend save flow in `ManageProjectMembers.tsx`. Ready for Archie. |
| 2026-11-30 | Archie: System impact section written (no API or model change; per-person transactions; command categories; deploy steps; `doc/mosy/` updates for `project-join-request-flow.md` and `system-entities.md`; two open points). |
| 2026-11-30 | Maintainer decisions on Archie's open points: add endpoint fails with 500 on an unexpected per-person error (earlier people stay committed); command category defined by `request_status`. Read-only production data check recorded (status and timestamps agree; expected first run: 19 deletions, 12 existing + 7 new category). Confirmed out of scope: members creating join requests (follow-up candidate), inactive member made Super Admin (`is_active` debt), partial failure in the add endpoint. Ready for IMPLEMENTATION. |
| 2026-11-30 | Spec finalised (v1.0) and committed on branch `clean-up-existing-join-requests-for-projects-when-adding-members-manually`; status IMPLEMENTATION. |
| 2026-11-30 | Implemented: new helper `remove_membership_requests` (all statuses) used per person inside `transaction.atomic()` in `AddProjectMembersView` and the new-member branch of `ChangeProjectCreator`; `cleanup_stale_membership_requests` gained the "pending/rejected of active member" category (status and reason in output); `ManageProjectMembers.tsx` waits for all calls (`Promise.allSettled`) and redirects with the generic error message if any failed; `doc/mosy` flow and entity docs updated. Tests: backend 1390 OK (15 skipped), frontend 1116 OK; new Jest test fails against the old component. |
| 2026-11-30 | Independent review: no blocking findings. Fixed: double submit on Manage members (Save disabled and second submit ignored while saving); extra tests (rollback on reactivation, two-person failure behaviour, deletion log line, email notification and open-requests list, both command categories in one run, frontend validation path and double submit); command reads each category once so the printed list, count and deletion match. |
| 2026-11-30 | **Deploy note**: after release run `cleanup_stale_membership_requests --dry-run` once on production and check the output (expected about 19 requests: 12 approved requests without active membership + 7 pending/rejected requests of active members). If it matches, run it without `--dry-run` and record the counts here and in the PR. |

## AI Agent Insights and Additions

- **Issue vs code: line number.** The issue points to "around line 1303"; `AddProjectMembersView` now starts at about line 1367 (`project_views.py`), the member creation at about 1406.
- **Issue vs code: "the existing helper".** The helper is `remove_approved_membership_request` in `organization/utility/requests.py`. It deletes approved requests only, one by one, with one `logger.info` line each. The issue's proposed name `remove_membership_requests` is a suggestion; the spec does not prescribe it.
- **Issue vs code: transaction.** Neither `AddProjectMembersView` nor `ChangeProjectCreator` uses `transaction.atomic()` today; the transactions are new.
- **Cascade confirmed.** `Notification.membership_request`, `UserNotification.notification` and `EmailNotification.notification` are all `CASCADE`. Besides the admins' "wants to join" notification, the requester's "approved" notification is also linked to the request; rejections create no notification.
- **Why the rejected case blocks rejoining.** Not only the leave clean-up: the duplicate check on request creation counts requests of every status.
- **Consistency with #2350**: leaving keeps rejected requests on purpose. This spec does not change that rule; after a direct add, there is simply no rejected request left to keep.
- **Clean-up command boundaries**: the new category is deliberately narrow (pending/rejected **and** active member). Pending/rejected requests of non-members are legitimate and must stay; approved requests of active members are the normal record of an accepted request.
- **Frontend**: `ManageOrganizationMembers.tsx` appears to use the same save pattern; left out of scope per the "keep it tight" decision.

---

## Revision History

| Version | Date | Changes |
|---|---|---|
| 0.1 (Draft) | 2026-11-30 | First draft from issue #2377 and current code. |
| 0.2 (Draft) | 2026-11-30 | Maintainer decisions folded in: `ChangeProjectCreator` path, clean-up command extension, frontend save-flow fix, per-person transaction; open questions closed. |
| 0.3 (Draft) | 2026-11-30 | System impact section added by Archie. |
| 0.4 (Draft) | 2026-11-30 | Archie's open points decided (500 on per-person failure; status-defined command category); production data check and expected dry-run result (19) added to the deploy note; out-of-scope confirmations recorded. |
| 1.0 | 2026-11-30 | Spec finalised, status IMPLEMENTATION. `is_active` debt linked to #2431; no follow-up issue for members creating join requests. |

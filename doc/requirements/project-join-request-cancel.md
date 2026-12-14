# Requirements brief: Withdraw a project join request

**GitHub issue**: [#2424](https://github.com/climateconnect/climatehub/issues/2424) "Project join requests - Cancel join request" (label: frontend / UX, epic "Join Requests v2")
**Status**: Decisions made by the maintainer (Harald), 2026-12-10. Ready for the spec phase.
**Date**: 2026-12-10
**Related**: #2328 (outcome notifications, spec `doc/spec/20261209_1345_issue_2328_notify_join_request_outcome.md`), #2080 (clearing "wants to join" notifications), #2310 (request dialog, `?join_request={id}`), #2311 (Respond chat), #2377 / #2350 (deleting requests on direct add / leave), #2308 (admin email).

Wording: the user-facing action is **"Withdraw request"** / **"Anfrage zurückziehen"**, and the status is **"withdrawn"** / **"zurückgezogen"** (D4). The issue title says "cancel". This brief uses "withdraw" throughout, except in quotes from the issue.

---

## 1. Problem statement

A UserProfile that has sent a join request to a Project cannot take it back. If they change their mind, sent it by mistake, or no longer have time, the request stays open for the project admins. Admins keep seeing it, keep being reminded of it, and may approve someone who no longer wants to join. The requester's only signal is a disabled "Requested" button, with no way to act on it.

## 2. Users and stakeholders

| Who | Goal | Context |
|---|---|---|
| **Requester** (logged-in UserProfile, not a member of the Project) | Take back a request they no longer want, without having to contact the admins | Often a volunteer with little time. Sees only the "Requested" button today. EN and DE. |
| **Project admins** (Super Admin and Administrator) | Know that a request no longer needs a decision, and not act on it by mistake | Get a "wants to join" in-app notification and an email per request. Decide in `JoinRequestDetailDialog` (toggle on). |
| **Maintainers** | Small, consistent change on top of the recent join request work | Volunteer time is scarce. The join request flow changed a lot in v2 (#2308 to #2328). |

## 3. Current situation (checked in the code on 2026-12-10, branch with #2328)

- **Storage**: `MembershipRequests` has `request_status` PENDING / APPROVED / REJECTED, timestamps `approved_at` / `rejected_at`, `decided_by`, `response_chat`. `unique_together = ("user", "target_project")`: one request row per user and project, ever. `MembershipRequestsManager` also refuses a new request when any row exists, whatever its status. [Confirmed, code]
- **"Open" is derived from timestamps, not status**: `has_requested_to_join` (project user-info endpoint) and `ListProjectRequestersView` (admin open-requests list, badge, legacy modal) treat a request as open when `approved_at` and `rejected_at` are both empty. [Confirmed, code]
- **Requester today**: sees only the disabled "Requested" Join button. The team tab shows the open-requests list to admins only. A requester can open their own request via `?join_request={id}` (status and message, read only), but nothing links them there. [Confirmed, code]
- **Admins today**: "wants to join" notification (type 9) and email link to `?join_request={id}` with toggle `PROJECT_JOIN_REQUEST_CONFIRMATION` on (#2328). The dialog shows the status chip (pending / approved / rejected), Approve / Decline only while pending, and **Respond** (#2311 chat) for every status when `PROJECT_JOIN_REQUEST_RESPOND_CHAT` is on. [Confirmed, code]
- **Decisions**: approve / reject lock the request and re-check that it is still pending inside one transaction (409 otherwise), notify the requester (types 10 / 18) and the other admins (19 / 20), and delete all admins' type 9 notifications (#2080). [Confirmed, code]
- **Re-requesting**: only possible after leaving the team (#2350 deletes the approved request) or after a direct add (#2377 deletes all requests). A rejected request blocks forever. [Confirmed, code]
- **Workaround today**: none on the platform. The requester would have to contact an admin some other way and ask them to decline. [Assumed]
- **Known side bug (not in scope)**: a rejected user sees an enabled Join button; clicking it returns "already exists", which the frontend shows as success ("Requested"). [Confirmed, code]

Comparable platforms were not researched: withdrawing a pending request is a common, low-risk pattern, and the decisions here follow the platform's existing join request flow.

## 4. Key user flows

### F1: Requester withdraws (toggle `PROJECT_JOIN_REQUEST_CONFIRMATION` on)
1. Requester has a pending request and opens the Project's team tab.
2. They see their own open request as a single row, styled like the admin's open-requests list. Where admins have the "details" button, the requester has **"Withdraw request"**.
3. Clicking it opens a short confirmation ("Withdraw your request? The admins will be informed.") with confirm and back.
4. On confirm the request becomes withdrawn. Success feedback is shown, the row disappears, and the Join button becomes active again.
5. All admins' "wants to join" notifications for this request are removed. Every admin gets one new in-app notification ("{user} withdrew their request to join {name}") that links to `?join_request={id}`.

Exceptions:
- **The request was decided in the meantime** (approved / declined by an admin): the withdraw fails. The requester gets a short message that the request was already decided, and the page shows the real state. No special UX beyond that (D6).
- **Network or server error**: error feedback, the request stays pending, the row stays.
- **Back in the confirmation step**: nothing changes.

### F2: Admin follows an old link to a withdrawn request
1. Admin clicks the old "wants to join" email (or the withdraw notification).
2. The request dialog opens with status "withdrawn". There is no Approve / Decline. **Respond** (chat) stays available when its toggle is on.
3. An approve / decline call for a withdrawn request (stale tab, API) is refused with the existing "already decided" response, and nothing changes.

### F3: Requester requests again after withdrawing
1. Join button is active again. The requester sends a new request (with optional message, as today).
2. A **new** request is created. The old withdrawn request stays and old links keep showing it as withdrawn (D1).
3. Admins get the normal "wants to join" notification and email for the new request.

### F4: Toggle off
No withdraw UI. The legacy requesters modal and the badge must not show withdrawn requests (relevant only if a request was withdrawn while the toggle was on).

## 5. Pain points (ranked)

1. **Requester cannot take back a request**: no control, no way out short of contacting admins off-platform. [Confirmed, issue]
2. **Admins spend attention on requests nobody wants anymore**, and may approve someone who has lost interest. [Assumed]
3. **No way back after a mistake**: today any existing request blocks a new one. [Confirmed, code]

## 6. Requirements

### Must
- **R1** The requester can withdraw their own **pending** project join request. [Confirmed, D4]
- **R2** Only the requester can withdraw. Admins use Decline. [Confirmed, D6]
- **R3** Withdraw is only possible while the request is pending. If the request is being decided at the same time, the first action wins and the other fails without side effects. The withdraw uses the same locking and re-check as the approve / reject decision. [Confirmed, D6]
- **R4** A withdrawn request is kept with its own status "withdrawn" (with when it happened). It cannot be approved or declined anymore. [Confirmed, issue + D2]
- **R5** Respond (#2311 chat) stays available to admins on a withdrawn request. No automatic message is posted in the chat. [Confirmed, D2]
- **R6** Team tab, requester view: the requester sees their own open request as a row, with a "Withdraw request" button where admins have "details". No detail dialog for the requester. [Confirmed, D4]
- **R7** Short confirmation step before withdrawing. After success: success feedback, row gone, Join button active again. [Confirmed, D4]
- **R8** On withdraw, all admins' "wants to join" (type 9) notifications for that request are deleted, as #2080 does on a decision. [Confirmed, D3]
- **R9** On withdraw, **all** current admins of the Project (Super Admin and Administrator, as for type 9) get one new in-app notification linking to `/projects/{slug}?join_request={id}` (with `hub=` when there is hub context). It is marked read when clicked or dismissed in the bell, like the #2328 outcome notifications. No email. [Confirmed, D3]
- **R10** Opening a withdrawn request (old email, notification, deep link) shows the status "withdrawn" (EN/DE) and no Approve / Decline. [Confirmed, issue]
- **R11** Withdrawn requests do not count as open anywhere: not in the admin open-requests list, the side-button badge, the legacy modal, or `has_requested_to_join`. [Confirmed, D5]
- **R12** After withdrawing, the requester can send a new request. The old withdrawn request is kept; the new request is a separate request, so old links keep showing "withdrawn". At most one **open** request per user and Project. [Confirmed, D1]
- **R13** A rejected request still blocks re-requesting, unchanged. [Confirmed, D1]
- **R14** Requester gets no notification about their own withdrawal, only the success feedback. [Confirmed, D7]
- **R15** All new texts in EN and DE (button, confirmation, feedback, status label, admin notification). German: "Mitmachanfrage", "zurückziehen", German quotation marks „…". [Confirmed, D4; DE terms from the #2328 spec]

### Should
- **R16** The admin notification text follows the #2328 admin texts (requester name and project name, no project-type word). Exact wording to be settled in the spec. [Assumed]

### Could (not in v1)
- Second entry point: the disabled "Requested" button becomes an action (like event registrations, which can be shown and cancelled from the button). Needs a clear, longer label (e.g. "Edit join request") and a modal, so not in v1. [Confirmed as later, D4]
- Admin list / history of withdrawn requests. [Confirmed as later, D5]

## 7. Success criteria

- A requester can withdraw a pending request and request again, in both languages, without contacting an admin.
- After a withdrawal, no admin has a "wants to join" notification for that request, and every admin has exactly one withdraw notification.
- No withdrawn request shows up as open (list, badge, legacy modal, Join button state).
- No request ends up both withdrawn and approved / declined. The concurrency test for R3 passes.
- Optional adoption signal after release: number of withdrawn requests per month and share of withdrawals followed by a new request. (Optional SQL, once the status exists: count requests by status and month.)

## 8. Constraints and dependencies

- **Feature toggle**: built for `PROJECT_JOIN_REQUEST_CONFIRMATION` = on (team tab list and request dialog exist only then). With the toggle off there is no withdraw UI, but withdrawn requests must still be hidden from the legacy modal and badge (R11). Respond stays under `PROJECT_JOIN_REQUEST_RESPOND_CHAT`.
- **One request row per user and Project today**: `unique_together ("user", "target_project")` and the duplicate check in `MembershipRequestsManager` block R12. They must change so that the rule becomes "at most one open request per user and Project". How is for the tech spec (D1).
- **"Open" must mean status, not timestamps**: `has_requested_to_join` and `ListProjectRequestersView` filter on `approved_at` / `rejected_at`. With a new status they must not keep treating a withdrawn request as open (R11).
- **More than one request per user and Project**: once withdrawn rows and a new pending row can coexist, code that assumes a single row (lookups by user and Project, the #2350 leave clean-up, the #2377 direct-add clean-up, the requester's own-request lookup) must still behave correctly.
- **Direct add (#2377)** deletes all of that person's requests for the Project, including withdrawn ones and their notifications (by cascade). That stays as is.
- **Clean-up commands**: `cleanup_decided_join_request_notifications` (only looks at approved / rejected) and `cleanup_stale_membership_requests` must handle the withdrawn status consistently.
- **Notifications**: a new notification type continues the numbering after #2328 (types 18 to 20 are taken there). The frontend type list is positional and must match. Read behaviour as in #2328 (bell click / dismiss).
- **Dependency on #2328**: this builds on its notification types, payload fields (`membership_request_id`) and click-marks-read handling. #2328 should be merged first.
- **Privacy**: no new personal data. The admin notification shows the requester's name, which admins already see for the request.
- **Entities affected**: `MembershipRequests` (new status), `Notification` (new type). No change to UserProfile, Project, Chat.
- **i18n**: EN and DE for all new texts (R15).

## 9. Scope

### v1
R1 to R15, toggle on, team tab as the only entry point.

### Not in v1
- Re-request after rejection, and the "rejected user sees an enabled Join button that fakes success" bug (separate issue).
- Protection against admin spam from repeated request / withdraw cycles (accepted risk, D1).
- The "Requested" button as a second entry point.
- Admin list or history of withdrawn requests.
- A detail dialog for the requester.
- Emails about a withdrawal, to anyone.
- A system message in the Respond chat, or closing the chat.
- Organisation join requests.
- Withdraw UI with the toggle off.
- A broader clean-up of timestamp-based "open" filters beyond what withdraw needs.

## 10. Assumptions and risks

| # | Item | Type | Validation / mitigation |
|---|---|---|---|
| A1 | Requesters want to withdraw often enough to justify the work | Assumed | After release, count withdrawn requests per month (optional SQL). |
| A2 | Admins understand a withdraw notification without further context | Assumed | Review the wording in the spec. Link opens the request with status "withdrawn". |
| K1 | Repeated request / withdraw cycles spam admins with notifications and emails | Risk, accepted (D1) | Handle case by case if a user misbehaves. |
| K2 | Allowing several rows per user and Project breaks code that assumes one row | Risk | Constraint in section 8; the spec lists every such place and tests it. |
| K3 | Withdraw racing a decision leaves an inconsistent state | Risk | R3: same locking as the decision; test for both orders. |
| K4 | Shipping before #2328 means the notification foundations are missing | Risk | Sequence after #2328. |

## 11. Open questions

None that block the spec. For the spec writer to settle with Harald:
- Exact EN/DE texts (button, confirmation, success and "already decided" feedback, status label, admin notification).
- Where the requester's row sits on the team tab relative to the members list.

## 12. Hand-off notes (needs, not solutions)

- The requester's team tab needs to know the id of **their own open request** (today the frontend only gets the boolean `has_requested_to_join`). The admin-only open-requests endpoint cannot be reused as is.
- Withdraw must be atomic with deleting the type 9 notifications and creating the admin notification, as with a decision. A failed withdraw creates and deletes nothing.
- Approve / reject on a withdrawn request must keep returning the existing "already decided" response (409).
- Request detail endpoint and dialog must know the withdrawn status (status chip, label, no decision buttons). `decided_by` stays empty for a withdrawal.
- The "at most one open request" rule should also hold under concurrency (two quick clicks on Join after a withdraw).
- Respond (`RespondToJoinRequestView`) keeps working on a withdrawn request. The chat's participants are not changed by a withdrawal.
- Docs to update with the implementation: `doc/mosy/flows/project-join-request-flow.md`, `doc/mosy/entities/system-entities.md` (`MembershipRequest` status, `Notification` types), `doc/api-documentation.md`.
- Tests that touch the request / notification paths must not send real emails (patch the email helpers as in the #2328 tests).

## 13. Decisions and rationale

| # | Decision | Reason |
|---|---|---|
| D1 | Re-request after withdraw is allowed. The withdrawn request is kept and a new request is created; rule: at most one open request per user and Project. Rejection still blocks. Admin spam from cycles is accepted, not handled in v1. | Withdrawing should not punish the user; old links must keep showing "withdrawn"; rejection is an admin decision and is a separate topic. |
| D2 | A withdrawn request cannot be approved or declined; Respond (#2311 chat) stays available; no system message in the chat. | "Admins can still respond" in the issue means the chat; keeps the change small. |
| D3 | On withdraw: delete all admins' type 9 notifications; one new in-app notification to all admins linking to `?join_request={id}`, marked read on click / dismiss; no email. | No action is needed from admins, but they should know; consistent with #2080 and #2328. |
| D4 | Requester sees their open request as a row on the team tab with "Withdraw request" (DE "zurückziehen"); short confirmation; Join button active again afterwards; no requester detail dialog; team tab is the only entry point in v1. | Mirrors the admin list; "Withdraw" avoids confusion with dialog "Cancel" buttons; one entry point keeps v1 small. |
| D5 | No admin list or history of withdrawn requests; reachable only via old links. | No demand yet; can be added later. |
| D6 | No special race UX; backend allows withdraw only while pending, first action wins, same locking as the decision; only the requester can withdraw. | Once decided, the requester no longer sees the row; the backend must still be consistent for a multi-user application. |
| D7 | No notification to the requester about their own withdrawal, only success feedback. | They just did it themselves. |
| D8 | Built for toggle `PROJECT_JOIN_REQUEST_CONFIRMATION` on; with it off, no withdraw UI but withdrawn requests are hidden from legacy views. | The team tab list and request dialog exist only with the toggle on. |

## 14. Draft GitHub issue (replaces the "Describe the solution" / TBD part of #2424)

**Title**: Project join requests: withdraw a join request

**Summary**
A user who has sent a join request to a project can't take it back. Let the requester withdraw a pending request from the project's team tab. Admins are informed in-app, and the user can request again later. Built for feature toggle `PROJECT_JOIN_REQUEST_CONFIRMATION` = on. Builds on #2328.

**Solution**
- On the team tab the requester sees their own open request as a row, like the admins' open-requests list. Instead of "details" there is a **"Withdraw request"** button (DE: "Anfrage zurückziehen").
- A short confirmation step, then success feedback. The row disappears and the Join button is active again.
- The request is kept with the status **withdrawn** and can no longer be approved or declined. Admins can still use **Respond** (chat). No message is added to the chat.
- All admins' "wants to join" notifications for that request are removed. All admins get one in-app notification ("{user} withdrew their request to join {name}") linking to the request. It is marked read when clicked or dismissed. No email.
- Old emails and notifications open the request and show "withdrawn".
- The user can send a new request after withdrawing. That creates a new request; the withdrawn one stays. A rejected request still blocks a new request (unchanged).

**Acceptance criteria**
- [ ] A requester with a pending request sees it on the team tab with a "Withdraw request" button. Nobody else sees that button.
- [ ] Withdrawing asks for confirmation; after confirming, the request is withdrawn, success feedback is shown, and the Join button is active again.
- [ ] Only pending requests can be withdrawn, and only by the requester. If an admin decides at the same moment, only one action succeeds and nothing is left half-done.
- [ ] A withdrawn request cannot be approved or declined (the existing "already decided" response). Respond still works.
- [ ] After a withdrawal, no admin has a "wants to join" notification for that request, and every current admin has exactly one withdraw notification linking to the request. No emails are sent.
- [ ] Opening a withdrawn request shows the status "withdrawn" and no Approve / Decline buttons.
- [ ] Withdrawn requests don't appear in the open-requests list, the badge, or the legacy requesters modal, and don't count as "requested" for the Join button.
- [ ] After withdrawing, the user can request again. Old links still show the old request as withdrawn. There is never more than one open request per user and project.
- [ ] A rejected request still blocks a new request.
- [ ] All new texts exist in English and German.
- [ ] With the toggle off there is no withdraw button, and nothing else changes.

**Not in this issue**: re-request after rejection and the rejected-user Join button bug (separate issue), spam protection for request / withdraw cycles, the "Requested" button as an entry point, an admin history of withdrawn requests, emails, chat messages, organisation join requests.

Brief: `doc/requirements/project-join-request-cancel.md`

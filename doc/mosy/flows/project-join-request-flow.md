# Project Join Request Flow

Feature toggle: `PROJECT_JOIN_REQUEST_CONFIRMATION` (spec `doc/spec/20261012_1000_project_join_request_confirmation_and_message.md`).

## Toggle on (logged-in user)

1. User opens a project page and clicks **Join** (`JoinButton`).
2. `JoinRequestDialog` opens with an explanation, an optional message field (max 500 characters, counter `n / 500`), a close icon in the title and one **Send join request** button (same layout as the event registration modal).
3. Close icon / Escape / backdrop click closes the dialog; nothing is sent and the draft is discarded.
4. **Send join request** trims the message and strips HTML tags, then calls `POST /api/projects/<url_slug>/request_membership/<user_slug>/`. The button and the close icon are disabled while the request is in flight.
5. Success: dialog closes, success feedback is shown, the button switches to "Requested", and the requester row ("Your join request") appears on the team tab (from the returned `requestId`, no reload).
6. "Request already exists to join project": same as success (feedback, button switches to "Requested", dialog closes); no requester row until the next page load, since the id is unknown.
7. Any other error: error feedback is shown and the dialog stays open so the user can retry.

The backend always (independent of the toggle) treats `message` as optional, rejects messages containing HTML and messages longer than 500 characters with `400`.

**Statuses**: pending → approved / rejected (admin) or withdrawn (requester). "Open" means pending everywhere (`has_requested_to_join`, the admin list, the side-button badge, the legacy modal). At most one non-withdrawn request per user and project (database constraint); a new request is possible only after a withdrawal (or after leaving, which deletes the approved request). Rejected and approved requests block.

## Toggle off, or logged-out user

Clicking **Join** sends the request immediately with an empty message (no default text any more; spec `20261126_1000_issue_2308_join_request_message_in_admin_email.md`). Otherwise unchanged legacy behaviour.

## Notification of project admins (independent of the toggle)

After a join request is created, the backend notifies every project admin in-app and by email (spec `20261126_1000_issue_2308_join_request_message_in_admin_email.md`). The email contains the requester's message only when one was written (optional plain text; no message block when empty). The EN/DE Mailjet templates are maintained by hand in Mailjet (not in the repo) and must show the message block conditionally. The in-app notification text does not include the message.

With the `PROJECT_JOIN_REQUEST_CONFIRMATION` toggle on, the email and the in-app notification link to the request itself (`?join_request=<id>`, plus `&hub=`); with it off, to `?show_join_requests=true` (spec `20261209_1345_issue_2328_notify_join_request_outcome.md`). The email reads the toggle in the backend (`FEATURE_TOGGLE_ENVIRONMENT`, cached 5 minutes), the notification in the frontend.

## Decision notifies the requester and the other admins (spec `20261209_1345_issue_2328_notify_join_request_outcome.md`)

In the same transaction as the decision (in-app only, no emails):
- The request is locked and checked again; if another admin decided it in the meantime the call returns 409 and nobody is notified.
- Requester: type 10 "accepted" (link: team tab) or type 18 "declined" (link: project page). The text names the project type (project, idea, event). The requester is not told who decided.
- Every other admin (Super Admin or Administrator, not the decider, not the requester): type 19 "accepted" or type 20 "declined", one shared `Notification`. The text names the deciding admin (`decided_by`; fallback text when empty) and links to `?join_request=<id>`.

**Marked read**: these notifications stay unread until the user clicks or dismisses them in the bell; visiting the project page or team tab does not mark them read. With the toggle on, a "wants to join" notification is marked read by a bell click or when the admin opens that request's dialog, not by the side button or `?show_join_requests=true`. With the toggle off, those keep marking it read as before.

## Requester withdraws a request (toggle on; spec `20261210_0926_issue_2424_withdraw_join_request.md`)

1. A requester with a pending request sees a "Your join request" row on the team tab (`OwnJoinRequest`, same place as the admins' open-requests list: below the Join button, above the members) with their avatar, name and **Withdraw request**. The id comes from `open_join_request_id` in `my_interactions` (SSR) or from the `requestId` of a request just sent. No detail dialog opens from this row.
2. A confirmation asks "Withdraw your request?" with one **Withdraw** button and a close icon (like the event registration modal). Closing changes nothing; after an error other than 409 the dialog stays open for a retry.
3. **Withdraw** calls `POST /api/projects/<url_slug>/request_membership/<request_id>/withdraw/`. Backend checks: request in this project (else 404), caller is the requester (else 403, admins too), then under the same row lock as approve / reject: still pending (else 409). First action wins: a withdraw after a decision, or a decision after a withdraw, gets 409 and changes nothing.
4. In the same transaction: status withdrawn, `withdrawn_at` set (`decided_by` empty), every admin's type 9 notification for the request is deleted, every project admin (not the requester) gets one in-app type 21 notification linking to `?join_request=<id>` (plus `&hub=`). Marked read only by a bell click or dismiss, not by opening the dialog. No email; the requester gets only success feedback, no notification.
5. Success: feedback, the row disappears and the Join button is active again. 409: "already decided" feedback, the row disappears, the Join button is active again and the team is reloaded (the request may have been approved). Other errors: error feedback, the row stays.

The withdrawn request stays and is reachable only through old links: the dialog shows "Withdrawn on {date}" (neutral chip), no Approve / Decline, no decider; admins keep **Respond** when `PROJECT_JOIN_REQUEST_RESPOND_CHAT` is on. The requester can send a new request later, which creates a new row.

With the toggle off there is no requester row; withdrawn requests are hidden from the legacy modal and badge anyway.

## Decision clears admin notifications (spec `20261201_1000_issue_2080_clear_join_request_notifications_after_decision.md`)

When an admin approves or rejects a join request, the "wants to join your project" notification is deleted for every admin of the project (read or unread, including the deciding admin), in the same transaction as the decision. The outcome notifications (types 10, 18, 19, 20) are unaffected. Deploy note: run `cleanup_decided_join_request_notifications --dry-run`, then without the flag, once after release to remove existing stale notifications.

## Request clean-up (independent of the toggle; spec `20261130_1328_issue_2377_clear_join_requests_on_manual_add.md`)

- **Direct add by an admin**: when an admin adds a person to the team directly (Manage members: add as member, which also reactivates a former member, or add as new Super Admin), all join requests of that person for that project are deleted, whatever their status (including withdrawn ones), together with their notifications. Membership change and deletion happen together per person.
- **Membership ends** (leave or removal by an admin): only an approved request is deleted, so the person can request to join again; rejected and withdrawn requests are kept (#2350).
- **One-off repair**: the management command `cleanup_stale_membership_requests` deletes approved requests of people who are no longer active members, and pending, rejected or withdrawn requests of people who are active members; withdrawn requests of non-members are kept. `cleanup_decided_join_request_notifications` deletes type 9 notifications of every non-pending request (approved, rejected, withdrawn). Run with `--dry-run` first.
- **Manage members save**: the page redirects to the project only after all its calls have finished, so the team tab loads the saved members and open requests; if any call fails, the generic "not all your updates have worked" message is shown.

## Viewing a join request (toggle on; spec `20261109_1000_issue_2310_show_join_request_dialog.md`)

**Admin**
1. On the project **team** tab an "Open join requests" list (`OpenJoinRequestsList`) shows open requests, newest first (avatar, name, date, message preview).
2. Clicking a row opens `JoinRequestDetailDialog` without changing the URL. Closing it removes a `?join_request=<id>` that a link put there (`replaceUrlKeepingRouterState`, no route change), so a reload doesn't reopen it. Neither step reloads or re-renders the page.
3. The dialog loads `GET /api/projects/<url_slug>/join_requests/<id>/` and shows profile, request date, status chip (pending, approved, declined, withdrawn), message and, for decided requests, who decided.
4. For a pending request **Approve** / **Decline** call the existing `request_membership/<approve|reject>/<id>/` endpoint; the dialog reloads with the new status, the list and the side-button badge refresh, and after an approval the team members are reloaded.

**Requester**: sees their own pending request as a row on the team tab (see "Requester withdraws a request"). A link with `?join_request=<id>#team` shows their own request (status incl. withdrawn, message) read-only, without actions and without the deciding admin.

**Deep link**: `<project>?join_request=<id>#team` opens the dialog after mount, also for decided requests. Logged out: login prompt with redirect back; unknown id: "not found"; no access: "no permission".

**Legacy entry points**: with the toggle on, `?show_join_requests=true` (join request emails and notifications) and the admin's "show requests" side button switch to the team tab instead of opening the legacy `ProjectRequestersDialog`. New join request emails and notifications link to the request's own dialog instead (see above); `?show_join_requests=true` remains for older links.

With the toggle off the list and the `join_request` param are ignored, and `show_join_requests` and the side button open the legacy requesters modal as before.

## Admin responds to a request (issue #2311, backend ready; UI pending #2310)

1. An admin clicks **Respond** on a join request → `POST /api/projects/<url_slug>/request_membership/<request_id>/respond/`.
2. First call creates a group chat (requester + all project admins) and seeds it with the requester's message (if there is none, the first message sent in the chat carries the join request reference); later calls (by any admin) return the same chat and add the caller as participant.
3. The admin lands in that chat; the requests list returns `response_chat_uuid` so the UI can show a "Conversation started" indicator.

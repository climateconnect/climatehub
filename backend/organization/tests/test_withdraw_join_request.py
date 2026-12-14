"""
Tests for withdrawing a project join request (issue #2424).

The requester can withdraw their own pending request. It gets status WITHDRAWN,
the admins' "wants to join" (type 9) notifications are deleted and every admin
gets one type 21 notification. Withdrawn requests never count as open and don't
block a new request; pending, approved and rejected ones still do.

The "wants to join" email is patched in the base class, so no email is sent.
"""

import json
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.urls import resolve, reverse
from rest_framework import status

from climateconnect_api.models import Language, UserProfile
from climateconnect_api.models.notification import (
    EmailNotification,
    Notification,
    UserNotification,
)
from climateconnect_api.serializers.notification import NotificationSerializer
from organization.models import Organization, ProjectMember
from organization.models.members import MembershipRequests
from organization.tests.test_rejoin_project_team import DecisionBase
from organization.utility import MembershipTarget, RequestStatus
from organization.utility.requests import (
    MembershipRequestsManager,
    remove_approved_membership_request,
    remove_membership_requests,
)
from organization.views import project_views


class WithdrawBase(DecisionBase):
    def setUp(self):
        super().setUp()
        self.stranger = User.objects.create_user(username="stranger", password="pw")
        UserProfile.objects.create(
            user=self.stranger,
            url_slug="stranger",
            name="stranger",
            language=Language.objects.get(language_code="en"),
        )

    def _withdraw(self, user=None, request_id=None, url_slug="rejoin"):
        self.client.force_authenticate(user or self.user)
        return self.client.post(
            reverse(
                "organization:withdraw-join-request",
                kwargs={"url_slug": url_slug, "request_id": request_id or self.req.id},
            )
        )

    def _my_interactions(self):
        self.client.force_authenticate(self.user)
        return self.client.get(
            reverse("organization:am-i-following-view", kwargs={"url_slug": "rejoin"})
        )

    def _withdrawn_notifications(self):
        return UserNotification.objects.filter(
            notification__notification_type=(
                Notification.PROJECT_JOIN_REQUEST_WITHDRAWN_ADMINS
            )
        )

    def _assert_unchanged(self):
        self.req.refresh_from_db()
        self.assertEqual(self.req.request_status, RequestStatus.PENDING.value)
        self.assertIsNone(self.req.withdrawn_at)
        self.assertEqual(self._count(), 2)
        self.assertFalse(self._withdrawn_notifications().exists())


class TestWithdrawSuccess(WithdrawBase):
    def test_withdraw(self):
        res = self._withdraw()
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.req.refresh_from_db()
        self.assertEqual(self.req.request_status, RequestStatus.WITHDRAWN.value)
        self.assertIsNotNone(self.req.withdrawn_at)
        self.assertIsNone(self.req.decided_by)
        self.assertIsNone(self.req.approved_at)
        self.assertIsNone(self.req.rejected_at)

    def test_wants_to_join_removed_and_admins_notified(self):
        self._withdraw()
        self.assertEqual(self._count(), 0)
        self.assertEqual(
            set(self._withdrawn_notifications().values_list("user_id", flat=True)),
            {self.admin.id, self.admin2.id},
        )
        # one shared notification, linked to the request
        notification = Notification.objects.get(
            notification_type=Notification.PROJECT_JOIN_REQUEST_WITHDRAWN_ADMINS
        )
        self.assertEqual(notification.membership_request_id, self.req.id)

    def test_requester_not_notified_and_no_email(self):
        with mock.patch(
            "organization.utility.notification.send_join_project_request_email"
        ) as join_email:
            self._withdraw()
        join_email.assert_not_called()
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(
            EmailNotification.objects.filter(
                notification__notification_type=(
                    Notification.PROJECT_JOIN_REQUEST_WITHDRAWN_ADMINS
                )
            ).exists()
        )
        self.assertFalse(UserNotification.objects.filter(user=self.user).exists())

    def test_requester_listed_as_admin_excluded(self):
        # Safeguard: the requester never gets type 21, even if listed as an admin.
        with mock.patch(
            "organization.utility.notification.get_project_admin_creators",
            return_value=[self.admin, self.user],
        ):
            self._withdraw()
        self.assertEqual(
            set(self._withdrawn_notifications().values_list("user_id", flat=True)),
            {self.admin.id},
        )

    def test_type_21_payload(self):
        self._withdraw()
        notification = Notification.objects.get(
            notification_type=Notification.PROJECT_JOIN_REQUEST_WITHDRAWN_ADMINS
        )
        data = NotificationSerializer(notification).data
        self.assertEqual(data["membership_request_id"], self.req.id)
        self.assertEqual(data["project"]["url_slug"], "rejoin")
        self.assertIsNone(data["membership_request_decided_by_name"])

    def test_message_and_response_chat_kept(self):
        self.client.force_authenticate(self.admin)
        self.client.post(
            reverse(
                "organization:respond-to-join-request",
                kwargs={"url_slug": "rejoin", "request_id": self.req.id},
            )
        )
        MembershipRequests.objects.filter(id=self.req.id).update(message="hi there")
        self.req.refresh_from_db()
        chat_id, requested_at = self.req.response_chat_id, self.req.requested_at
        self.assertIsNotNone(chat_id)

        self._withdraw()
        self.req.refresh_from_db()
        self.assertEqual(self.req.message, "hi there")
        self.assertEqual(self.req.requested_at, requested_at)
        self.assertEqual(self.req.response_chat_id, chat_id)


class TestWithdrawRefused(WithdrawBase):
    def test_admin_cannot_withdraw(self):
        res = self._withdraw(user=self.admin)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self._assert_unchanged()

    def test_other_user_cannot_withdraw(self):
        res = self._withdraw(user=self.stranger)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self._assert_unchanged()

    def test_other_user_gets_403_not_409_on_decided_request(self):
        MembershipRequests.objects.filter(id=self.req.id).update(
            request_status=RequestStatus.REJECTED.value
        )
        res = self._withdraw(user=self.stranger)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_anonymous(self):
        self.client.force_authenticate(None)
        res = self.client.post(
            reverse(
                "organization:withdraw-join-request",
                kwargs={"url_slug": "rejoin", "request_id": self.req.id},
            )
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self._assert_unchanged()

    def test_unknown_request(self):
        res = self._withdraw(request_id=999999)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
        self._assert_unchanged()

    def test_wrong_project(self):
        from organization.models import Project

        Project.objects.create(name="Other", url_slug="other-wd")
        res = self._withdraw(url_slug="other-wd")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
        self._assert_unchanged()

    def test_organization_request_not_found(self):
        organization = Organization.objects.create(name="Org", url_slug="org-wd")
        org_request = MembershipRequests.objects.create(
            user=self.user,
            target_membership_type=MembershipTarget.ORGANIZATION.value,
            target_organization=organization,
            availability=self.availability,
            requested_at=self.req.requested_at,
        )
        res = self._withdraw(request_id=org_request.id)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_not_pending_409(self):
        for status_ in (
            RequestStatus.APPROVED,
            RequestStatus.REJECTED,
            RequestStatus.WITHDRAWN,
        ):
            with self.subTest(status=status_.name):
                MembershipRequests.objects.filter(id=self.req.id).update(
                    request_status=status_.value
                )
                res = self._withdraw()
                self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
                self.assertEqual(
                    res.data, {"message": "Request has already been decided"}
                )
                self.req.refresh_from_db()
                self.assertEqual(self.req.request_status, status_.value)
                self.assertIsNone(self.req.withdrawn_at)
                self.assertEqual(self._count(), 2)
                self.assertFalse(self._withdrawn_notifications().exists())

    def test_deleted_in_the_meantime_404(self):
        # e.g. an admin added the user directly before the lock was taken
        real_filter = MembershipRequests.objects.filter

        def filter_then_delete(*args, **kwargs):
            result = real_filter(*args, **kwargs).first()
            real_filter(id=self.req.id).delete()
            return mock.Mock(first=mock.Mock(return_value=result))

        with mock.patch.object(
            project_views.MembershipRequests.objects,
            "filter",
            side_effect=filter_then_delete,
        ):
            res = self._withdraw()
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_failure_rolls_back(self):
        with mock.patch(
            "organization.views.project_views."
            "create_project_join_request_withdrawn_admin_notification",
            side_effect=RuntimeError("boom"),
        ):
            res = self._withdraw()
        self.assertEqual(res.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self._assert_unchanged()


class TestFirstActionWins(WithdrawBase):
    def test_withdraw_after_decision(self):
        for action in ("approve", "reject"):
            with self.subTest(action=action):
                req = self._fresh_request()
                self.assertEqual(self._decide(action, req.id).status_code, 200)
                res = self._withdraw(request_id=req.id)
                self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
                self.assertFalse(self._withdrawn_notifications().exists())

    def test_decision_after_withdraw(self):
        for action in ("approve", "reject"):
            with self.subTest(action=action):
                req = self._fresh_request()
                self.assertEqual(self._withdraw(request_id=req.id).status_code, 200)
                before = UserNotification.objects.count()
                self.assertEqual(self._decide(action, req.id).status_code, 409)
                req.refresh_from_db()
                self.assertEqual(req.request_status, RequestStatus.WITHDRAWN.value)
                self.assertIsNone(req.decided_by)
                self.assertEqual(UserNotification.objects.count(), before)
                self.assertFalse(
                    ProjectMember.objects.filter(
                        user=self.user, project=self.project
                    ).exists()
                )

    def _fresh_request(self):
        MembershipRequests.objects.filter(user=self.user).delete()
        ProjectMember.objects.filter(user=self.user).delete()
        UserNotification.objects.all().delete()
        return self._create_request(RequestStatus.PENDING)


class TestRespondOnWithdrawn(WithdrawBase):
    def test_respond_works_and_keeps_status(self):
        self._withdraw()
        self.client.force_authenticate(self.admin)
        res = self.client.post(
            reverse(
                "organization:respond-to-join-request",
                kwargs={"url_slug": "rejoin", "request_id": self.req.id},
            )
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.req.refresh_from_db()
        self.assertEqual(self.req.request_status, RequestStatus.WITHDRAWN.value)
        self.assertIsNotNone(self.req.response_chat)


class TestWithdrawnIsNotOpen(WithdrawBase):
    def test_my_interactions_and_requesters_exclude_withdrawn(self):
        self.assertEqual(
            self._my_interactions().data["open_join_request_id"], self.req.id
        )
        self._withdraw()
        data = self._my_interactions().data
        self.assertFalse(data["has_requested_to_join"])
        self.assertIsNone(data["open_join_request_id"])

        self.client.force_authenticate(self.admin)
        res = self.client.get(
            reverse("organization:list-requesters-view", kwargs={"url_slug": "rejoin"})
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["results"] if "results" in res.data else res.data, [])

    def test_detail_shows_withdrawn(self):
        self._withdraw()
        self.req.refresh_from_db()
        for user, sees_decided_by in ((self.admin, True), (self.user, False)):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                res = self.client.get(
                    reverse(
                        "organization:join-request-detail",
                        kwargs={"url_slug": "rejoin", "request_id": self.req.id},
                    )
                )
                self.assertEqual(res.status_code, status.HTTP_200_OK)
                self.assertEqual(res.data["request_status"], "withdrawn")
                self.assertIsNotNone(res.data["decided_at"])
                if sees_decided_by:
                    self.assertIsNone(res.data["decided_by"])
                else:
                    self.assertNotIn("decided_by", res.data)


class TestReRequest(WithdrawBase):
    def test_re_request_after_withdraw_creates_second_row(self):
        self._withdraw()
        res = self._request_join()
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(MembershipRequests.objects.filter(user=self.user).count(), 2)
        self.req.refresh_from_db()
        self.assertEqual(self.req.request_status, RequestStatus.WITHDRAWN.value)
        new_id = res.data["requestId"]
        self.assertNotEqual(new_id, self.req.id)
        self.assertEqual(self._my_interactions().data["open_join_request_id"], new_id)
        # admins get the normal "wants to join" notification again
        self.assertEqual(
            UserNotification.objects.filter(
                notification__notification_type=Notification.JOIN_PROJECT_REQUEST,
                notification__membership_request_id=new_id,
            ).count(),
            2,
        )

    def test_many_withdrawn_rows_allowed(self):
        for _ in range(3):
            self.assertEqual(self._withdraw().status_code, 200)
            res = self._request_join()
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.req = MembershipRequests.objects.get(id=res.data["requestId"])
        self.assertEqual(
            MembershipRequests.objects.filter(
                user=self.user, request_status=RequestStatus.WITHDRAWN.value
            ).count(),
            3,
        )

    def test_rejected_and_approved_still_block(self):
        for status_ in (RequestStatus.REJECTED, RequestStatus.APPROVED):
            with self.subTest(status=status_.name):
                MembershipRequests.objects.filter(id=self.req.id).update(
                    request_status=status_.value
                )
                res = self._request_join()
                self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(
                    MembershipRequests.objects.filter(user=self.user).count(), 1
                )

    def test_concurrent_create_yields_one_open_request(self):
        # Both requests pass the application check; the partial unique index lets
        # only one insert through and the other answers "already exists".
        self._withdraw()

        def created_meanwhile(**kwargs):
            manager = MembershipRequestsManager(**kwargs)
            self._create_request(RequestStatus.PENDING)
            return manager

        with mock.patch(
            "organization.views.project_views.MembershipRequestsManager",
            side_effect=created_meanwhile,
        ):
            res = self._request_join()
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            MembershipRequests.objects.filter(
                user=self.user, request_status=RequestStatus.PENDING.value
            ).count(),
            1,
        )


class TestConstraint(WithdrawBase):
    def test_second_non_withdrawn_row_rejected(self):
        for status_ in (
            RequestStatus.PENDING,
            RequestStatus.APPROVED,
            RequestStatus.REJECTED,
        ):
            with self.subTest(status=status_.name):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    self._create_request(status_)

    def test_withdrawn_rows_coexist(self):
        self._create_request(RequestStatus.WITHDRAWN)
        self._create_request(RequestStatus.WITHDRAWN)
        self.assertEqual(MembershipRequests.objects.filter(user=self.user).count(), 3)

    def test_organization_requests_unaffected(self):
        organization = Organization.objects.create(name="Org", url_slug="org-c")
        for _ in range(2):
            MembershipRequests.objects.create(
                user=self.user,
                target_membership_type=MembershipTarget.ORGANIZATION.value,
                target_organization=organization,
                availability=self.availability,
                requested_at=self.req.requested_at,
            )
        self.assertEqual(
            MembershipRequests.objects.filter(target_organization=organization).count(),
            2,
        )


class TestRoutes(WithdrawBase):
    def test_routes_resolve(self):
        cases = {
            "/api/projects/rejoin/request_membership/5/withdraw/": (
                project_views.WithdrawJoinRequestView
            ),
            "/api/projects/rejoin/request_membership/approve/5/": (
                project_views.ManageJoinProjectView
            ),
            "/api/projects/rejoin/request_membership/reject/5/": (
                project_views.ManageJoinProjectView
            ),
            "/api/projects/rejoin/request_membership/5/respond/": (
                project_views.RespondToJoinRequestView
            ),
            "/api/projects/rejoin/request_membership/joiner/": (
                project_views.RequestJoinProject
            ),
        }
        for path, view in cases.items():
            with self.subTest(path=path):
                self.assertIs(resolve(path).func.view_class, view)
        self.assertEqual(
            reverse(
                "organization:withdraw-join-request",
                kwargs={"url_slug": "rejoin", "request_id": 5},
            ),
            "/api/projects/rejoin/request_membership/5/withdraw/",
        )


class TestCleanupWithSeveralRows(WithdrawBase):
    def _withdrawn(self):
        return self._create_request(RequestStatus.WITHDRAWN)

    def test_direct_add_deletes_withdrawn_rows(self):
        self._withdraw()
        withdrawn = self.req
        self.req = self._create_request(RequestStatus.PENDING)
        self.assertEqual(remove_membership_requests(self.user, self.project), 2)
        self.assertFalse(MembershipRequests.objects.filter(user=self.user).exists())
        # type 21 goes with the request by cascade
        self.assertFalse(
            Notification.objects.filter(membership_request_id=withdrawn.id).exists()
        )

    def test_leave_keeps_withdrawn_row(self):
        MembershipRequests.objects.filter(id=self.req.id).update(
            request_status=RequestStatus.WITHDRAWN.value
        )
        approved = self._create_request(RequestStatus.APPROVED)
        self.assertEqual(remove_approved_membership_request(self.user, self.project), 1)
        remaining = list(
            MembershipRequests.objects.filter(user=self.user).values_list(
                "id", flat=True
            )
        )
        self.assertEqual(remaining, [self.req.id])
        self.assertNotIn(approved.id, remaining)
        # and the person can request again
        self.assertEqual(self._request_join().status_code, status.HTTP_200_OK)

    def test_decided_notifications_command_covers_withdrawn(self):
        MembershipRequests.objects.filter(id=self.req.id).update(
            request_status=RequestStatus.WITHDRAWN.value
        )
        call_command("cleanup_decided_join_request_notifications", stdout=StringIO())
        self.assertEqual(self._count(), 0)

    def test_decided_notifications_command_keeps_pending(self):
        call_command("cleanup_decided_join_request_notifications", stdout=StringIO())
        self.assertEqual(self._count(), 2)

    def test_stale_command_deletes_withdrawn_of_active_member(self):
        MembershipRequests.objects.filter(id=self.req.id).update(
            request_status=RequestStatus.WITHDRAWN.value
        )
        second = self._withdrawn()
        ProjectMember.objects.create(
            user=self.user, project=self.project, role=self.member_role
        )
        out = StringIO()
        call_command("cleanup_stale_membership_requests", "--dry-run", stdout=out)
        self.assertIn(f"request_id={self.req.id} status=WITHDRAWN", out.getvalue())
        self.assertIn(f"request_id={second.id} status=WITHDRAWN", out.getvalue())
        self.assertNotIn("approved request without active membership", out.getvalue())
        self.assertIn("2 stale request(s) found.", out.getvalue())

        call_command("cleanup_stale_membership_requests", stdout=StringIO())
        self.assertFalse(MembershipRequests.objects.filter(user=self.user).exists())

    def test_stale_command_keeps_withdrawn_of_non_member(self):
        MembershipRequests.objects.filter(id=self.req.id).update(
            request_status=RequestStatus.WITHDRAWN.value
        )
        self._withdrawn()
        call_command("cleanup_stale_membership_requests", stdout=StringIO())
        self.assertEqual(MembershipRequests.objects.filter(user=self.user).count(), 2)


class TestPrivacy(WithdrawBase):
    """AC-17: the requester never learns who decided."""

    def setUp(self):
        super().setUp()
        User.objects.filter(id=self.admin.id).update(
            first_name="Ada", last_name="Decider"
        )
        self.admin_profile_id = self.admin.user_profile.id

    def _assert_no_decider(self, data):
        """No name, slug or profile id of the deciding admin anywhere in data."""
        text = json.dumps(data)
        self.assertNotIn("decided_by", text)
        self.assertNotIn("Decider", text)

        def walk(value):
            if isinstance(value, dict):
                if "url_slug" in value:
                    self.assertNotEqual(value["url_slug"], "admin")
                    self.assertNotEqual(value.get("id"), self.admin_profile_id)
                for item in value.values():
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk(data)

    def _set(self, status_, decided=True):
        MembershipRequests.objects.filter(id=self.req.id).update(
            request_status=status_.value,
            decided_by=self.admin if decided else None,
        )

    def test_my_interactions(self):
        # (a) pending
        data = self._my_interactions().data
        self.assertEqual(data["open_join_request_id"], self.req.id)
        self.assertTrue(data["has_requested_to_join"])
        self.assertNotIn("decided_by", data)
        # (b) rejected, (c) approved, (e) withdrawn only
        for status_ in (
            RequestStatus.REJECTED,
            RequestStatus.APPROVED,
            RequestStatus.WITHDRAWN,
        ):
            with self.subTest(status=status_.name):
                self._set(status_, decided=status_ != RequestStatus.WITHDRAWN)
                data = self._my_interactions().data
                self.assertIsNone(data["open_join_request_id"])
                self.assertFalse(data["has_requested_to_join"])
                self._assert_no_decider(data)

    def test_my_interactions_withdrawn_plus_pending(self):
        # (d)
        self._set(RequestStatus.WITHDRAWN, decided=False)
        pending = self._create_request(RequestStatus.PENDING)
        data = self._my_interactions().data
        self.assertEqual(data["open_join_request_id"], pending.id)

    def test_withdraw_409_does_not_reveal_decider(self):
        self._set(RequestStatus.REJECTED)
        res = self._withdraw()
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        # the body is a fixed message, so it may not carry any admin id at all
        self.assertEqual(res.json(), {"message": "Request has already been decided"})
        self._assert_no_decider(res.json())

    def test_detail_as_requester_has_no_decided_by(self):
        for status_ in (RequestStatus.REJECTED, RequestStatus.WITHDRAWN):
            with self.subTest(status=status_.name):
                self._set(status_, decided=status_ == RequestStatus.REJECTED)
                self.client.force_authenticate(self.user)
                res = self.client.get(
                    reverse(
                        "organization:join-request-detail",
                        kwargs={"url_slug": "rejoin", "request_id": self.req.id},
                    )
                )
                self.assertEqual(res.status_code, status.HTTP_200_OK)
                self.assertNotIn("decided_by", res.data)
                self._assert_no_decider(res.json())

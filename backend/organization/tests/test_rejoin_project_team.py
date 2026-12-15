from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from climateconnect_api.models import Availability, Language, Role, UserProfile
from climateconnect_api.models.notification import (
    EmailNotification,
    Notification,
    UserNotification,
)
from organization.models import Project, ProjectMember
from organization.models.members import MembershipRequests
from organization.utility import MembershipTarget, RequestStatus
from organization.utility.requests import (
    MembershipRequestsManager,
    remove_approved_membership_request,
    remove_membership_requests,
)


class RejoinProjectTeamBase(APITestCase):
    def setUp(self):
        self.availability = Availability.objects.create(name="1-3 h", key="1-3-h")
        self.admin_role = Role.objects.create(
            name="Administrator", role_type=Role.ALL_TYPE
        )
        self.member_role, _ = Role.objects.get_or_create(
            name="Member", defaults={"role_type": Role.READ_ONLY_TYPE}
        )
        self.project = Project.objects.create(name="Rejoin", url_slug="rejoin")
        self.admin = User.objects.create_user(username="admin", password="pw")
        self.user = User.objects.create_user(username="joiner", password="pw")
        language = Language.objects.get(language_code="en")
        for user, slug in ((self.user, "joiner"), (self.admin, "admin")):
            UserProfile.objects.create(
                user=user, url_slug=slug, name=slug, language=language
            )
        email_patcher = mock.patch(
            "organization.utility.notification.send_join_project_request_email"
        )
        email_patcher.start()
        self.addCleanup(email_patcher.stop)
        ProjectMember.objects.create(
            user=self.admin,
            project=self.project,
            role=self.admin_role,
            availability=self.availability,
        )

    def _create_request(self, status_=RequestStatus.APPROVED, user=None):
        return MembershipRequests.objects.create(
            user=user or self.user,
            target_membership_type=MembershipTarget.PROJECT.value,
            target_project=self.project,
            availability=self.availability,
            requested_at=timezone.now(),
            request_status=status_.value,
        )

    def _join_as_member(self, req=None):
        req = req or self._create_request()
        ProjectMember.objects.create(
            user=self.user,
            project=self.project,
            role=self.member_role,
            availability=self.availability,
        )
        return req

    def _leave(self):
        self.client.force_authenticate(self.user)
        return self.client.post(
            reverse("organization:leave-project", kwargs={"url_slug": "rejoin"})
        )

    def _request_join(self):
        self.client.force_authenticate(self.user)
        return self.client.post(
            reverse(
                "organization:request-join-entity",
                kwargs={"url_slug": "rejoin", "user_slug": "joiner"},
            ),
            {"user_availability": self.availability.id, "message": "hi"},
            format="json",
        )

    def _remove_by_admin(self):
        member = ProjectMember.objects.get(user=self.user, project=self.project)
        self.client.force_authenticate(self.admin)
        return self.client.delete(
            reverse(
                "organization:update-project-member-api",
                kwargs={"url_slug": "rejoin", "pk": member.id},
            )
        )


class TestRejoinAfterEnding(RejoinProjectTeamBase):
    def test_leave_then_rejoin(self):
        self._join_as_member()
        self.assertEqual(self._leave().status_code, status.HTTP_200_OK)
        self.assertFalse(MembershipRequests.objects.exists())
        res = self._request_join()
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            MembershipRequests.objects.get().request_status, RequestStatus.PENDING.value
        )

    def test_admin_removal_then_rejoin(self):
        self._join_as_member()
        self.assertLess(self._remove_by_admin().status_code, 300)
        self.assertFalse(MembershipRequests.objects.exists())
        self.assertEqual(self._request_join().status_code, status.HTTP_200_OK)

    def test_rejected_request_still_blocks(self):
        self._create_request(RequestStatus.REJECTED)
        self.assertEqual(self._request_join().status_code, status.HTTP_400_BAD_REQUEST)

    def test_pending_request_still_blocks(self):
        self._create_request(RequestStatus.PENDING)
        self.assertEqual(self._request_join().status_code, status.HTTP_400_BAD_REQUEST)

    def test_integrity_error_returns_400(self):
        with mock.patch.object(
            MembershipRequestsManager,
            "create_membership_request",
            side_effect=IntegrityError,
        ):
            res = self._request_join()
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_leave_keeps_rejected_request(self):
        self._join_as_member(self._create_request(RequestStatus.REJECTED))
        self._leave()
        self.assertEqual(MembershipRequests.objects.count(), 1)

    def test_cleanup_noop_without_request(self):
        self.assertEqual(remove_approved_membership_request(self.user, self.project), 0)

    def test_notifications_removed_with_request(self):
        req = self._join_as_member()
        notification = Notification.objects.create(
            notification_type=Notification.JOIN_PROJECT_REQUEST,
            membership_request=req,
        )
        UserNotification.objects.create(user=self.admin, notification=notification)
        self._leave()
        self.assertFalse(Notification.objects.filter(id=notification.id).exists())
        self.assertFalse(UserNotification.objects.exists())

    def test_leave_rolls_back_if_cleanup_fails(self):
        self._join_as_member()
        with mock.patch(
            "organization.views.project_views.remove_approved_membership_request",
            side_effect=Exception("boom"),
        ):
            res = self._leave()
        self.assertEqual(res.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertTrue(
            ProjectMember.objects.get(user=self.user, project=self.project).is_active
        )

    def test_admin_removal_rolls_back_if_cleanup_fails(self):
        self._join_as_member()
        with mock.patch(
            "organization.views.project_views.remove_approved_membership_request",
            side_effect=Exception("boom"),
        ):
            # the view has no exception handler, so the test client re-raises
            with self.assertRaisesMessage(Exception, "boom"):
                self._remove_by_admin()
        self.assertTrue(
            ProjectMember.objects.filter(user=self.user, project=self.project).exists()
        )
        self.assertTrue(MembershipRequests.objects.filter(user=self.user).exists())


class TestReactivationOnApproval(RejoinProjectTeamBase):
    def test_approve_reactivates_inactive_member_as_member(self):
        ProjectMember.objects.create(
            user=self.user,
            project=self.project,
            role=self.admin_role,
            availability=None,
            is_active=False,
        )
        req = self._create_request(RequestStatus.PENDING)
        manager = MembershipRequestsManager(
            membership_request_id=req.id,
            project=self.project,
            membership_target=MembershipTarget.PROJECT,
        )
        self.assertFalse(manager.validation_failed)
        manager.approve_request(decided_by=self.admin)
        members = ProjectMember.objects.filter(user=self.user, project=self.project)
        self.assertEqual(members.count(), 1)
        member = members.get()
        self.assertTrue(member.is_active)
        self.assertEqual(member.role, self.member_role)
        self.assertIsNone(member.role_in_project)
        self.assertEqual(member.availability, self.availability)

    def test_active_member_still_fails_validation(self):
        req = self._join_as_member(self._create_request(RequestStatus.PENDING))
        manager = MembershipRequestsManager(
            membership_request_id=req.id,
            project=self.project,
            membership_target=MembershipTarget.PROJECT,
        )
        self.assertTrue(manager.validation_failed)


class TestCleanupCommand(RejoinProjectTeamBase):
    def _run(self, *args):
        call_command("cleanup_stale_membership_requests", *args, stdout=StringIO())

    def test_dry_run_and_apply(self):
        stale = self._create_request()  # approved, no member
        other = User.objects.create_user(username="other", password="pw")
        kept = self._create_request(user=other)
        ProjectMember.objects.create(
            user=other, project=self.project, role=self.member_role
        )
        rejected_user = User.objects.create_user(username="rej", password="pw")
        rejected = self._create_request(RequestStatus.REJECTED, user=rejected_user)

        self._run("--dry-run")
        self.assertEqual(MembershipRequests.objects.count(), 3)

        self._run()
        remaining = set(MembershipRequests.objects.values_list("id", flat=True))
        self.assertEqual(remaining, {kept.id, rejected.id})
        self.assertNotIn(stale.id, remaining)

        self._run()  # idempotent
        self.assertEqual(MembershipRequests.objects.count(), 2)

    def test_open_or_rejected_request_of_active_member(self):
        pending = self._join_as_member(self._create_request(RequestStatus.PENDING))
        rejected_user = User.objects.create_user(username="rej", password="pw")
        rejected = self._create_request(RequestStatus.REJECTED, user=rejected_user)
        ProjectMember.objects.create(
            user=rejected_user, project=self.project, role=self.member_role
        )
        approved_user = User.objects.create_user(username="appr", password="pw")
        approved = self._create_request(user=approved_user)
        ProjectMember.objects.create(
            user=approved_user, project=self.project, role=self.member_role
        )
        outsider = User.objects.create_user(username="out", password="pw")
        open_outsider = self._create_request(RequestStatus.PENDING, user=outsider)
        former = User.objects.create_user(username="former", password="pw")
        stale_approved = self._create_request(user=former)

        out = StringIO()
        call_command("cleanup_stale_membership_requests", "--dry-run", stdout=out)
        self.assertEqual(MembershipRequests.objects.count(), 5)
        self.assertIn(f"request_id={pending.id} status=PENDING", out.getvalue())
        self.assertIn(f"request_id={rejected.id} status=REJECTED", out.getvalue())
        self.assertIn(f"request_id={stale_approved.id} status=APPROVED", out.getvalue())
        self.assertIn("3 stale request(s) found.", out.getvalue())

        self._run()
        remaining = set(MembershipRequests.objects.values_list("id", flat=True))
        self.assertEqual(remaining, {approved.id, open_outsider.id})

    def test_inactive_member_with_open_request_is_kept(self):
        ProjectMember.objects.create(
            user=self.user, project=self.project, role=self.member_role, is_active=False
        )
        req = self._create_request(RequestStatus.PENDING)
        self._run()
        self.assertTrue(MembershipRequests.objects.filter(id=req.id).exists())


class DirectAddBase(RejoinProjectTeamBase):
    def setUp(self):
        super().setUp()
        self.read_write_role, _ = Role.objects.get_or_create(
            name="Read write", defaults={"role_type": Role.READ_WRITE_TYPE}
        )
        self.other_project = Project.objects.create(name="Other", url_slug="other")

    def _create_request_with_notification(self, status_=RequestStatus.PENDING):
        req = self._create_request(status_)
        notification = Notification.objects.create(
            notification_type=Notification.JOIN_PROJECT_REQUEST,
            membership_request=req,
        )
        UserNotification.objects.create(user=self.admin, notification=notification)
        EmailNotification.objects.create(user=self.admin, notification=notification)
        return req, notification

    def _add_directly(self, users=None):
        self.client.force_authenticate(self.admin)
        return self.client.post(
            reverse(
                "organization:add-project-members-api", kwargs={"url_slug": "rejoin"}
            ),
            {
                "team_members": [
                    {
                        "id": user.id,
                        "permission_type_id": self.member_role.id,
                        "role_in_project": "",
                        "availability": self.availability.id,
                    }
                    for user in users or [self.user]
                ]
            },
            format="json",
        )

    def _make_creator(self):
        self.client.force_authenticate(self.admin)
        return self.client.post(
            reverse(
                "organization:change-project-creator-view",
                kwargs={"url_slug": "rejoin"},
            ),
            {"user": self.user.id, "role_in_project": "lead"},
            format="json",
        )

    def _has_requested_to_join(self):
        self.client.force_authenticate(self.user)
        res = self.client.get(
            reverse("organization:am-i-following-view", kwargs={"url_slug": "rejoin"})
        )
        return res.data["has_requested_to_join"]

    def _is_active_member(self):
        return ProjectMember.objects.filter(
            user=self.user, project=self.project, is_active=True
        ).exists()


class TestDirectAddClearsRequests(DirectAddBase):
    def _open_requests_count(self):
        self.client.force_authenticate(self.admin)
        res = self.client.get(
            reverse("organization:list-requesters-view", kwargs={"url_slug": "rejoin"})
        )
        data = res.data
        return len(data["results"] if isinstance(data, dict) else data)

    def test_pending_request_cleared(self):
        req, notification = self._create_request_with_notification()
        self.assertTrue(self._has_requested_to_join())
        self.assertEqual(self._open_requests_count(), 1)
        with self.assertLogs("organization.utility.requests", "INFO") as logs:
            self.assertEqual(self._add_directly().status_code, status.HTTP_201_CREATED)
        self.assertIn(f"Deleting membership request {req.id}", logs.output[0])
        self.assertTrue(self._is_active_member())
        self.assertFalse(MembershipRequests.objects.filter(id=req.id).exists())
        self.assertFalse(Notification.objects.filter(id=notification.id).exists())
        self.assertFalse(UserNotification.objects.exists())
        self.assertFalse(EmailNotification.objects.exists())
        self.assertFalse(self._has_requested_to_join())
        self.assertEqual(self._open_requests_count(), 0)

    def test_rejected_request_cleared_and_rejoin_after_leaving(self):
        self._create_request(RequestStatus.REJECTED)
        self.assertEqual(self._add_directly().status_code, status.HTTP_201_CREATED)
        self.assertFalse(MembershipRequests.objects.exists())
        self.assertEqual(self._leave().status_code, status.HTTP_200_OK)
        self.assertEqual(self._request_join().status_code, status.HTTP_200_OK)

    def test_approved_request_cleared(self):
        self._create_request(RequestStatus.APPROVED)
        self.assertEqual(self._add_directly().status_code, status.HTTP_201_CREATED)
        self.assertFalse(MembershipRequests.objects.exists())

    def test_reactivated_member_request_cleared(self):
        ProjectMember.objects.create(
            user=self.user, project=self.project, role=self.member_role, is_active=False
        )
        self._create_request(RequestStatus.PENDING)
        self.assertEqual(self._add_directly().status_code, status.HTTP_201_CREATED)
        self.assertTrue(self._is_active_member())
        self.assertFalse(MembershipRequests.objects.exists())

    def test_without_request(self):
        self.assertEqual(self._add_directly().status_code, status.HTTP_201_CREATED)
        self.assertTrue(self._is_active_member())
        self.assertFalse(MembershipRequests.objects.exists())

    def test_other_requests_untouched(self):
        other_user = User.objects.create_user(username="other", password="pw")
        other_users_request = self._create_request(
            RequestStatus.PENDING, user=other_user
        )
        other_project_request = MembershipRequests.objects.create(
            user=self.user,
            target_membership_type=MembershipTarget.PROJECT.value,
            target_project=self.other_project,
            availability=self.availability,
            requested_at=timezone.now(),
            request_status=RequestStatus.PENDING.value,
        )
        self._create_request(RequestStatus.PENDING)
        self._add_directly()
        self.assertEqual(
            set(MembershipRequests.objects.values_list("id", flat=True)),
            {other_users_request.id, other_project_request.id},
        )

    def test_add_rolls_back_if_cleanup_fails(self):
        self._create_request(RequestStatus.PENDING)
        with mock.patch(
            "organization.views.project_views.remove_membership_requests",
            side_effect=Exception("boom"),
        ):
            # the view has no exception handler, so the test client re-raises
            with self.assertRaisesMessage(Exception, "boom"):
                self._add_directly()
        self.assertFalse(
            ProjectMember.objects.filter(user=self.user, project=self.project).exists()
        )
        self.assertTrue(MembershipRequests.objects.filter(user=self.user).exists())

    def test_reactivation_rolls_back_if_cleanup_fails(self):
        ProjectMember.objects.create(
            user=self.user, project=self.project, role=self.member_role, is_active=False
        )
        self._create_request(RequestStatus.PENDING)
        with mock.patch(
            "organization.views.project_views.remove_membership_requests",
            side_effect=Exception("boom"),
        ):
            with self.assertRaisesMessage(Exception, "boom"):
                self._add_directly()
        self.assertFalse(self._is_active_member())
        self.assertTrue(MembershipRequests.objects.filter(user=self.user).exists())

    def test_failure_keeps_earlier_people_and_stops(self):
        second = User.objects.create_user(username="second", password="pw")
        third = User.objects.create_user(username="third", password="pw")
        with mock.patch(
            "organization.views.project_views.remove_membership_requests",
            side_effect=[0, Exception("boom")],
        ):
            with self.assertRaisesMessage(Exception, "boom"):
                self._add_directly([self.user, second, third])
        members = ProjectMember.objects.filter(project=self.project)
        self.assertTrue(members.filter(user=self.user).exists())
        self.assertFalse(members.filter(user__in=[second, third]).exists())

    def test_cleanup_noop_without_request(self):
        self.assertEqual(remove_membership_requests(self.user, self.project), 0)


class TestChangeCreatorClearsRequests(DirectAddBase):
    def test_new_creator_request_cleared(self):
        req, notification = self._create_request_with_notification()
        self.assertEqual(self._make_creator().status_code, status.HTTP_200_OK)
        member = ProjectMember.objects.get(user=self.user, project=self.project)
        self.assertEqual(member.role.role_type, Role.ALL_TYPE)
        self.assertFalse(MembershipRequests.objects.filter(id=req.id).exists())
        self.assertFalse(Notification.objects.filter(id=notification.id).exists())
        self.assertFalse(self._has_requested_to_join())

    def test_new_creator_rejected_request_cleared(self):
        self._create_request(RequestStatus.REJECTED)
        self.assertEqual(self._make_creator().status_code, status.HTTP_200_OK)
        self.assertFalse(MembershipRequests.objects.exists())

    def test_change_creator_rolls_back_if_cleanup_fails(self):
        self._create_request(RequestStatus.PENDING)
        with mock.patch(
            "organization.views.project_views.remove_membership_requests",
            side_effect=Exception("boom"),
        ):
            with self.assertRaisesMessage(Exception, "boom"):
                self._make_creator()
        self.assertFalse(
            ProjectMember.objects.filter(user=self.user, project=self.project).exists()
        )
        self.assertTrue(MembershipRequests.objects.filter(user=self.user).exists())


class DecisionBase(RejoinProjectTeamBase):
    def setUp(self):
        super().setUp()
        self.admin2 = User.objects.create_user(username="admin2", password="pw")
        UserProfile.objects.create(
            user=self.admin2,
            url_slug="admin2",
            name="admin2",
            language=Language.objects.get(language_code="en"),
        )
        ProjectMember.objects.create(
            user=self.admin2,
            project=self.project,
            role=self.admin_role,
            availability=self.availability,
        )
        self.req = self._create_request(RequestStatus.PENDING)
        self.notification = Notification.objects.create(
            notification_type=Notification.JOIN_PROJECT_REQUEST,
            membership_request=self.req,
        )
        for admin in (self.admin, self.admin2):
            UserNotification.objects.create(user=admin, notification=self.notification)

    def _decide(self, action, request_id=None):
        self.client.force_authenticate(self.admin)
        return self.client.post(
            reverse(
                "organization:request-membership-action-entity",
                kwargs={
                    "url_slug": "rejoin",
                    "request_action": action,
                    "request_id": request_id or self.req.id,
                },
            )
        )

    def _count(self):
        return UserNotification.objects.filter(
            notification__notification_type=Notification.JOIN_PROJECT_REQUEST
        ).count()


class TestDecisionClearsAdminNotifications(DecisionBase):
    def test_approve_clears_for_all_admins(self):
        self.assertEqual(self._decide("approve").status_code, 200)
        self.assertEqual(self._count(), 0)
        self.assertTrue(
            UserNotification.objects.filter(
                user=self.user,
                notification__notification_type=Notification.PROJECT_JOIN_REQUEST_APPROVED,
            ).exists()
        )

    def test_reject_clears_for_all_admins(self):
        self.assertEqual(self._decide("reject").status_code, 200)
        self.assertEqual(self._count(), 0)
        self.assertTrue(
            UserNotification.objects.filter(
                user=self.user,
                notification__notification_type=Notification.PROJECT_JOIN_REQUEST_REJECTED,
            ).exists()
        )

    def test_read_notification_removed_too(self):
        UserNotification.objects.filter(user=self.admin2).update(read_at=timezone.now())
        self._decide("reject")
        self.assertEqual(self._count(), 0)

    def test_other_notifications_untouched(self):
        other_user = User.objects.create_user(username="o", password="pw")
        other_req = self._create_request(RequestStatus.PENDING, user=other_user)
        other_n = Notification.objects.create(
            notification_type=Notification.JOIN_PROJECT_REQUEST,
            membership_request=other_req,
        )
        UserNotification.objects.create(user=self.admin, notification=other_n)
        unrelated = Notification.objects.create(
            notification_type=Notification.PROJECT_JOIN_REQUEST_APPROVED,
            membership_request=other_req,
        )
        UserNotification.objects.create(user=self.admin, notification=unrelated)
        self._decide("approve")
        self.assertEqual(
            set(
                UserNotification.objects.filter(user=self.admin).values_list(
                    "notification_id", flat=True
                )
            ),
            {other_n.id, unrelated.id},
        )

    def test_already_decided_keeps_notifications(self):
        MembershipRequests.objects.filter(id=self.req.id).update(
            request_status=RequestStatus.APPROVED.value
        )
        self.assertEqual(self._decide("reject").status_code, 409)
        self.assertEqual(self._count(), 2)

    def test_unknown_request_keeps_notifications(self):
        self.assertEqual(self._decide("approve", request_id=99999).status_code, 404)
        self.assertEqual(self._count(), 2)

    def test_rolls_back_if_cleanup_fails(self):
        with mock.patch(
            "organization.views.project_views.clear_project_join_request_notifications",
            side_effect=Exception("boom"),
        ):
            res = self._decide("approve")
        self.assertEqual(res.status_code, 500)
        self.req.refresh_from_db()
        self.assertEqual(self.req.request_status, RequestStatus.PENDING.value)
        self.assertEqual(self._count(), 2)
        self.assertFalse(
            ProjectMember.objects.filter(user=self.user, project=self.project).exists()
        )


class TestCleanupDecidedNotificationsCommand(DecisionBase):
    def _run(self, *args):
        call_command(
            "cleanup_decided_join_request_notifications", *args, stdout=StringIO()
        )

    def test_dry_run_and_apply(self):
        MembershipRequests.objects.filter(id=self.req.id).update(
            request_status=RequestStatus.APPROVED.value
        )
        other_user = User.objects.create_user(username="o", password="pw")
        pending = self._create_request(RequestStatus.PENDING, user=other_user)
        pn = Notification.objects.create(
            notification_type=Notification.JOIN_PROJECT_REQUEST,
            membership_request=pending,
        )
        UserNotification.objects.create(user=self.admin, notification=pn)

        self._run("--dry-run")
        self.assertEqual(self._count(), 3)
        self._run()
        self.assertEqual(self._count(), 1)
        self._run()  # idempotent
        self.assertEqual(self._count(), 1)

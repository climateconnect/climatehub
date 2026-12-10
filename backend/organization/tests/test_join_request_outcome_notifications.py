"""
Tests for the join request outcome notifications (issue #2328).

On approve / reject the requester gets a notification (type 10 / 18) and every
other admin of the project gets one (type 19 / 20). The deciding admin gets
nothing. The #2080 clean-up of the "wants to join" notifications must not touch
the new ones, and a request decided in the meantime must notify nobody.

The "wants to join" email is patched in the base class, so no email is sent.
"""

from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from climateconnect_api.models import Availability, Language, UserProfile
from climateconnect_api.models.notification import Notification, UserNotification
from climateconnect_api.serializers.notification import NotificationSerializer
from organization.models import Project, ProjectMember
from organization.models.members import MembershipRequests
from organization.tests.test_rejoin_project_team import DecisionBase
from organization.utility import MembershipTarget, RequestStatus
from organization.utility.requests import MembershipRequestsManager


class OutcomeBase(DecisionBase):
    def _types_for(self, user):
        return set(
            UserNotification.objects.filter(user=user).values_list(
                "notification__notification_type", flat=True
            )
        )


class TestApprovalNotifications(OutcomeBase):
    def test_requester_and_other_admin_notified(self):
        self.assertEqual(self._decide("approve").status_code, 200)
        self.assertEqual(
            self._types_for(self.user), {Notification.PROJECT_JOIN_REQUEST_APPROVED}
        )
        self.assertEqual(
            self._types_for(self.admin2),
            {Notification.PROJECT_JOIN_REQUEST_APPROVED_ADMINS},
        )

    def test_deciding_admin_not_notified(self):
        self._decide("approve")
        self.assertEqual(self._types_for(self.admin), set())

    def test_admin_notification_linked_to_request(self):
        self._decide("approve")
        notification = Notification.objects.get(
            notification_type=Notification.PROJECT_JOIN_REQUEST_APPROVED_ADMINS
        )
        self.assertEqual(notification.membership_request_id, self.req.id)

    def test_wants_to_join_cleared_outcome_kept(self):
        # AC-6: the #2080 clean-up removes type 9 only.
        self._decide("approve")
        self.assertEqual(self._count(), 0)
        self.assertEqual(
            UserNotification.objects.filter(
                notification__notification_type__in=(
                    Notification.PROJECT_JOIN_REQUEST_APPROVED,
                    Notification.PROJECT_JOIN_REQUEST_APPROVED_ADMINS,
                )
            ).count(),
            2,
        )


class TestRejectionNotifications(OutcomeBase):
    def test_requester_and_other_admin_notified(self):
        self.assertEqual(self._decide("reject").status_code, 200)
        self.assertEqual(
            self._types_for(self.user), {Notification.PROJECT_JOIN_REQUEST_REJECTED}
        )
        self.assertEqual(
            self._types_for(self.admin2),
            {Notification.PROJECT_JOIN_REQUEST_REJECTED_ADMINS},
        )
        self.assertEqual(self._types_for(self.admin), set())

    def test_wants_to_join_cleared(self):
        self._decide("reject")
        self.assertEqual(self._count(), 0)


class TestSingleAdmin(OutcomeBase):
    def test_no_admin_notification_without_other_admins(self):
        ProjectMember.objects.filter(user=self.admin2).delete()
        self._decide("approve")
        self.assertFalse(
            Notification.objects.filter(
                notification_type=Notification.PROJECT_JOIN_REQUEST_APPROVED_ADMINS
            ).exists()
        )
        self.assertEqual(
            self._types_for(self.user), {Notification.PROJECT_JOIN_REQUEST_APPROVED}
        )


class TestFailedDecisionsNotifyNobody(OutcomeBase):
    OUTCOME_TYPES = (
        Notification.PROJECT_JOIN_REQUEST_APPROVED,
        Notification.PROJECT_JOIN_REQUEST_REJECTED,
        Notification.PROJECT_JOIN_REQUEST_APPROVED_ADMINS,
        Notification.PROJECT_JOIN_REQUEST_REJECTED_ADMINS,
    )

    def _outcome_count(self):
        return Notification.objects.filter(
            notification_type__in=self.OUTCOME_TYPES
        ).count()

    def test_already_decided(self):
        MembershipRequests.objects.filter(id=self.req.id).update(
            request_status=RequestStatus.REJECTED.value
        )
        self.assertEqual(self._decide("approve").status_code, 409)
        self.assertEqual(self._outcome_count(), 0)

    def test_decided_by_another_admin_in_the_meantime(self):
        # The request passes the first check, then another admin decides it
        # before this decision takes the lock.
        def decided_meanwhile(**kwargs):
            manager = MembershipRequestsManager(**kwargs)
            MembershipRequests.objects.filter(id=self.req.id).update(
                request_status=RequestStatus.APPROVED.value
            )
            return manager

        with mock.patch(
            "organization.views.project_views.MembershipRequestsManager",
            side_effect=decided_meanwhile,
        ):
            res = self._decide("reject")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self._outcome_count(), 0)
        self.req.refresh_from_db()
        self.assertEqual(self.req.request_status, RequestStatus.APPROVED.value)
        self.assertIsNone(self.req.rejected_at)
        self.assertEqual(self._count(), 2)

    def test_rolls_back_if_admin_notification_fails(self):
        with mock.patch(
            "organization.views.project_views.create_project_join_request_outcome_admin_notification",
            side_effect=Exception("boom"),
        ):
            res = self._decide("reject")
        self.assertEqual(res.status_code, 500)
        self.req.refresh_from_db()
        self.assertEqual(self.req.request_status, RequestStatus.PENDING.value)
        self.assertEqual(self._outcome_count(), 0)


class TestOutcomePayload(OutcomeBase):
    def setUp(self):
        super().setUp()
        self.admin.first_name = "Ada"
        self.admin.last_name = "Admin"
        self.admin.save()

    def _payload(self, notification_type):
        notification = Notification.objects.get(notification_type=notification_type)
        return NotificationSerializer(notification).data

    def test_admin_notification_has_request_id_and_decider_name(self):
        self._decide("reject")
        data = self._payload(Notification.PROJECT_JOIN_REQUEST_REJECTED_ADMINS)
        self.assertEqual(data["membership_request_id"], self.req.id)
        self.assertEqual(data["membership_request_decided_by_name"], "Ada Admin")
        self.assertEqual(data["project"]["url_slug"], "rejoin")

    def test_requester_notification_has_no_decider_name(self):
        self._decide("approve")
        data = self._payload(Notification.PROJECT_JOIN_REQUEST_APPROVED)
        self.assertEqual(data["membership_request_id"], self.req.id)
        self.assertIsNone(data["membership_request_decided_by_name"])

    def test_unknown_decider_gives_none(self):
        self._decide("approve")
        MembershipRequests.objects.filter(id=self.req.id).update(decided_by=None)
        data = self._payload(Notification.PROJECT_JOIN_REQUEST_APPROVED_ADMINS)
        self.assertIsNone(data["membership_request_decided_by_name"])

    def test_blank_decider_name_gives_none(self):
        self.admin.first_name = ""
        self.admin.last_name = ""
        self.admin.save()
        self._decide("approve")
        data = self._payload(Notification.PROJECT_JOIN_REQUEST_APPROVED_ADMINS)
        self.assertIsNone(data["membership_request_decided_by_name"])

    def test_wants_to_join_has_request_id(self):
        data = NotificationSerializer(self.notification).data
        self.assertEqual(data["membership_request_id"], self.req.id)
        self.assertIsNone(data["membership_request_decided_by_name"])


class TestProjectTypeInPayload(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="pt_user", password="pw")
        UserProfile.objects.create(
            user=self.user,
            url_slug="pt_user",
            name="pt_user",
            language=Language.objects.get(language_code="en"),
        )
        self.availability = Availability.objects.create(name="a", key="a")

    def _project_type(self, short_type):
        project = Project.objects.create(
            name=f"Type {short_type}",
            url_slug=f"type-{short_type.lower()}",
            project_type=short_type,
        )
        request = MembershipRequests.objects.create(
            user=self.user,
            target_membership_type=MembershipTarget.PROJECT.value,
            target_project=project,
            availability=self.availability,
            requested_at=timezone.now(),
        )
        notification = Notification.objects.create(
            notification_type=Notification.PROJECT_JOIN_REQUEST_REJECTED,
            membership_request=request,
        )
        return NotificationSerializer(notification).data["project"]["project_type"]

    def test_each_project_type(self):
        for short_type, type_id in (("PR", "project"), ("ID", "idea"), ("EV", "event")):
            with self.subTest(type_id=type_id):
                self.assertEqual(self._project_type(short_type)["type_id"], type_id)

    def test_unknown_type_gives_none(self):
        self.assertIsNone(self._project_type("XX"))

from unittest.mock import patch

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from chat_messages.models import Message, MessageParticipants, Participant
from chat_messages.utility.message_origin import (
    ORIGIN_TYPE_MEMBERSHIP_REQUEST,
    resolve_membership_request_origin,
    resolve_message_origin,
)
from climateconnect_api.models import Availability, Language, Role, UserProfile
from organization.models import Project, ProjectMember
from organization.models.members import MembershipRequests
from organization.utility import MembershipTarget, RequestStatus


class TestJoinRequestResponseChat(APITestCase):
    def setUp(self):
        self.admin_role = Role.objects.create(name="Admin", role_type=Role.ALL_TYPE)
        self.member_role = Role.objects.create(
            name="Member", role_type=Role.READ_ONLY_TYPE
        )
        self.admin = self._user("admin1")
        self.admin2 = self._user("admin2")
        self.plain_member = self._user("plain")
        self.requester = self._user("requester")
        self.stranger = self._user("stranger")
        self.project = Project.objects.create(name="Solar P", url_slug="solar-p")
        self.other_project = Project.objects.create(name="Other", url_slug="other-p")
        for user, role in (
            (self.admin, self.admin_role),
            (self.admin2, self.admin_role),
            (self.plain_member, self.member_role),
        ):
            ProjectMember.objects.create(user=user, project=self.project, role=role)
        self.availability = Availability.objects.create(name="1h", key="1h-resp")
        self.join_request = self._request(self.requester, "Hello, I can help")

    def _user(self, name):
        user = User.objects.create_user(username=name, password="pw")
        UserProfile.objects.create(
            user=user,
            name=name,
            url_slug=name,
            language=Language.objects.get(language_code="en"),
        )
        return user

    def _request(self, user, message, project=None):
        return MembershipRequests.objects.create(
            user=user,
            target_membership_type=MembershipTarget.PROJECT.value,
            target_project=project or self.project,
            availability=self.availability,
            requested_at=timezone.now(),
            request_status=RequestStatus.PENDING.value,
            message=message,
        )

    def _respond(self, request_id=None, slug=None, **headers):
        return self.client.post(
            reverse(
                "organization:respond-to-join-request",
                kwargs={
                    "url_slug": slug or self.project.url_slug,
                    "request_id": request_id or self.join_request.id,
                },
            ),
            **headers,
        )

    def test_respond_creates_group_chat(self):
        self.client.force_authenticate(self.admin)
        response = self._respond()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["created"])
        self.join_request.refresh_from_db()
        chat = self.join_request.response_chat
        self.assertEqual(str(chat.chat_uuid), response.data["chat_uuid"])
        self.assertIn("Solar P", chat.name)
        users = set(
            Participant.objects.filter(chat=chat).values_list("user_id", flat=True)
        )
        self.assertEqual(users, {self.admin.id, self.admin2.id, self.requester.id})

    def test_chat_title_in_the_admins_language(self):
        # The frontend sends the UI language of the admin who starts the chat.
        self.client.force_authenticate(self.admin)
        self._respond(HTTP_ACCEPT_LANGUAGE="de;q=1.0,en-US;q=0.8,en;q=0.7")
        self.join_request.refresh_from_db()
        self.assertEqual(
            self.join_request.response_chat.name, "Mitmachanfrage für Solar P"
        )

    def test_chat_title_in_english(self):
        self.client.force_authenticate(self.admin)
        self._respond(HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9")
        self.join_request.refresh_from_db()
        self.assertEqual(
            self.join_request.response_chat.name, "Join request for Solar P"
        )

    def test_seed_message_with_origin(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        message = Message.objects.get(
            message_participant=self.join_request.response_chat
        )
        self.assertEqual(message.sender, self.requester)
        self.assertEqual(message.content, "Hello, I can help")
        self.assertEqual(message.origin_type, "membership_request")
        self.assertEqual(message.origin_id, self.join_request.id)
        self.assertEqual(message.sent_at, self.join_request.requested_at)

    def test_no_message_no_seed(self):
        self.join_request.message = ""
        self.join_request.save()
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        self.assertFalse(
            Message.objects.filter(
                message_participant=self.join_request.response_chat
            ).exists()
        )

    def test_second_admin_reuses_chat(self):
        self.client.force_authenticate(self.admin)
        first = self._respond()
        Participant.objects.filter(user=self.admin2).delete()
        self.client.force_authenticate(self.admin2)
        second = self._respond()
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.data["created"])
        self.assertEqual(first.data["chat_uuid"], second.data["chat_uuid"])
        self.assertTrue(
            Participant.objects.filter(
                user=self.admin2, chat__chat_uuid=second.data["chat_uuid"]
            ).exists()
        )

    def test_idempotent_double_call(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        self._respond()
        self.assertEqual(MessageParticipants.objects.count(), 1)

    def test_non_admin_forbidden(self):
        self.client.force_authenticate(self.plain_member)
        self.assertEqual(self._respond().status_code, 403)
        self.client.force_authenticate(self.requester)
        self.assertEqual(self._respond().status_code, 403)

    def test_wrong_project_404(self):
        foreign = self._request(self.stranger, "x", project=self.other_project)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self._respond(request_id=foreign.id).status_code, 404)

    def test_rate_limit_only_on_create(self):
        self.client.force_authenticate(self.admin)
        with patch(
            "chat_messages.utility.chat_setup.check_can_start_chat",
            return_value="Too many chats",
        ):
            self.assertEqual(self._respond().status_code, 403)
        self.assertEqual(self._respond().status_code, 200)
        with patch(
            "chat_messages.utility.chat_setup.check_can_start_chat",
            return_value="Too many chats",
        ):
            again = self._respond()
        self.assertEqual(again.status_code, 200)
        self.assertFalse(again.data["created"])

    def test_deleted_chat_resets_link(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        self.join_request.response_chat.delete()
        self.join_request.refresh_from_db()
        self.assertIsNone(self.join_request.response_chat)
        response = self._respond()
        self.assertTrue(response.data["created"])

    def test_origin_view_permissions(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        url = reverse(
            "chat_messages:membership-request-origin",
            kwargs={"request_id": self.join_request.id},
        )
        for user in (self.requester, self.admin2):
            self.client.force_authenticate(user)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["project_url_slug"], "solar-p")
            self.assertEqual(response.data["request_status"], "pending")
        self.client.force_authenticate(self.stranger)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_origin_view_rejects_former_admin(self):
        url = reverse(
            "chat_messages:membership-request-origin",
            kwargs={"request_id": self.join_request.id},
        )
        ProjectMember.objects.filter(user=self.admin2).update(is_active=False)
        self.client.force_authenticate(self.admin2)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_former_admin_not_added_to_chat(self):
        ProjectMember.objects.filter(user=self.admin2).update(is_active=False)
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        users = set(
            Participant.objects.filter(
                chat=self.join_request.response_chat
            ).values_list("user_id", flat=True)
        )
        self.assertEqual(users, {self.admin.id, self.requester.id})

    def test_resolver_accepts_participant_in_response_chat(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        chat = self.join_request.response_chat
        for user in (self.requester, self.admin2):
            self.assertEqual(
                resolve_membership_request_origin(user, chat, self.join_request.id),
                (ORIGIN_TYPE_MEMBERSHIP_REQUEST, self.join_request.id),
            )

    def test_resolver_rejects_unknown_request(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        with self.assertRaises(ValidationError):
            resolve_membership_request_origin(
                self.admin, self.join_request.response_chat, 999999
            )

    def test_resolver_rejects_chat_that_is_not_the_response_chat(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        other = self._request(self.stranger, "other")
        self.client.force_authenticate(self.admin)
        other_chat = MessageParticipants.objects.create(
            chat_uuid="00000000-0000-0000-0000-000000000001", name="x"
        )
        Participant.objects.create(
            user=self.admin, chat=other_chat, role=self.admin_role
        )
        with self.assertRaises(ValidationError):
            resolve_membership_request_origin(
                self.admin, other_chat, self.join_request.id
            )
        # request without any response chat never matches a chat
        with self.assertRaises(ValidationError):
            resolve_membership_request_origin(self.admin, other_chat, other.id)

    def test_resolver_rejects_non_participant(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        with self.assertRaises(ValidationError):
            resolve_membership_request_origin(
                self.stranger, self.join_request.response_chat, self.join_request.id
            )

    def test_resolver_rejects_inactive_participant(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        chat = self.join_request.response_chat
        Participant.objects.filter(chat=chat, user=self.requester).update(
            is_active=False
        )
        with self.assertRaises(ValidationError):
            resolve_membership_request_origin(
                self.requester, chat, self.join_request.id
            )

    def test_resolve_message_origin_dispatches_membership_request(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        result = resolve_message_origin(
            self.requester,
            self.join_request.response_chat,
            {"origin_membership_request_id": self.join_request.id},
        )
        self.assertEqual(result, (ORIGIN_TYPE_MEMBERSHIP_REQUEST, self.join_request.id))

    def _send(self, user, chat):
        self.client.force_authenticate(user)
        with (
            patch("chat_messages.views.message_views.create_email_notification"),
            patch("chat_messages.views.message_views.create_user_notification"),
        ):
            return self.client.post(
                reverse(
                    "chat_messages:send-chat-message-api",
                    kwargs={"chat_uuid": str(chat.chat_uuid)},
                ),
                {"message_content": "Hi, thanks for your request " * 3},
                format="json",
            )

    def test_first_message_in_unseeded_chat_gets_request_origin(self):
        self.join_request.message = ""
        self.join_request.save()
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        chat = self.join_request.response_chat
        self.assertEqual(self._send(self.admin, chat).status_code, 201)
        self.assertEqual(self._send(self.requester, chat).status_code, 201)
        first, second = Message.objects.filter(message_participant=chat).order_by("id")
        self.assertEqual(first.sender, self.admin)
        self.assertEqual(first.origin_type, ORIGIN_TYPE_MEMBERSHIP_REQUEST)
        self.assertEqual(first.origin_id, self.join_request.id)
        self.assertEqual(second.origin_type, "")
        self.assertIsNone(second.origin_id)

    def test_reply_in_seeded_chat_gets_no_origin(self):
        self.client.force_authenticate(self.admin)
        self._respond()
        self.join_request.refresh_from_db()
        chat = self.join_request.response_chat
        self.assertEqual(self._send(self.admin, chat).status_code, 201)
        reply = Message.objects.filter(message_participant=chat).latest("id")
        self.assertEqual(reply.sender, self.admin)
        self.assertEqual(reply.origin_type, "")
        self.assertIsNone(reply.origin_id)

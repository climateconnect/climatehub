from html import unescape

from django.contrib.auth.models import User

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from climateconnect_api.models import Role
from climateconnect_api.utility.html import sanitize_html
from organization.models import ProjectMember
from organization.utility.project import add_project_member, is_part_of_project
from organization.utility.organization import add_organization_member
from organization.models.members import MembershipRequests
from organization.utility import MembershipTarget, RequestStatus
import logging

logger = logging.getLogger(__name__)

# API-level limit; the DB column allows 4096 so this can be raised without a migration.
MEMBERSHIP_REQUEST_MESSAGE_MAX_LENGTH = 500


def is_plain_text(message: str) -> bool:
    """True if the message contains no HTML markup.

    bleach (empty allowlist) escapes its output, so entities are decoded on both
    sides before comparing. Entity-encoded text such as ``&lt;script&gt;`` stays
    inert because the original is stored without being decoded.
    """
    cleaned = sanitize_html(message, allowed_tags=[], allowed_attributes={})
    return unescape(cleaned) == unescape(message)


def remove_approved_membership_request(user, project):
    """
    Deletes the approved join request of a user for a project once their membership
    has ended, so that they can request to join again. Pending and rejected requests
    are kept. Returns the number of deleted requests.
    """
    stale_requests = MembershipRequests.objects.filter(
        user=user,
        target_project=project,
        request_status=RequestStatus.APPROVED.value,
    )
    count = 0
    for membership_request in list(stale_requests):
        logger.info(
            f"Deleting approved membership request {membership_request.id} "
            f"(user {user.id}, project {project.id}) after membership ended"
        )
        membership_request.delete()
        count += 1
    return count


def remove_membership_requests(user, project):
    """
    Deletes every join request of a user for a project, whatever its status, after
    an admin added them to the team directly. The direct add is the latest state,
    so pending, approved, rejected and withdrawn requests are all obsolete. Linked
    notifications are deleted by cascade. Returns the number of deleted requests.
    """
    obsolete_requests = MembershipRequests.objects.filter(
        user=user, target_project=project
    )
    count = 0
    for membership_request in list(obsolete_requests):
        logger.info(
            f"Deleting membership request {membership_request.id} "
            f"(user {user.id}, project {project.id}, "
            f"status {RequestStatus(membership_request.request_status).name}) "
            f"after admin added the user directly"
        )
        membership_request.delete()
        count += 1
    return count


class MembershipRequestsManager:
    """
    Manages the project/org membership requests.

    2 instantiations possible:
    A. Either to create a new request. In that case, supply the params: user, membership_target, user_availability, project, organization, message
    B. To manage an existing request, provide the request id only as a kwargs. If project or organization are added, then the class check for the consistency of the supplied id
    and the corresponding project/ organization. If validation fails, property validation_failed will be True and errors property will contain a list of errors.
    """

    def __init__(self, **kwargs):
        self.validation_failed = False
        self.duplicate_request = False
        self.already_decided = False

        self.errors = list()

        if "membership_request_id" not in kwargs.keys():  # new request
            user = kwargs["user"]
            membership_target = kwargs["membership_target"]
            user_availability = kwargs["user_availability"]
            self.membership_target = membership_target

            if self.membership_target == MembershipTarget.PROJECT:
                self.project = kwargs["project"]
                self.organization = None
            elif self.membership_target == MembershipTarget.ORGANIZATION:
                self.organization = kwargs["organization"]
                self.project = None
            else:
                print("Validation failed")
                self.validation_failed = True
                self.errors.append(
                    NotImplementedError(f"{membership_target} is not implemented!")
                )

            self.user = user
            self.user_availability = user_availability
            self.message = kwargs["message"]
            self.membership_request = None

            # check if the request exists already; withdrawn requests don't block
            n = (
                MembershipRequests.objects.filter(
                    user=self.user,
                    target_membership_type=self.membership_target.value,
                    target_project_id=self.project,
                    target_organization_id=self.organization,
                )
                .exclude(request_status=RequestStatus.WITHDRAWN.value)
                .count()
            )

            if n > 0:
                self.validation_failed = True
                # TODO: we should normalize and standardize
                # our error messages.
                self.errors.append("Request Already Exists")
                self.duplicate_request = True

        else:  # id of request is supplied
            self.membership_request = MembershipRequests.objects.filter(
                id=int(kwargs["membership_request_id"])
            )
            if self.membership_request.count() != 1:
                self.corrupt_membership_request_id = True
                self.validation_failed = True
                self.errors.append(
                    f"More than a record or not a single record was found in membership requests for request id {int(kwargs['membership_request_id'])}"
                )
            else:
                self.membership_request = self.membership_request.first()
                user_in_project = is_part_of_project(
                    user=self.membership_request.user,
                    project=self.membership_request.target_project,
                )

                if user_in_project:
                    self.validation_failed = True
                    self.errors.append("User is already a member of the project")

                self.corrupt_membership_request_id = False
                self.membership_target = MembershipTarget(
                    self.membership_request.target_membership_type
                )
                self.user = self.membership_request.user
                self.user_availability = self.membership_request.availability
                self.project = self.membership_request.target_project

                if "project" in kwargs:
                    if (
                        kwargs["project"].id
                        != self.membership_request.target_project.id
                    ):
                        self.validation_failed = True
                        self.errors.append("Inconsistent Project and Request")

                # Only report "already decided" once the request is known to
                # belong to this project, so other projects' statuses don't leak.
                if (
                    self.membership_request.request_status
                    != RequestStatus.PENDING.value
                    and "Inconsistent Project and Request" not in self.errors
                ):
                    self.validation_failed = True
                    self.already_decided = True
                    self.errors.append("Request has already been decided")
        return

    def create_membership_request(self, **kwargs):
        if self.duplicate_request:
            return False

        request_obj = MembershipRequests.objects.create(
            user=self.user,
            target_membership_type=self.membership_target.value,
            target_project=self.project,
            target_organization=self.organization,
            availability=self.user_availability,
            requested_at=timezone.now(),
            message=self.message,
            request_status=RequestStatus.PENDING.value,
        )

        return request_obj

    def approve_request(self, decided_by):
        self.membership_request.request_status = RequestStatus.APPROVED.value
        self.membership_request.decided_by = decided_by
        self.membership_request.approved_at = timezone.now()

        # create a record in ProjectMember
        user_role = Role.objects.filter(name="Member").first()

        if self.membership_target == MembershipTarget.PROJECT:
            add_project_member(
                availability=self.user_availability,
                project=self.project,
                role_in_project=None,
                user_role=user_role,
                user=self.user,
            )
        elif self.membership_target == MembershipTarget.ORGANIZATION:
            add_organization_member(
                organization=self.organization,
                user=self.user,
                user_role=user_role,
                role_in_organization=None,
            )

        print(f"User {self.user} is approved for project: {self.project}")
        self.membership_request.save()

    def reject_request(self, decided_by):
        self.membership_request.request_status = RequestStatus.REJECTED.value
        self.membership_request.decided_by = decided_by
        self.membership_request.rejected_at = timezone.now()
        self.membership_request.save()


class ChatRateLimitExceeded(Exception):
    """Raised when the acting admin may not start another chat right now."""


def start_response_chat(membership_request_id, acting_user):
    """
    Get or create the shared group chat for a membership request.
    Returns (chat, created). Raises ChatRateLimitExceeded (message = user text)
    if a new chat is needed but the acting user hit the chat-start limit.
    """
    from chat_messages.models import Message, Participant
    from chat_messages.utility.chat_setup import (
        check_can_start_chat,
        create_private_or_group_chat,
    )
    from chat_messages.utility.message_origin import (
        ADMIN_ROLE_TYPES,
        ORIGIN_TYPE_MEMBERSHIP_REQUEST,
    )

    with transaction.atomic():
        membership_request = (
            MembershipRequests.objects.select_for_update(of=("self",))
            .select_related("target_project", "user")
            .get(id=membership_request_id)
        )
        chat = membership_request.response_chat
        if chat is not None:
            participant, was_created = Participant.objects.get_or_create(
                chat=chat,
                user=acting_user,
                defaults={
                    "role": Role.objects.filter(role_type=Role.READ_ONLY_TYPE).first()
                },
            )
            if not was_created and not participant.is_active:
                participant.is_active = True
                participant.save(update_fields=["is_active"])
            return chat, False

        can_start = check_can_start_chat(acting_user.user_profile)
        if can_start is not True:
            raise ChatRateLimitExceeded(can_start)

        if MembershipTarget(membership_request.target_membership_type) != (
            MembershipTarget.PROJECT
        ):
            raise NotImplementedError(
                "Response chats are only implemented for project requests"
            )
        project = membership_request.target_project
        admins = (
            ProjectMember.objects.filter(
                project=project,
                is_active=True,
                role__role_type__in=ADMIN_ROLE_TYPES,
            )
            .exclude(user=acting_user)
            .values_list("user_id", flat=True)
        )
        participants = User.objects.filter(
            id__in=list(admins) + [membership_request.user_id]
        ).exclude(id=acting_user.id)
        chat_name = _("Join request for %(project_name)s") % {
            "project_name": project.name
        }
        chat = create_private_or_group_chat(
            creator=acting_user,
            group_chat_name=chat_name,
            participants=participants,
        )
        membership_request.response_chat = chat
        membership_request.save(update_fields=["response_chat"])

        if membership_request.message:
            Message.objects.create(
                message_participant=chat,
                content=membership_request.message,
                sender=membership_request.user,
                sent_at=membership_request.requested_at,
                origin_type=ORIGIN_TYPE_MEMBERSHIP_REQUEST,
                origin_id=membership_request.id,
            )
            chat.last_message_at = membership_request.requested_at
            chat.save(update_fields=["last_message_at"])
        return chat, True

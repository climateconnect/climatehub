from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from chat_messages.models import Participant
from climateconnect_api.models import Role
from organization.models import (
    Organization,
    OrganizationMember,
    Project,
    ProjectMember,
)
from organization.models.event_registration import EventRegistration
from organization.models.members import MembershipRequests
from organization.utility import RequestStatus


class EventRegistrationOriginView(APIView):
    """Resolve event context for event-registration-origin chat messages."""

    permission_classes = [IsAuthenticated]

    def get(self, request, registration_id):
        try:
            registration = EventRegistration.objects.select_related(
                "registration_config__project"
            ).get(id=registration_id)
        except EventRegistration.DoesNotExist:
            return Response(
                {"message": "Registration not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        project = registration.registration_config.project

        is_chat_participant = Participant.objects.filter(
            user=request.user,
            is_active=True,
            chat__participant_message__origin_type="event_registration",
            chat__participant_message__origin_id=registration_id,
        ).exists()

        is_project_admin = ProjectMember.objects.filter(
            user=request.user,
            role__role_type__in=[Role.ALL_TYPE, Role.READ_WRITE_TYPE],
            project=project,
        ).exists()

        if not (is_chat_participant or is_project_admin):
            return Response(
                {
                    "message": (
                        "You do not have permission to access this registration origin."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response(
            {
                "event_name": project.name,
                "event_url_slug": project.url_slug,
            },
            status=status.HTTP_200_OK,
        )


class ProjectOriginView(APIView):
    """Resolve project context for project-origin chat messages (issue #2296)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        try:
            project = Project.objects.get(id=project_id)
        except Project.DoesNotExist:
            return Response(
                {"message": "Project not found."}, status=status.HTTP_404_NOT_FOUND
            )

        is_chat_participant = Participant.objects.filter(
            user=request.user,
            is_active=True,
            chat__participant_message__origin_type="project",
            chat__participant_message__origin_id=project_id,
        ).exists()
        is_project_admin = ProjectMember.objects.filter(
            user=request.user,
            role__role_type__in=[Role.ALL_TYPE, Role.READ_WRITE_TYPE],
            project=project,
        ).exists()
        if not (is_chat_participant or is_project_admin):
            return Response(
                {
                    "message": "You do not have permission to access this project origin."
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response(
            {
                "project_name": project.name,
                "project_url_slug": project.url_slug,
                "project_type": project.project_type,
            },
            status=status.HTTP_200_OK,
        )


class OrganizationOriginView(APIView):
    """Resolve organization context for organization-origin chat messages (issue #2327)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, organization_id):
        try:
            organization = Organization.objects.get(id=organization_id)
        except Organization.DoesNotExist:
            return Response(
                {"message": "Organization not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        is_chat_participant = Participant.objects.filter(
            user=request.user,
            is_active=True,
            chat__participant_message__origin_type="organization",
            chat__participant_message__origin_id=organization_id,
        ).exists()
        is_organization_admin = OrganizationMember.objects.filter(
            user=request.user,
            role__role_type__in=[Role.ALL_TYPE, Role.READ_WRITE_TYPE],
            organization=organization,
        ).exists()
        if not (is_chat_participant or is_organization_admin):
            return Response(
                {
                    "message": (
                        "You do not have permission to access this organization origin."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response(
            {
                "organization_name": organization.name,
                "organization_url_slug": organization.url_slug,
            },
            status=status.HTTP_200_OK,
        )


class MembershipRequestOriginView(APIView):
    """Resolve join-request context for membership_request-origin chat messages (issue #2311)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, request_id):
        try:
            membership_request = MembershipRequests.objects.select_related(
                "target_project", "target_organization"
            ).get(id=request_id)
        except MembershipRequests.DoesNotExist:
            return Response(
                {"message": "Membership request not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        is_chat_participant = (
            membership_request.response_chat_id is not None
            and Participant.objects.filter(
                user=request.user,
                is_active=True,
                chat_id=membership_request.response_chat_id,
            ).exists()
        )
        is_admin = False
        if membership_request.target_project_id:
            is_admin = ProjectMember.objects.filter(
                user=request.user,
                is_active=True,
                role__role_type__in=[Role.ALL_TYPE, Role.READ_WRITE_TYPE],
                project=membership_request.target_project,
            ).exists()
        elif membership_request.target_organization_id:
            is_admin = OrganizationMember.objects.filter(
                user=request.user,
                role__role_type__in=[Role.ALL_TYPE, Role.READ_WRITE_TYPE],
                organization=membership_request.target_organization,
            ).exists()

        if not (is_chat_participant or is_admin):
            return Response(
                {
                    "message": "You do not have permission to access this membership request origin."
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        project = membership_request.target_project
        return Response(
            {
                "project_name": project.name if project else None,
                "project_url_slug": project.url_slug if project else None,
                "request_status": RequestStatus(
                    membership_request.request_status
                ).name.lower(),
            },
            status=status.HTTP_200_OK,
        )

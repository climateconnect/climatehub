import logging

from django.core.management.base import BaseCommand
from django.db.models import Count, Exists, OuterRef

from organization.models.members import MembershipRequests, ProjectMember
from organization.utility import MembershipTarget, RequestStatus

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Deletes project membership requests that contradict the membership: "
        "APPROVED requests whose user has no active ProjectMember row, so former "
        "members can request to join again, and PENDING, REJECTED or WITHDRAWN "
        "requests whose user is an active member, left over from admins adding "
        "them directly. WITHDRAWN requests of non-members are kept as history."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Only report what would be deleted.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]

        duplicates = (
            ProjectMember.objects.values("user_id", "project_id")
            .annotate(n=Count("id"))
            .filter(n__gt=1)
        )
        for dup in duplicates:
            logger.warning(
                f"Duplicate ProjectMember rows for user {dup['user_id']}, "
                f"project {dup['project_id']} need manual review"
            )

        has_active_member = ProjectMember.objects.filter(
            user=OuterRef("user"), project=OuterRef("target_project"), is_active=True
        )
        project_requests = MembershipRequests.objects.filter(
            target_membership_type=MembershipTarget.PROJECT.value,
            target_project__isnull=False,
        )
        categories = [
            (
                "approved request without active membership",
                project_requests.filter(
                    request_status=RequestStatus.APPROVED.value
                ).filter(~Exists(has_active_member)),
            ),
            (
                "open, rejected or withdrawn request of active member",
                project_requests.filter(
                    request_status__in=[
                        RequestStatus.PENDING.value,
                        RequestStatus.REJECTED.value,
                        RequestStatus.WITHDRAWN.value,
                    ]
                ).filter(Exists(has_active_member)),
            ),
        ]

        count = 0
        for reason, stale in categories:
            # read once, so the printed list, the count and the deletion match
            stale = list(stale)
            for req in stale:
                status_name = RequestStatus(req.request_status).name
                self.stdout.write(
                    f"{'Would delete' if dry_run else 'Deleting'}: user_id={req.user_id} "
                    f"project_id={req.target_project_id} request_id={req.id} "
                    f"status={status_name} ({reason})"
                )
                logger.info(
                    f"Stale membership request user_id={req.user_id} "
                    f"project_id={req.target_project_id} request_id={req.id} "
                    f"status={status_name} ({reason})"
                )
            count += len(stale)
            if not dry_run:
                MembershipRequests.objects.filter(
                    id__in=[req.id for req in stale]
                ).delete()
        self.stdout.write(
            f"{count} stale request(s) {'found' if dry_run else 'deleted'}."
        )

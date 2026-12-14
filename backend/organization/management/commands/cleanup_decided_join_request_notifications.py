import logging

from django.core.management.base import BaseCommand

from climateconnect_api.models.notification import Notification, UserNotification
from organization.utility import RequestStatus

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Deletes the admins' JOIN_PROJECT_REQUEST user notifications whose join "
        "request is no longer pending (approved, rejected or withdrawn)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Only report what would be deleted.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        # read once, so the printed list, the count and the deletion match
        stale = list(
            UserNotification.objects.filter(
                notification__notification_type=Notification.JOIN_PROJECT_REQUEST,
            )
            .exclude(
                notification__membership_request__request_status=(
                    RequestStatus.PENDING.value
                )
            )
            .select_related("notification")
        )
        for un in stale:
            msg = (
                f"user_id={un.user_id} request_id={un.notification.membership_request_id} "
                f"user_notification_id={un.id}"
            )
            self.stdout.write(f"{'Would delete' if dry_run else 'Deleting'}: {msg}")
            logger.info(f"Stale join request notification {msg}")
        if not dry_run:
            UserNotification.objects.filter(id__in=[un.id for un in stale]).delete()
        self.stdout.write(
            f"{len(stale)} notification(s) {'found' if dry_run else 'deleted'}."
        )

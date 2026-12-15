import logging
from datetime import datetime, timezone as dt_timezone

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from climateconnect_api.utility.rich_text import (
    ORGANIZATION_ABOUT_LIMIT,
    rich_text_length,
)
from organization.models import Organization
from organization.models.translations import OrganizationTranslation
from organization.utility.legacy_description_to_tiptap import (
    legacy_description_to_tiptap_html_v2,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Convert the plain-text organisation About (about, about_translation) "
        "to Tiptap HTML (about_html, about_html_translation) with the v2 "
        "converter (spec 20261215_0712). Idempotent; updated_at is not changed. "
        "With --deployed-at, rows updated since then are skipped (edited in the "
        "new editor). WARNING: a run without --deployed-at re-converts every row "
        "and overwrites about_html/about_html_translation written in the new "
        "editor. See spec AC-8.3 for choosing the --deployed-at timestamp; "
        "always --dry-run first."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--deployed-at",
            help=(
                "ISO datetime (e.g. 2026-12-20T12:00:00Z). Rows with "
                "updated_at >= this are skipped. Use it for every re-run; without it, "
                "About texts written in the new editor are overwritten. See spec "
                "AC-8.3 for which timestamp to use."
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report counts and a sample without saving.",
        )

    def handle(self, *args, **options):
        deployed_at = (
            self._parse_deployed_at(options["deployed_at"])
            if options["deployed_at"]
            else None
        )
        dry_run = options["dry_run"]

        self._convert(
            "organisations",
            Organization.objects.all(),
            "about",
            "about_html",
            deployed_at,
            dry_run,
        )
        self._convert(
            "translations",
            OrganizationTranslation.objects.all(),
            "about_translation",
            "about_html_translation",
            deployed_at,
            dry_run,
        )

    def _convert(self, label, queryset, source, target, deployed_at, dry_run):
        if deployed_at is not None:
            queryset = queryset.filter(
                Q(updated_at__lt=deployed_at) | Q(updated_at__isnull=True)
            )
        changed = empty = over_limit = 0
        samples = []
        rows = queryset.order_by("id").values_list("id", source, target)
        total = 0
        for row_id, text, current in rows.iterator():
            total += 1
            html = legacy_description_to_tiptap_html_v2(text)
            if not html:
                empty += 1
            elif rich_text_length(html) > ORGANIZATION_ABOUT_LIMIT.max_text:
                # D11: converted unchanged; only reported.
                over_limit += 1
            if html == current:
                continue
            changed += 1
            if dry_run:
                if len(samples) < 3:
                    samples.append((row_id, text, html))
                continue
            # .update() on purpose: no save(), so updated_at stays unchanged and
            # --deployed-at keeps telling converted rows from edited ones.
            queryset.model.objects.filter(id=row_id).update(**{target: html})

        prefix = "DRY RUN: " if dry_run else ""
        verb = "would be converted" if dry_run else "converted"
        self.stdout.write(
            f"{prefix}{label}: {total} checked, {changed} {verb}, "
            f"{empty} empty, {over_limit} over the About text limit "
            f"({ORGANIZATION_ABOUT_LIMIT.max_text})."
        )
        for row_id, text, html in samples:
            self.stdout.write(f"\n--- {label} id {row_id} ---")
            self.stdout.write(f"BEFORE:\n{(text or '')[:200]}")
            self.stdout.write(f"AFTER:\n{html[:500]}")
        if not dry_run:
            logger.info("Converted %d organisation About %s", changed, label)

    @staticmethod
    def _parse_deployed_at(value: str) -> datetime:
        parsed = parse_datetime(value)
        if parsed is None:
            raise CommandError(f"Invalid --deployed-at value: {value!r}")
        if parsed.tzinfo is None:
            parsed = timezone.make_aware(parsed, dt_timezone.utc)
        return parsed

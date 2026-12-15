"""
Rebuild every location's names with the naming rules of the real autocomplete
(LOCATIONIQ_REAL_AUTOCOMPLETE), once, across the whole database.

New locations already get these names; this brings the existing ones in line:

- LocationTranslation (name, city, state, country per language): what every
  page shows, the edit pages included. Rebuilt from a fresh Nominatim /lookup
  per language, exactly as the translation task builds them for a new
  location (location.utility.translation_fields_for_location). Missing
  translations are created. For a venue, venue_name_translation gets the full
  venue name in that language, with the venue's own name translated where
  OSM has one ("Cologne Cathedral, Domkloster 4, Cologne, Germany"); its
  name_translation is left as it is (only filled if empty).
- Location.name: the fallback where a translation is missing, in the
  language the location was first saved in (the creator's). Rebuilt in the *same* language by default
  (--name-language auto): the language is detected per row from the old name's
  last part, the country ("…, Deutschland" -> de, "…, Germany" -> en; for the
  UK the state, e.g. "…, Scotland"). If it can't be told apart, the name is
  kept and reported. --name-language <code> forces one language instead. Only
  for areas: a concrete place (place_name/exact_address set, e.g. a café)
  keeps its venue name, which isn't built from Nominatim.

Location.city/state/country and the geometry are not touched. The "Global"
location and rows without an OSM key are skipped.

Dry run by default: prints what would change and writes nothing. Pass --apply
to write. Run it after LOCATIONIQ_REAL_AUTOCOMPLETE has been switched on (the
command refuses otherwise, see --ignore-toggle): with the toggle off, new
locations would keep getting the legacy names.

Nominatim's usage policy allows at most 1 request per second. /lookup takes
up to 50 OSM ids per request, so a run costs about
ceil(locations / 50) * languages requests, and as many seconds.

Spec: doc/spec/20261124_1205_issue_2245_locationiq_real_autocomplete.md (§1.1)
"""

import csv
import time

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from climateconnect_api.models.language import Language
from location.models import Location, LocationTranslation
from location.providers import locationiq_real_autocomplete_enabled
from location.utility import (
    MAP_STATE_AS_COUNTRY_CODES,
    is_concrete_place,
    translation_fields_for_location,
)

# Nominatim /lookup accepts at most 50 osm_ids per request.
MAX_BATCH_SIZE = 50
TRANSLATION_FIELDS = (
    "name_translation",
    "city_translation",
    "state_translation",
    "country_translation",
    "venue_name_translation",
)
AUTO_LANGUAGE = "auto"

# Why a Location.name is kept as it is (--name-language auto).
NOT_DETECTED = "language not detected"
AMBIGUOUS = "language ambiguous"
NO_NAME = "no name in that language"


def osm_key(osm_type, osm_id):
    """ "R904763" — the /lookup id, and how results are matched to rows."""
    return f"{str(osm_type)[0].upper()}{osm_id}"


def last_name_part(nominatim_result):
    """
    The last part of a name built from this result, as format_location_name
    builds it: the country, or for the UK the state ("Scotland").
    """
    address = nominatim_result.get("address", {})
    if address.get(
        "country_code", ""
    ).lower() in MAP_STATE_AS_COUNTRY_CODES and address.get("state"):
        return address["state"]
    return address.get("country", "")


def _same(a, b):
    return (a or "").strip().casefold() == (b or "").strip().casefold()


class Command(BaseCommand):
    help = (
        "Rebuild all location names (translations and Location.name) with the "
        "real autocomplete's naming rules. Dry run unless --apply is given."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write the changes. Without it, only report what would change.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Only process the first N locations (by id), for trying it out.",
        )
        parser.add_argument(
            "--report",
            type=str,
            default=None,
            help="Write every change (old and new value) to this CSV file.",
        )
        parser.add_argument(
            "--name-language",
            type=str,
            default=AUTO_LANGUAGE,
            help=(
                "Language of the rebuilt Location.name. 'auto' (default): keep "
                "each row's language, detected from its old name. A language "
                "code (e.g. en) forces that language for every row."
            ),
        )
        parser.add_argument(
            "--ignore-toggle",
            action="store_true",
            help="Run although LOCATIONIQ_REAL_AUTOCOMPLETE is off.",
        )
        parser.add_argument(
            "--sleep",
            type=float,
            default=1.0,
            help="Seconds between Nominatim requests (usage policy: >= 1).",
        )

    def handle(self, *args, **options):
        apply_changes = options["apply"]
        if not options["ignore_toggle"] and not locationiq_real_autocomplete_enabled():
            raise CommandError(
                "LOCATIONIQ_REAL_AUTOCOMPLETE is off for this environment. Switch it "
                "on first (otherwise new locations keep getting the legacy names), "
                "or pass --ignore-toggle."
            )

        languages = list(Language.objects.all())
        if not languages:
            raise CommandError("No languages in the database.")
        name_language = options["name_language"]
        if name_language != AUTO_LANGUAGE and name_language not in {
            lang.language_code for lang in languages
        }:
            raise CommandError(f"Unknown --name-language '{name_language}'.")

        locations = list(self._locations(options["limit"]))
        keys = sorted({osm_key(loc.osm_type, loc.osm_id) for loc in locations})
        requests_needed = -(-len(keys) // MAX_BATCH_SIZE) * len(languages)
        self.stdout.write(
            f"{len(locations)} locations ({len(keys)} distinct OSM objects), "
            f"{len(languages)} languages: about {requests_needed} Nominatim "
            f"requests. Mode: {'APPLY' if apply_changes else 'dry run'}. "
            f"Location.name language: {name_language}."
        )

        results = {
            lang.language_code: self._lookup_all(keys, lang.language_code, options)
            for lang in languages
        }

        plan = self._plan(locations, languages, results, name_language)
        self._print_summary(*plan)
        if options["report"]:
            self._write_report(options["report"], *plan)

        if not apply_changes:
            self.stdout.write(
                self.style.WARNING("Dry run: nothing was written. Use --apply.")
            )
            return
        translation_changes, name_changes, _kept, _missing = plan
        self._apply(translation_changes, name_changes)
        self.stdout.write(self.style.SUCCESS("Done."))

    # --- reading -----------------------------------------------------------

    def _locations(self, limit):
        queryset = (
            Location.objects.exclude(osm_class="global")
            # osm_id -1 is the synthetic "Global" row.
            .exclude(Q(osm_id__isnull=True) | Q(osm_id=-1))
            .exclude(Q(osm_type__isnull=True) | Q(osm_type=""))
            .prefetch_related("translate_location__language")
            .order_by("id")
        )
        return queryset[:limit] if limit else queryset

    def _lookup_all(self, keys, language_code, options):
        """{osm key: Nominatim result} for all keys, in one language."""
        found = {}
        for start in range(0, len(keys), MAX_BATCH_SIZE):
            batch = keys[start : start + MAX_BATCH_SIZE]
            for result in self._lookup_batch(batch, language_code):
                if result.get("osm_type") and result.get("osm_id"):
                    found[osm_key(result["osm_type"], result["osm_id"])] = result
            time.sleep(options["sleep"])
        return found

    def _lookup_batch(self, batch, language_code, retries=3):
        params = {
            "osm_ids": ",".join(batch),
            "format": "json",
            "extratags": 1,
            "addressdetails": 1,
            # The venue's own names per language (localized_venue_name).
            "namedetails": 1,
            "accept-language": language_code,
        }
        headers = {"User-Agent": settings.CUSTOM_USER_AGENT}
        for attempt in range(1, retries + 1):
            try:
                response = requests.get(
                    settings.NOMINATIM_LOOKUP_URL,
                    params=params,
                    headers=headers,
                    timeout=30,
                )
                response.raise_for_status()
                data = response.json()
                return data if isinstance(data, list) else []
            except (requests.RequestException, ValueError) as exc:
                self.stderr.write(
                    f"Nominatim lookup failed ({language_code}, attempt "
                    f"{attempt}/{retries}): {exc}"
                )
                if attempt < retries:
                    time.sleep(5 * attempt)
        # Rows of a failed batch are reported as missing and left untouched.
        return []

    # --- planning ----------------------------------------------------------

    def _plan(self, locations, languages, results, name_language):
        """
        Compare everything with what's stored. Returns
        (translation_changes, name_changes, kept, missing):
        - translation_changes: (location, language, existing or None, new fields)
        - name_changes: (location, language label, new name)
        - kept: (location, reason) — areas whose Location.name stays as it is
          because its language couldn't be determined
        - missing: locations Nominatim returned nothing for (left untouched)
        """
        translation_changes, name_changes, kept, missing = [], [], [], []
        for location in locations:
            key = osm_key(location.osm_type, location.osm_id)
            existing_by_language = {
                t.language_id: t for t in location.translate_location.all()
            }
            if not any(key in results[lang.language_code] for lang in languages):
                missing.append(location)
                continue

            new_names, last_parts = {}, {}
            for language in languages:
                result = results[language.language_code].get(key)
                if result is None:
                    continue
                new = translation_fields_for_location(
                    location, result, autocomplete_naming=True
                )
                if not new["name_translation"]:
                    continue
                new_names[language.language_code] = new["name_translation"]
                last_parts[language.language_code] = last_name_part(result)
                existing = existing_by_language.get(language.id)
                if (
                    is_concrete_place(location)
                    and existing is not None
                    and existing.name_translation
                ):
                    # A venue's name_translation is left as it is; only its
                    # venue_name_translation (and an empty name) is rebuilt.
                    new["name_translation"] = existing.name_translation
                if existing is None or any(
                    (getattr(existing, field) or "") != (new[field] or "")
                    for field in TRANSLATION_FIELDS
                ):
                    translation_changes.append((location, language, existing, new))

            if is_concrete_place(location):
                continue
            label, new_name = self._choose_name(
                location, new_names, last_parts, name_language
            )
            if label is None:
                kept.append((location, new_name))
            elif new_name != location.name:
                name_changes.append((location, label, new_name))
        return translation_changes, name_changes, kept, missing

    def _choose_name(self, location, new_names, last_parts, name_language):
        """
        (language label, new Location.name), or (None, reason to keep it).

        auto: the languages whose last name part (country, or the state for
        the UK) equals the old name's last part. Several matching languages are
        fine as long as they give the same name (e.g. a country spelled alike
        in both, with a name that doesn't differ either).
        """
        if name_language != AUTO_LANGUAGE:
            name = new_names.get(name_language)
            return (name_language, name) if name else (None, NO_NAME)
        old_last = (location.name or "").rsplit(",", 1)[-1]
        matching = sorted(
            code for code, part in last_parts.items() if part and _same(part, old_last)
        )
        if not matching:
            return None, NOT_DETECTED
        candidates = {new_names[code] for code in matching}
        if len(candidates) != 1:
            return None, AMBIGUOUS
        return "/".join(matching), candidates.pop()

    # --- output ------------------------------------------------------------

    def _print_summary(self, translation_changes, name_changes, kept, missing):
        created = sum(1 for _, _, existing, _ in translation_changes if not existing)
        self.stdout.write(
            f"Translations to update: {len(translation_changes) - created}, "
            f"to create: {created}. Location.name to update: {len(name_changes)}, "
            f"kept (language unclear): {len(kept)}. "
            f"No Nominatim result (left untouched): {len(missing)}."
        )
        for location, label, new_name in name_changes[:20]:
            self.stdout.write(
                f"  #{location.id} [{label}]: {location.name!r} -> {new_name!r}"
            )
        if len(name_changes) > 20:
            self.stdout.write(f"  … and {len(name_changes) - 20} more (see --report)")
        for location, reason in kept[:10]:
            self.stdout.write(f"  kept: #{location.id} {location.name!r} ({reason})")
        if len(kept) > 10:
            self.stdout.write(f"  … and {len(kept) - 10} more kept (see --report)")
        for location in missing[:10]:
            self.stdout.write(
                f"  no result: #{location.id} "
                f"{osm_key(location.osm_type, location.osm_id)} {location.name!r}"
            )

    def _write_report(self, path, translation_changes, name_changes, kept, missing):
        with open(path, "w", newline="", encoding="utf-8") as report:
            writer = csv.writer(report)
            writer.writerow(["location_id", "osm", "what", "language", "old", "new"])
            for location, label, new_name in name_changes:
                writer.writerow(
                    [
                        location.id,
                        osm_key(location.osm_type, location.osm_id),
                        "Location.name",
                        label,
                        location.name,
                        new_name,
                    ]
                )
            for location, reason in kept:
                writer.writerow(
                    [
                        location.id,
                        osm_key(location.osm_type, location.osm_id),
                        "Location.name kept",
                        "",
                        location.name,
                        reason,
                    ]
                )
            for location in missing:
                writer.writerow(
                    [
                        location.id,
                        osm_key(location.osm_type, location.osm_id),
                        "no Nominatim result",
                        "",
                        location.name,
                        "",
                    ]
                )
            for location, language, existing, new in translation_changes:
                for field in TRANSLATION_FIELDS:
                    old = getattr(existing, field) if existing else None
                    if (old or "") != (new[field] or ""):
                        writer.writerow(
                            [
                                location.id,
                                osm_key(location.osm_type, location.osm_id),
                                field,
                                language.language_code,
                                old,
                                new[field],
                            ]
                        )
        self.stdout.write(f"Report written to {path}")

    # --- writing -----------------------------------------------------------

    def _apply(self, translation_changes, name_changes):
        with transaction.atomic():
            for location, language, _existing, new in translation_changes:
                LocationTranslation.objects.update_or_create(
                    location=location, language=language, defaults=new
                )
            for location, _label, new_name in name_changes:
                # update() skips Location's post_save signals: the name doesn't
                # affect translations or hub areas.
                Location.objects.filter(pk=location.pk).update(name=new_name)

"""Tests for `manage.py rebuild_location_names`."""

import copy
import csv
import os
import tempfile
from io import StringIO
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import TestCase

from climateconnect_api.models.language import Language
from feature_toggles.models import FeatureToggle
from location.models import Location, LocationTranslation

COMMAND_MODULE = "location.management.commands.rebuild_location_names"

# Nominatim /lookup results per language (recorded 2026-12-14).
JUNKERSDORF = {
    "de": {
        "suburb": "Junkersdorf",
        "city_district": "Lindenthal",
        "city": "Köln",
        "state": "Nordrhein-Westfalen",
        "country": "Deutschland",
        "country_code": "de",
    },
    "en": {
        "suburb": "Junkersdorf",
        "city_district": "Lindenthal",
        "city": "Cologne",
        "state": "North Rhine-Westphalia",
        "country": "Germany",
        "country_code": "de",
    },
}
GERMERSHEIM = {
    "de": {
        "town": "Germersheim",
        "county": "Landkreis Germersheim",
        "state": "Rheinland-Pfalz",
        "country": "Deutschland",
        "country_code": "de",
    },
    "en": {
        "town": "Germersheim",
        "county": "Landkreis Germersheim",
        "state": "Rhineland-Palatinate",
        "country": "Germany",
        "country_code": "de",
    },
}
CAFE = {
    "de": {
        "amenity": "Café X",
        "road": "Hauptstraße",
        "town": "Germersheim",
        "state": "Rheinland-Pfalz",
        "country": "Deutschland",
        "country_code": "de",
    },
    "en": {
        "amenity": "Café X",
        "road": "Hauptstraße",
        "town": "Germersheim",
        "state": "Rhineland-Palatinate",
        "country": "Germany",
        "country_code": "de",
    },
}


PERTH = {
    "de": {
        "city": "Perth",
        "county": "Perth and Kinross",
        "state": "Schottland",
        "country": "Vereinigtes Königreich",
        "country_code": "gb",
    },
    "en": {
        "city": "Perth",
        "county": "Perth and Kinross",
        "state": "Scotland",
        "country": "United Kingdom",
        "country_code": "gb",
    },
}
SANTIAGO = {
    "de": {
        "city": "Santiago",
        "state": "Región Metropolitana de Santiago",
        "country": "Chile",
        "country_code": "cl",
    },
    "en": {
        "city": "Santiago",
        "state": "Santiago Metropolitan Region",
        "country": "Chile",
        "country_code": "cl",
    },
}
VALPARAISO = {
    language: {
        "city": "Valparaíso",
        "state": "Región de Valparaíso",
        "country": "Chile",
        "country_code": "cl",
    }
    for language in ("de", "en")
}


def _set_toggle(active):
    FeatureToggle.objects.update_or_create(
        name="LOCATIONIQ_REAL_AUTOCOMPLETE",
        defaults={
            "development_is_active": active,
            "staging_is_active": active,
            "production_is_active": active,
        },
    )
    cache.clear()


class FakeNominatim:
    """Answers /lookup like Nominatim: only the requested ids it knows."""

    def __init__(self, objects):
        # {"R2613744": (addresses by language, class, type)}
        self.objects = objects
        self.calls = []

    def __call__(self, url, params=None, headers=None, timeout=None):
        self.calls.append(params)
        language = params["accept-language"]
        results = []
        for key in params["osm_ids"].split(","):
            if key not in self.objects:
                continue
            addresses, osm_class, osm_type = self.objects[key]
            address = addresses.get(language, addresses["en"])
            results.append(
                {
                    "osm_type": {"R": "relation", "W": "way", "N": "node"}[key[0]],
                    "osm_id": int(key[1:]),
                    "class": osm_class,
                    "type": osm_type,
                    "display_name": ", ".join(address.values()),
                    "address": copy.deepcopy(address),
                }
            )
        response = MagicMock(status_code=200)
        response.json.return_value = results
        response.raise_for_status.return_value = None
        return response


class TestRebuildLocationNames(TestCase):
    def setUp(self):
        _set_toggle(True)
        self.addCleanup(cache.clear)
        # Saving a Location queues a translation fetch; not what this is about.
        translations = patch("location.signals.fetch_and_create_location_translations")
        translations.start()
        self.addCleanup(translations.stop)

        self.en, _ = Language.objects.get_or_create(
            language_code="en",
            defaults={"name": "English", "native_name": "English"},
        )
        self.de, _ = Language.objects.get_or_create(
            language_code="de",
            defaults={"name": "German", "native_name": "Deutsch"},
        )
        Language.objects.exclude(id__in=[self.en.id, self.de.id]).delete()

        # Old names, as the legacy builders produced them.
        self.junkersdorf = Location.objects.create(
            name="Junkersdorf, Köln, Deutschland",
            city="Junkersdorf",
            country="Germany",
            osm_id=2613744,
            osm_type="R",
            osm_class="place",
            osm_class_type="suburb",
        )
        LocationTranslation.objects.create(
            location=self.junkersdorf,
            language=self.de,
            name_translation="Lindenthal, Köln, Deutschland",
            city_translation="Köln",
            state_translation="Nordrhein-Westfalen",
            country_translation="Deutschland",
        )
        # No translations at all yet.
        self.germersheim = Location.objects.create(
            name="Germersheim, Germany",
            city="Germersheim",
            country="Germany",
            osm_id=904763,
            osm_type="R",
            osm_class="boundary",
            osm_class_type="administrative",
        )
        self.cafe = Location.objects.create(
            name="Café X, Hauptstraße, Germersheim, Germany",
            place_name="Café X",
            exact_address="Hauptstraße",
            city="Germersheim",
            country="Germany",
            osm_id=111,
            osm_type="N",
            osm_class="amenity",
            osm_class_type="cafe",
        )
        self.gone = Location.objects.create(
            name="Deleted from OSM",
            city="X",
            country="Germany",
            osm_id=999,
            osm_type="W",
            osm_class="place",
            osm_class_type="village",
        )
        self.global_location = Location.objects.create(
            name="Global",
            city="global",
            country="global",
            osm_id=-1,
            osm_type="R",
            osm_class="global",
        )

        self.nominatim = FakeNominatim(
            {
                "R2613744": (JUNKERSDORF, "boundary", "administrative"),
                "R904763": (GERMERSHEIM, "boundary", "administrative"),
                "N111": (CAFE, "amenity", "cafe"),
                # Same data as Germersheim, for a location with a custom name.
                "R904764": (GERMERSHEIM, "boundary", "administrative"),
                "R1915429": (PERTH, "boundary", "administrative"),
                "R167454": (SANTIAGO, "boundary", "administrative"),
                "R1428125": (VALPARAISO, "boundary", "administrative"),
            }
        )
        requests_get = patch(
            f"{COMMAND_MODULE}.requests.get", side_effect=self.nominatim
        )
        requests_get.start()
        self.addCleanup(requests_get.stop)

    def _location(self, name, osm_id, osm_class="place"):
        return Location.objects.create(
            name=name,
            city=name.split(",")[0],
            country="Germany",
            osm_id=osm_id,
            osm_type="R",
            osm_class=osm_class,
            osm_class_type="administrative",
        )

    def _run(self, *args):
        out = StringIO()
        call_command("rebuild_location_names", "--sleep", "0", *args, stdout=out)
        return out.getvalue()

    def _translation(self, location, language):
        return LocationTranslation.objects.get(location=location, language=language)

    def test_dry_run_writes_nothing(self):
        output = self._run()
        self.assertIn("Dry run", output)
        self.junkersdorf.refresh_from_db()
        self.assertEqual(self.junkersdorf.name, "Junkersdorf, Köln, Deutschland")
        self.assertEqual(
            self._translation(self.junkersdorf, self.de).name_translation,
            "Lindenthal, Köln, Deutschland",
        )
        self.assertFalse(
            LocationTranslation.objects.filter(location=self.germersheim).exists()
        )
        # …but it says what it would do.
        self.assertIn(
            "'Germersheim, Germany' -> 'Germersheim, Landkreis Germersheim, Germany'",
            output,
        )

    def test_apply_rebuilds_translations_with_the_new_rules(self):
        self._run("--apply")
        self.assertEqual(
            self._translation(self.junkersdorf, self.de).name_translation,
            "Junkersdorf, Köln, Nordrhein-Westfalen, Deutschland",
        )
        self.assertEqual(
            self._translation(self.junkersdorf, self.en).name_translation,
            "Junkersdorf, Cologne, North Rhine-Westphalia, Germany",
        )
        # Missing translations are created, with all fields.
        germersheim_de = self._translation(self.germersheim, self.de)
        self.assertEqual(
            germersheim_de.name_translation,
            "Germersheim, Landkreis Germersheim, Deutschland",
        )
        self.assertEqual(germersheim_de.city_translation, "Germersheim")
        self.assertEqual(germersheim_de.state_translation, "Rheinland-Pfalz")
        self.assertEqual(germersheim_de.country_translation, "Deutschland")

    def test_area_with_legacy_place_name_is_rebuilt_as_an_area(self):
        # The legacy project/event form filled place_name for towns too.
        town = Location.objects.create(
            name="Germersheim, Germany",
            place_name="Germersheim",
            city="Germersheim",
            country="Germany",
            osm_id=904764,
            osm_type="R",
            osm_class="place",
            osm_class_type="town",
        )
        LocationTranslation.objects.create(
            location=town,
            language=self.de,
            name_translation="Germersheim, Deutschland",
            venue_name_translation="Germersheim, Deutschland",
        )
        self._run("--apply")

        town.refresh_from_db()
        self.assertEqual(town.name, "Germersheim, Landkreis Germersheim, Germany")
        translation = self._translation(town, self.de)
        self.assertEqual(
            translation.name_translation,
            "Germersheim, Landkreis Germersheim, Deutschland",
        )
        self.assertIsNone(translation.venue_name_translation)

    def test_apply_keeps_each_location_names_language(self):
        # Location.name is in the creator's language (shown on edit pages and
        # until the translations exist): only its format changes.
        self._run("--apply")
        self.junkersdorf.refresh_from_db()
        self.germersheim.refresh_from_db()
        self.assertEqual(
            self.junkersdorf.name,
            "Junkersdorf, Köln, Nordrhein-Westfalen, Deutschland",
        )
        self.assertEqual(
            self.germersheim.name, "Germersheim, Landkreis Germersheim, Germany"
        )
        # Nothing else on the row changes.
        self.assertEqual(self.junkersdorf.city, "Junkersdorf")
        self.assertEqual(self.junkersdorf.country, "Germany")

    def test_language_is_detected_from_the_uk_state(self):
        perth = self._location("Perth, Scotland", 1915429)
        self._run("--apply")
        perth.refresh_from_db()
        self.assertEqual(perth.name, "Perth, Perth and Kinross, Scotland")

    def test_name_without_a_recognisable_language_is_kept(self):
        custom = self._location("Our favourite town", 904764)
        output = self._run("--apply")
        custom.refresh_from_db()
        self.assertEqual(custom.name, "Our favourite town")
        self.assertIn(
            f"kept: #{custom.id} 'Our favourite town' (language not detected)",
            output,
        )
        # Its translations are rebuilt all the same.
        self.assertEqual(
            self._translation(custom, self.de).name_translation,
            "Germersheim, Landkreis Germersheim, Deutschland",
        )

    def test_ambiguous_language_is_kept(self):
        # "Chile" in both languages, but the state names differ.
        santiago = self._location("Santiago, Chile", 167454)
        output = self._run("--apply")
        santiago.refresh_from_db()
        self.assertEqual(santiago.name, "Santiago, Chile")
        self.assertIn(
            f"kept: #{santiago.id} 'Santiago, Chile' (language ambiguous)", output
        )

    def test_languages_that_give_the_same_name_are_not_ambiguous(self):
        # "Chile" in both languages, and the whole name is the same too.
        valparaiso = self._location("Valparaíso, Chile", 1428125)
        output = self._run("--apply")
        valparaiso.refresh_from_db()
        self.assertEqual(valparaiso.name, "Valparaíso, Región de Valparaíso, Chile")
        self.assertIn(f"#{valparaiso.id} [de/en]", output)

    def test_name_language_option_forces_one_language(self):
        self._run("--apply", "--name-language", "de")
        self.germersheim.refresh_from_db()
        self.junkersdorf.refresh_from_db()
        self.assertEqual(
            self.germersheim.name, "Germersheim, Landkreis Germersheim, Deutschland"
        )
        self.assertEqual(
            self.junkersdorf.name,
            "Junkersdorf, Köln, Nordrhein-Westfalen, Deutschland",
        )

    def test_unknown_name_language_is_refused(self):
        with self.assertRaises(CommandError):
            self._run("--name-language", "fr")

    def test_concrete_places_keep_their_venue_name(self):
        self._run("--apply")
        self.cafe.refresh_from_db()
        self.assertEqual(self.cafe.name, "Café X, Hauptstraße, Germersheim, Germany")
        # Their translations (city, state, country) are still refreshed.
        self.assertEqual(
            self._translation(self.cafe, self.de).city_translation, "Germersheim"
        )
        # The full venue name in each language goes into its own column.
        self.assertEqual(
            self._translation(self.cafe, self.de).venue_name_translation,
            "Café X, Hauptstraße, Germersheim, Deutschland",
        )
        self.assertEqual(
            self._translation(self.cafe, self.en).venue_name_translation,
            "Café X, Hauptstraße, Germersheim, Germany",
        )

    def test_venue_name_translation_is_left_as_it_is(self):
        LocationTranslation.objects.create(
            location=self.cafe,
            language=self.de,
            name_translation="Altstadt, Germersheim, Deutschland",
        )
        self._run("--apply")
        translation = self._translation(self.cafe, self.de)
        self.assertEqual(
            translation.name_translation, "Altstadt, Germersheim, Deutschland"
        )
        self.assertEqual(
            translation.venue_name_translation,
            "Café X, Hauptstraße, Germersheim, Deutschland",
        )

    def test_areas_get_no_venue_name(self):
        self._run("--apply")
        self.assertIsNone(
            self._translation(self.germersheim, self.de).venue_name_translation
        )

    def test_lookups_ask_for_the_osm_names(self):
        self._run()
        self.assertTrue(all(call["namedetails"] == 1 for call in self.nominatim.calls))

    def test_skips_global_and_leaves_unknown_objects_untouched(self):
        output = self._run("--apply")
        requested = ",".join(call["osm_ids"] for call in self.nominatim.calls)
        self.assertNotIn("-1", requested)
        self.assertIn("W999", requested)
        self.gone.refresh_from_db()
        self.assertEqual(self.gone.name, "Deleted from OSM")
        self.assertFalse(
            LocationTranslation.objects.filter(location=self.gone).exists()
        )
        self.assertIn("no result: #{} W999".format(self.gone.id), output)

    def test_second_run_changes_nothing(self):
        self._run("--apply")
        output = self._run()
        self.assertIn(
            "Translations to update: 0, to create: 0. Location.name to update: 0,",
            output,
        )

    def test_batches_of_fifty_per_language(self):
        for index in range(60):
            Location.objects.create(
                name=f"Place {index}",
                city="X",
                country="Germany",
                osm_id=10_000 + index,
                osm_type="N",
                osm_class="place",
                osm_class_type="village",
            )
        self._run()
        # 64 distinct OSM objects -> 2 batches, for each of the 2 languages.
        self.assertEqual(len(self.nominatim.calls), 4)
        self.assertTrue(
            all(len(call["osm_ids"].split(",")) <= 50 for call in self.nominatim.calls)
        )

    def test_refuses_while_the_toggle_is_off(self):
        _set_toggle(False)
        with self.assertRaises(CommandError):
            self._run("--apply")
        self.assertEqual(self.nominatim.calls, [])
        self._run("--apply", "--ignore-toggle")
        self.germersheim.refresh_from_db()
        self.assertEqual(
            self.germersheim.name, "Germersheim, Landkreis Germersheim, Germany"
        )

    def test_report_lists_every_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "report.csv")
            self._run("--report", path)
            with open(path, encoding="utf-8") as report:
                rows = list(csv.DictReader(report))
        self.assertIn(
            {
                "location_id": str(self.junkersdorf.id),
                "osm": "R2613744",
                "what": "name_translation",
                "language": "de",
                "old": "Lindenthal, Köln, Deutschland",
                "new": "Junkersdorf, Köln, Nordrhein-Westfalen, Deutschland",
            },
            rows,
        )
        self.assertIn(
            {
                "location_id": str(self.germersheim.id),
                "osm": "R904763",
                "what": "Location.name",
                "language": "en",
                "old": "Germersheim, Germany",
                "new": "Germersheim, Landkreis Germersheim, Germany",
            },
            rows,
        )

    def test_failed_lookup_leaves_everything_untouched(self):
        with (
            patch(
                f"{COMMAND_MODULE}.requests.get",
                side_effect=__import__("requests").ConnectionError("down"),
            ),
            patch(f"{COMMAND_MODULE}.time.sleep"),
        ):
            out = StringIO()
            err = StringIO()
            call_command(
                "rebuild_location_names",
                "--apply",
                "--sleep",
                "0",
                stdout=out,
                stderr=err,
            )
        self.assertIn("Nominatim lookup failed", err.getvalue())
        self.junkersdorf.refresh_from_db()
        self.assertEqual(self.junkersdorf.name, "Junkersdorf, Köln, Deutschland")

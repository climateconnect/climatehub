"""
The location a user picks on a create/edit page is stored as its translation
in the page language straight away (get_location(..., language_code=...)), and
the edit pages read it back from the translation table.

Spec: doc/spec/20261124_1205_issue_2245_locationiq_real_autocomplete.md
"""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, tag
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from climateconnect_api.models import Language, Role, UserProfile
from location.models import Location, LocationTranslation
from location.utility import get_location
from organization.models import (
    Project,
    ProjectMember,
    ProjectParents,
    ProjectStatus,
)


def _picked(name, osm_id, **extra):
    """What the frontend sends for a picked location (parseLocation)."""
    picked = {
        "name": name,
        "city": "Köln",
        "state": "Nordrhein-Westfalen",
        "country": "Deutschland",
        "type": "Point",
        "geojson": {"type": "Point", "coordinates": [6.87, 50.93]},
        "lon": 6.87,
        "lat": 50.93,
        "osm_id": osm_id,
        "osm_type": "R",
        "osm_class": "place",
        "osm_class_type": "suburb",
        "display_name": name,
        "place_name": "",
        "exact_address": "",
    }
    picked.update(extra)
    return picked


JUNKERSDORF = _picked("Junkersdorf, Köln, Nordrhein-Westfalen, Deutschland", 2613744)
KASSEL_HBF = _picked(
    "Kassel Hauptbahnhof, Franz-Ulrich-Straße, Kassel, Deutschland",
    3893296900,
    city="Kassel",
    state="Hessen",
    osm_type="N",
    osm_class="railway",
    osm_class_type="stop",
    place_name="Kassel Hauptbahnhof",
    exact_address="Franz-Ulrich-Straße",
)


def _translations(location):
    return {
        t.language.language_code: t
        for t in LocationTranslation.objects.filter(location=location).select_related(
            "language"
        )
    }


@patch("location.signals.fetch_and_create_location_translations")
class TestGetLocationStoresCreatorTranslation(TestCase):
    def setUp(self):
        self.de = Language.objects.get(language_code="de")
        self.en = Language.objects.get(language_code="en")

    @tag("location")
    def test_new_location_gets_its_translation_in_the_page_language(self, task):
        with self.captureOnCommitCallbacks(execute=True):
            location = get_location(dict(JUNKERSDORF), language_code="de")

        self.assertEqual(location.name, JUNKERSDORF["name"])  # the fallback
        translations = _translations(location)
        self.assertEqual(list(translations), ["de"])
        self.assertEqual(translations["de"].name_translation, JUNKERSDORF["name"])
        self.assertEqual(translations["de"].city_translation, "Köln")
        self.assertEqual(translations["de"].state_translation, "Nordrhein-Westfalen")
        # In the page language, unlike Location.country (stored in English).
        self.assertEqual(translations["de"].country_translation, "Deutschland")
        self.assertEqual(location.country, "Germany")
        task.delay.assert_called_once_with(location.pk)

    @tag("location")
    def test_translation_task_is_queued_after_the_translation_exists(self, task):
        seen = []
        task.delay.side_effect = lambda pk: seen.append(
            LocationTranslation.objects.filter(location_id=pk).count()
        )
        with self.captureOnCommitCallbacks(execute=True):
            get_location(dict(JUNKERSDORF), language_code="de")
        self.assertEqual(seen, [1])

    @tag("location")
    def test_new_venue_is_stored_with_the_venue_name(self, task):
        with self.captureOnCommitCallbacks(execute=True):
            location = get_location(dict(KASSEL_HBF), language_code="de")
        translation = _translations(location)["de"]
        self.assertEqual(
            translation.venue_name_translation,
            "Kassel Hauptbahnhof, Franz-Ulrich-Straße, Kassel, Deutschland",
        )
        # The surrounding area isn't known yet: the translation task fills it.
        self.assertIsNone(translation.name_translation)
        self.assertEqual(translation.city_translation, "Kassel")

    @tag("location")
    def test_existing_location_gets_a_missing_language_added(self, task):
        location = get_location(dict(JUNKERSDORF), language_code="de")
        english = dict(
            JUNKERSDORF,
            name="Junkersdorf, Cologne, North Rhine-Westphalia, Germany",
            city="Cologne",
            state="North Rhine-Westphalia",
            country="Germany",
        )

        again = get_location(english, language_code="en")

        self.assertEqual(again.pk, location.pk)
        translations = _translations(location)
        self.assertEqual(
            translations["en"].name_translation,
            "Junkersdorf, Cologne, North Rhine-Westphalia, Germany",
        )
        self.assertEqual(translations["de"].name_translation, JUNKERSDORF["name"])
        # The existing row is reused: no second translation task.
        self.assertEqual(task.delay.call_count, 0)

    @tag("location")
    def test_existing_translation_is_never_overwritten(self, task):
        location = get_location(dict(JUNKERSDORF), language_code="de")
        get_location(dict(JUNKERSDORF, name="Etwas anderes"), language_code="de")
        self.assertEqual(
            _translations(location)["de"].name_translation, JUNKERSDORF["name"]
        )

    @tag("location")
    def test_region_tag_is_reduced_to_the_language(self, task):
        location = get_location(dict(JUNKERSDORF), language_code="en-us")
        self.assertEqual(list(_translations(location)), ["en"])

    @tag("location")
    def test_nothing_is_stored_without_a_known_page_language(self, task):
        location = get_location(dict(JUNKERSDORF))
        self.assertEqual(_translations(location), {})
        get_location(dict(JUNKERSDORF), language_code="fr")
        self.assertEqual(_translations(location), {})

    @tag("location")
    def test_global_gets_no_translation(self, task):
        location = get_location({"type": "global"}, language_code="de")
        self.assertFalse(LocationTranslation.objects.filter(location=location).exists())


@patch("location.signals.fetch_and_create_location_translations")
class TestEditPagesUseTheTranslationTable(APITestCase):
    """Saving and reading back on the edit profile and edit project pages."""

    def setUp(self):
        self.user = User.objects.create_user(username="editor", password="pw")
        self.profile = UserProfile.objects.create(
            user=self.user,
            url_slug="editor",
            name="editor",
            is_profile_verified=True,
            language=Language.objects.get(language_code="en"),
        )
        self.client.login(username="editor", password="pw")

    def _create_project(self, location):
        status_active = ProjectStatus.objects.create(
            name="active",
            name_de_translation="aktiv",
            has_end_date=False,
            has_start_date=False,
        )
        project = Project.objects.create(
            name="Test Project",
            url_slug="test-project",
            status=status_active,
            language=Language.objects.get(language_code="en"),
            loc=location,
        )
        role = Role.objects.create(name="Admin", role_type=Role.ALL_TYPE)
        ProjectMember.objects.create(user=self.user, project=project, role=role)
        ProjectParents.objects.create(project=project, parent_user=self.user)
        return project

    @tag("location", "members")
    def test_edit_profile_saves_and_shows_the_picked_name(self, task):
        url = reverse("edit-user-profile-api")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                url,
                {"location": dict(JUNKERSDORF)},
                format="json",
                HTTP_ACCEPT_LANGUAGE="de",
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.profile.refresh_from_db()
        self.assertEqual(
            _translations(self.profile.location)["de"].name_translation,
            JUNKERSDORF["name"],
        )

        shown = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de").json()["location"]
        self.assertEqual(shown, JUNKERSDORF["name"])

    @tag("location", "members")
    def test_edit_profile_shows_the_name_in_the_page_language(self, task):
        location = get_location(dict(JUNKERSDORF), language_code="de")
        LocationTranslation.objects.create(
            location=location,
            language=Language.objects.get(language_code="en"),
            name_translation="Junkersdorf, Cologne, North Rhine-Westphalia, Germany",
        )
        self.profile.location = location
        self.profile.save()
        url = reverse("edit-user-profile-api")

        en = self.client.get(url, HTTP_ACCEPT_LANGUAGE="en").json()["location"]
        de = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de").json()["location"]

        self.assertEqual(en, "Junkersdorf, Cologne, North Rhine-Westphalia, Germany")
        self.assertEqual(de, JUNKERSDORF["name"])

    @tag("location", "members")
    def test_edit_profile_falls_back_to_location_name(self, task):
        self.profile.location = Location.objects.create(
            name="Lindenthal, Köln, Deutschland", country="Germany"
        )
        self.profile.save()
        shown = self.client.get(
            reverse("edit-user-profile-api"), HTTP_ACCEPT_LANGUAGE="en"
        ).json()["location"]
        self.assertEqual(shown, "Lindenthal, Köln, Deutschland")

    @tag("location", "projects")
    def test_edit_project_saves_and_shows_the_picked_venue(self, task):
        project = self._create_project(None)
        url = reverse(
            "organization:project-api-view", kwargs={"url_slug": project.url_slug}
        )
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.patch(
                url, {"loc": dict(KASSEL_HBF)}, format="json", HTTP_ACCEPT_LANGUAGE="de"
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        project.refresh_from_db()
        self.assertEqual(
            _translations(project.loc)["de"].venue_name_translation,
            "Kassel Hauptbahnhof, Franz-Ulrich-Straße, Kassel, Deutschland",
        )

        edit = self.client.get(url + "?edit_view", HTTP_ACCEPT_LANGUAGE="de").json()
        page = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de").json()
        self.assertEqual(
            edit["loc"], "Kassel Hauptbahnhof, Franz-Ulrich-Straße, Kassel, Deutschland"
        )
        self.assertEqual(edit["loc"], page["location"])

    @tag("location", "projects")
    def test_edit_project_shows_the_name_in_the_page_language(self, task):
        location = get_location(dict(JUNKERSDORF), language_code="de")
        LocationTranslation.objects.create(
            location=location,
            language=Language.objects.get(language_code="en"),
            name_translation="Junkersdorf, Cologne, North Rhine-Westphalia, Germany",
            city_translation="Cologne",
            country_translation="Germany",
        )
        project = self._create_project(location)
        url = reverse(
            "organization:project-api-view", kwargs={"url_slug": project.url_slug}
        )
        edit = self.client.get(url + "?edit_view", HTTP_ACCEPT_LANGUAGE="en").json()
        self.assertEqual(
            edit["loc"], "Junkersdorf, Cologne, North Rhine-Westphalia, Germany"
        )


class TestVenuesShowTheirVenueNameEverywhere(TestCase):
    """
    What a user picked is what every page shows: a venue shows its venue name
    (not the surrounding area) in profiles, organizations, emails, edit pages.
    """

    def setUp(self):
        self.de = Language.objects.get(language_code="de")
        self.en = Language.objects.get(language_code="en")
        with patch("location.signals.fetch_and_create_location_translations"):
            self.dom = Location.objects.create(
                name="Kölner Dom, Domkloster 4, Köln, Deutschland",
                place_name="Kölner Dom",
                exact_address="Domkloster 4",
                city="Köln",
                country="Germany",
                osm_id=4532022,
                osm_type="W",
                osm_class="amenity",
                osm_class_type="place_of_worship",
            )
        for language, area, venue in (
            (
                self.de,
                "Altstadt-Nord, Köln, Nordrhein-Westfalen, Deutschland",
                "Kölner Dom, Domkloster 4, Köln, Deutschland",
            ),
            (
                self.en,
                "Altstadt-Nord, Cologne, North Rhine-Westphalia, Germany",
                "Cologne Cathedral, Domkloster 4, Cologne, Germany",
            ),
        ):
            LocationTranslation.objects.create(
                location=self.dom,
                language=language,
                name_translation=area,
                venue_name_translation=venue,
            )

    def _dom(self):
        return Location.objects.prefetch_related("translate_location__language").get(
            pk=self.dom.pk
        )

    @tag("location")
    def test_shared_helper_returns_the_venue_name(self):
        from location.utility import get_translated_location_name

        self.assertEqual(
            get_translated_location_name(self._dom(), "en"),
            "Cologne Cathedral, Domkloster 4, Cologne, Germany",
        )
        self.assertEqual(
            get_translated_location_name(self._dom(), "de"),
            "Kölner Dom, Domkloster 4, Köln, Deutschland",
        )

    @tag("location")
    def test_venue_without_venue_name_yet_is_built_from_its_parts(self):
        from location.utility import get_translated_location_name

        LocationTranslation.objects.filter(location=self.dom).update(
            venue_name_translation=None
        )
        LocationTranslation.objects.filter(location=self.dom, language=self.en).update(
            city_translation="Cologne", country_translation="Germany"
        )
        self.assertEqual(
            get_translated_location_name(self._dom(), "en"),
            "Kölner Dom, Domkloster 4, Cologne, Germany",
        )

    @tag("location")
    def test_area_name_is_still_available(self):
        from location.utility import get_translated_area_name

        self.assertEqual(
            get_translated_area_name(self._dom(), "en"),
            "Altstadt-Nord, Cologne, North Rhine-Westphalia, Germany",
        )

    @tag("location", "members")
    def test_profile_and_edit_profile_show_the_venue_name(self):
        user = User.objects.create_user(username="venue_user", password="pw")
        UserProfile.objects.create(
            user=user,
            url_slug="venue-user",
            name="venue_user",
            is_profile_verified=True,
            location=self.dom,
            language=self.en,
        )
        self.client.login(username="venue_user", password="pw")

        edit = self.client.get(
            reverse("edit-user-profile-api"), HTTP_ACCEPT_LANGUAGE="en"
        ).json()["location"]
        page = self.client.get(
            reverse("get-member-profile-api", kwargs={"url_slug": "venue-user"}),
            HTTP_ACCEPT_LANGUAGE="en",
        ).json()["location"]

        self.assertEqual(edit, "Cologne Cathedral, Domkloster 4, Cologne, Germany")
        self.assertEqual(page, edit)

    @tag("location", "organizations")
    def test_organization_page_and_edit_page_show_the_venue_name(self):
        from organization.models import Organization

        Organization.objects.create(
            name="Venue Org",
            url_slug="venue-org",
            location=self.dom,
            language=self.en,
        )
        url = reverse(
            "organization:organization-api-view", kwargs={"url_slug": "venue-org"}
        )
        page = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de").json()["location"]
        self.assertEqual(page, "Kölner Dom, Domkloster 4, Köln, Deutschland")

    @tag("location", "projects")
    def test_event_emails_show_the_venue_name(self):
        from organization.utility.email import get_location_name

        project = Project(name="Event", url_slug="event", is_online=False)
        project.loc = self._dom()
        self.assertEqual(
            get_location_name(project, "en"),
            "Cologne Cathedral, Domkloster 4, Cologne, Germany",
        )


class TestAreasWithLegacyPlaceNameAreNoVenues(TestCase):
    """
    The legacy project/event form also filled place_name for villages and
    towns (class "place"). Such shared rows are areas: every page shows their
    area name, and a new pick stores the area name, not a venue name.
    """

    def setUp(self):
        self.de = Language.objects.get(language_code="de")
        with patch("location.signals.fetch_and_create_location_translations"):
            self.village = Location.objects.create(
                name="Fuldabrück, Germany",
                place_name="Fuldabrück",
                city="Fuldabrück",
                country="Germany",
                osm_id=1234567,
                osm_type="R",
                osm_class="place",
                osm_class_type="village",
            )

    def _village(self):
        return Location.objects.prefetch_related("translate_location__language").get(
            pk=self.village.pk
        )

    @tag("location")
    def test_is_not_a_concrete_place(self):
        from location.utility import is_concrete_place

        self.assertFalse(is_concrete_place(self.village))
        self.assertFalse(
            is_concrete_place(Location(osm_class="boundary", place_name="Brussel"))
        )
        self.assertTrue(
            is_concrete_place(Location(osm_class="amenity", place_name="Café X"))
        )

    @tag("location")
    def test_pages_show_the_area_name(self):
        from location.utility import get_translated_location_name

        LocationTranslation.objects.create(
            location=self.village,
            language=self.de,
            name_translation="Fuldabrück, Landkreis Kassel, Deutschland",
        )
        self.assertEqual(
            get_translated_location_name(self._village(), "de"),
            "Fuldabrück, Landkreis Kassel, Deutschland",
        )

    @tag("location")
    @patch("location.signals.fetch_and_create_location_translations")
    def test_picking_it_stores_the_area_name(self, task):
        picked = _picked(
            "Fuldabrück, Landkreis Kassel, Deutschland",
            1234567,
            city="Fuldabrück",
            state="Hessen",
            osm_class="place",
            osm_class_type="village",
        )
        location = get_location(picked, language_code="de")

        self.assertEqual(location.pk, self.village.pk)
        translation = _translations(location)["de"]
        self.assertEqual(
            translation.name_translation, "Fuldabrück, Landkreis Kassel, Deutschland"
        )
        self.assertIsNone(translation.venue_name_translation)


class TestVenueNameWithoutStreet(TestCase):
    @tag("location")
    def test_address_without_own_name_shows_the_street_once(self):
        from location.utility import format_exact_location_name

        self.assertEqual(
            format_exact_location_name(
                place_name="Rathausstraße",
                exact_address="Rathausstraße 1b",
                city="Allmendfeld",
                state="Hessen",
                country="Deutschland",
            ),
            "Rathausstraße 1b, Allmendfeld, Deutschland",
        )

    @tag("location")
    def test_venue_names_are_kept(self):
        from location.utility import venue_name_without_street

        self.assertEqual(venue_name_without_street("Café X", "Hauptstraße 1"), "Café X")
        self.assertEqual(venue_name_without_street("Haus", "Haus am See 3"), "Haus")
        self.assertEqual(venue_name_without_street("Hauptstraße", "Hauptstraße"), "")
        self.assertEqual(venue_name_without_street("Kölner Dom", ""), "Kölner Dom")

"""
Tests for location.hub_area and POST /api/hubs/<slug>/location_coverage/.

Locations are created through get_location() — the real save path — so they
use the stored axis convention, exactly like production data. The parity test
then checks that the coverage answer equals what the hub lists actually show.
"""

import copy
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from hubs.models import Hub
from hubs.views.hub_views import HubLocationCoverageThrottle
from location.hub_area import (
    HUB_VIEWBOX_CACHE_TIMEOUT,
    get_hub_viewbox,
    hub_viewbox_cache_key,
    location_hub_coverage,
)
from location.models import Location
from location.utility import get_location, get_multipolygon_from_geojson
from organization.models import Organization, Project, ProjectStatus
from organization.utility.project import apply_hub_filter


def _square(min_lon, min_lat, max_lon, max_lat):
    """GeoJSON polygon, lon/lat order, as providers return it."""
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [min_lon, min_lat],
                [max_lon, min_lat],
                [max_lon, max_lat],
                [min_lon, max_lat],
                [min_lon, min_lat],
            ]
        ],
    }


def _area(osm_id, name, polygon, lat, lon, country="Germany", osm_type="relation"):
    """
    A way/relation as the new autocomplete sends it: geometry not resolved yet
    ({type: None, coordinates: None}). Its real polygon comes from /lookup,
    mocked via POLYGONS below.
    """
    POLYGONS[(osm_type, str(osm_id))] = polygon
    return {
        "osm_id": osm_id,
        "osm_type": osm_type,
        "osm_class": "boundary",
        "osm_class_type": "administrative",
        "type": None,
        "geojson": {"type": None, "coordinates": None},
        "lat": str(lat),
        "lon": str(lon),
        "country": country,
        "name": f"{name}, {country}",
        "city": name,
        "display_name": f"{name}, {country}",
    }


def _node(osm_id, name, lat, lon, country="Germany"):
    return {
        "osm_id": osm_id,
        "osm_type": "node",
        "osm_class": "amenity",
        "osm_class_type": "cafe",
        "type": "Point",
        "geojson": {"type": "Point", "coordinates": [lon, lat]},
        "lat": str(lat),
        "lon": str(lon),
        "country": country,
        "name": f"{name}, {country}",
        "city": "",
        "display_name": f"{name}, {country}",
    }


POLYGONS = {}


def _fake_lookup(osm_id, osm_type):
    return copy.deepcopy(POLYGONS.get((osm_type, str(osm_id))))


ERLANGEN = _square(10.95, 49.55, 11.06, 49.64)
NUREMBERG = _square(11.00, 49.40, 11.20, 49.50)


LOOKUP = patch(
    "location.utility._fetch_geometry_from_provider", side_effect=_fake_lookup
)


class HubAreaTestBase(TestCase):
    def setUp(self):
        cache.clear()
        # Saving a Location queues a translation fetch over the network; not
        # what these tests are about.
        translations = patch("location.signals.fetch_and_create_location_translations")
        translations.start()
        self.addCleanup(translations.stop)
        with patch(
            "location.utility._fetch_geometry_from_provider", side_effect=_fake_lookup
        ):
            self.erlangen_object = _area(1001, "Erlangen", ERLANGEN, 49.5975, 11.0050)
            self.erlangen = get_location(copy.deepcopy(self.erlangen_object))
        self.hub = Hub.objects.create(
            name="Erlangen",
            url_slug="erlangen",
            hub_type=Hub.LOCATION_HUB_TYPE,
        )
        self.hub.location.add(self.erlangen)
        self.status = ProjectStatus.objects.create(
            name="active",
            name_de_translation="aktiv",
            has_end_date=False,
            has_start_date=False,
        )


@LOOKUP
class TestHubViewbox(HubAreaTestBase):
    def test_location_hub_viewbox_is_lon_lat_extent(self, _lookup):
        # Stored polygons are (lat, lon); the viewbox must come out lon/lat,
        # covering Erlangen — not a box somewhere in the Indian Ocean.
        self.assertEqual(get_hub_viewbox("erlangen"), "10.9500,49.5500,11.0600,49.6400")

    def test_subhub_without_location_uses_parent_area(self, _lookup):
        Hub.objects.create(
            name="Erlangen Energy",
            url_slug="erlangen_energy",
            hub_type=Hub.SECTOR_HUB_TYPE,
            parent_hub=self.hub,
        )
        self.assertEqual(
            get_hub_viewbox("erlangen_energy"), "10.9500,49.5500,11.0600,49.6400"
        )

    def test_custom_and_sector_hubs_are_not_restricted(self, _lookup):
        Hub.objects.create(name="C", url_slug="custom", hub_type=Hub.CUSTOM_HUB_TYPE)
        Hub.objects.create(name="S", url_slug="sector", hub_type=Hub.SECTOR_HUB_TYPE)
        self.assertEqual(get_hub_viewbox("custom"), "")
        self.assertEqual(get_hub_viewbox("sector"), "")

    def test_unknown_or_empty_hub_is_not_restricted(self, _lookup):
        self.assertEqual(get_hub_viewbox("does-not-exist"), "")
        self.assertEqual(get_hub_viewbox(""), "")

    def test_location_hub_without_polygon_is_not_restricted(self, _lookup):
        Hub.objects.create(
            name="Empty", url_slug="empty", hub_type=Hub.LOCATION_HUB_TYPE
        )
        self.assertEqual(get_hub_viewbox("empty"), "")


@LOOKUP
class TestHubViewboxCache(HubAreaTestBase):
    """
    The viewbox is cached per slug for an hour, and dropped as soon as the
    hub's area may have changed.
    """

    def setUp(self):
        super().setUp()
        # The class-level LOOKUP patch only covers the test methods.
        with patch(
            "location.utility._fetch_geometry_from_provider", side_effect=_fake_lookup
        ):
            self.nuremberg = get_location(
                _area(1002, "Nürnberg", NUREMBERG, 49.45, 11.08)
            )

    def _commit(self):
        # Invalidation runs on commit; TestCase never commits, so run the
        # callbacks of everything inside the block explicitly.
        return self.captureOnCommitCallbacks(execute=True)

    def test_second_call_hits_the_cache(self, _lookup):
        get_hub_viewbox("erlangen")
        with self.assertNumQueries(0):
            self.assertEqual(
                get_hub_viewbox("erlangen"), "10.9500,49.5500,11.0600,49.6400"
            )

    def test_entries_expire_after_an_hour(self, _lookup):
        with patch("location.hub_area.cache.set") as cache_set:
            get_hub_viewbox("erlangen")
        cache_set.assert_called_once_with(
            hub_viewbox_cache_key("erlangen"), "10.9500,49.5500,11.0600,49.6400", 3600
        )
        self.assertEqual(HUB_VIEWBOX_CACHE_TIMEOUT, 3600)

    def test_unrestricted_answers_are_cached_too(self, _lookup):
        Hub.objects.create(name="C", url_slug="custom", hub_type=Hub.CUSTOM_HUB_TYPE)
        get_hub_viewbox("custom")
        with self.assertNumQueries(0):
            self.assertEqual(get_hub_viewbox("custom"), "")

    def test_unknown_slugs_are_not_cached(self, _lookup):
        get_hub_viewbox("does-not-exist")
        self.assertIsNone(cache.get(hub_viewbox_cache_key("does-not-exist")))

    def test_invalidated_when_a_location_is_added_or_removed(self, _lookup):
        get_hub_viewbox("erlangen")
        with self._commit():
            self.hub.location.add(self.nuremberg)
        self.assertEqual(get_hub_viewbox("erlangen"), "10.9500,49.4000,11.2000,49.6400")
        with self._commit():
            self.hub.location.remove(self.nuremberg)
        self.assertEqual(get_hub_viewbox("erlangen"), "10.9500,49.5500,11.0600,49.6400")

    def test_invalidated_when_changed_from_the_location_side(self, _lookup):
        get_hub_viewbox("erlangen")
        with self._commit():
            self.nuremberg.hub_location.add(self.hub)
        self.assertEqual(get_hub_viewbox("erlangen"), "10.9500,49.4000,11.2000,49.6400")
        with self._commit():
            self.erlangen.hub_location.clear()
        self.assertEqual(get_hub_viewbox("erlangen"), "11.0000,49.4000,11.2000,49.5000")

    def test_invalidated_when_hub_locations_are_cleared(self, _lookup):
        get_hub_viewbox("erlangen")
        with self._commit():
            self.hub.location.clear()
        self.assertEqual(get_hub_viewbox("erlangen"), "")

    def test_subhub_invalidated_with_its_parent(self, _lookup):
        Hub.objects.create(
            name="Erlangen Energy",
            url_slug="erlangen_energy",
            hub_type=Hub.SECTOR_HUB_TYPE,
            parent_hub=self.hub,
        )
        get_hub_viewbox("erlangen_energy")
        with self._commit():
            self.hub.location.add(self.nuremberg)
        self.assertEqual(
            get_hub_viewbox("erlangen_energy"), "10.9500,49.4000,11.2000,49.6400"
        )

    def test_invalidated_when_the_hub_changes(self, _lookup):
        get_hub_viewbox("erlangen")
        with self._commit():
            self.hub.hub_type = Hub.CUSTOM_HUB_TYPE
            self.hub.save()
        self.assertEqual(get_hub_viewbox("erlangen"), "")

    def test_rename_drops_the_entry_under_the_old_slug(self, _lookup):
        get_hub_viewbox("erlangen")
        with self._commit():
            self.hub.url_slug = "erlangen_neu"
            self.hub.save()
        self.assertEqual(get_hub_viewbox("erlangen"), "")
        self.assertEqual(
            get_hub_viewbox("erlangen_neu"), "10.9500,49.5500,11.0600,49.6400"
        )

    def test_invalidated_when_a_hub_location_geometry_is_edited(self, _lookup):
        get_hub_viewbox("erlangen")
        with self._commit():
            self.erlangen.multi_polygon = get_multipolygon_from_geojson(NUREMBERG)
            self.erlangen.save()
        self.assertEqual(get_hub_viewbox("erlangen"), "11.0000,49.4000,11.2000,49.5000")

    def test_not_invalidated_before_commit(self, _lookup):
        # Deleting before the commit would let a concurrent request re-cache
        # the old area.
        get_hub_viewbox("erlangen")
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            self.hub.location.add(self.nuremberg)
            self.assertIsNotNone(cache.get(hub_viewbox_cache_key("erlangen")))
        self.assertEqual(len(callbacks), 1)


@LOOKUP
class TestCoverageParityWithHubLists(HubAreaTestBase):
    """
    The info text must say "outside" exactly when the hub's lists won't show the
    entity. For each case: the answer before the location exists, the answer
    once it's saved, apply_hub_filter (projects/events) and the organization
    list must all agree.
    """

    def _cases(self):
        return [
            ("cafe in Erlangen", _node(2001, "Café Erlangen", 49.60, 11.00), True),
            ("cafe in Berlin", _node(2002, "Café Berlin", 52.52, 13.40), False),
            (
                "district inside Erlangen",
                _area(
                    2003,
                    "Erlangen-Süd",
                    _square(11.00, 49.56, 11.03, 49.58),
                    49.57,
                    11.015,
                    osm_type="way",
                ),
                True,
            ),
            # A larger area counts as "in the hub" when its centre point lies in
            # the hub: both lists accept centre_point *or* multi_polygon being
            # covered.
            (
                "county centred in Erlangen",
                _area(
                    2004,
                    "Landkreis Erlangen-Höchstadt",
                    _square(10.80, 49.45, 11.20, 49.80),
                    49.60,
                    11.0,
                ),
                True,
            ),
            (
                "county overlapping Erlangen, centred outside",
                _area(
                    2007,
                    "Landkreis Forchheim",
                    _square(10.90, 49.60, 11.30, 49.90),
                    49.75,
                    11.10,
                ),
                False,
            ),
            (
                "German-named country matching the hub's",
                _node(2005, "Café Schlossplatz", 49.598, 11.004, country="Deutschland"),
                True,
            ),
            (
                "inside the polygon but another country",
                _node(2006, "Somewhere", 49.60, 11.00, country="France"),
                False,
            ),
        ]

    def _shown_on_hub_lists(self, loc, index):
        project = Project.objects.create(
            name=f"P{index}",
            url_slug=f"parity-project-{index}",
            is_active=True,
            status=self.status,
            loc=loc,
        )
        project_shown = apply_hub_filter(
            Project.objects.filter(id=project.id), "erlangen"
        ).exists()

        org = Organization.objects.create(
            name=f"O{index}", url_slug=f"parity-org-{index}", location=loc
        )
        response = self.client.get(
            reverse("organization:list-organizations-api-view"),
            {"hub": "erlangen"},
        )
        org_slugs = {o["url_slug"] for o in response.json()["results"]}
        return project_shown, org.url_slug in org_slugs

    def test_coverage_matches_project_and_organization_lists(self, _lookup):
        for index, (label, location_object, expected) in enumerate(self._cases()):
            with self.subTest(label):
                before_save = location_hub_coverage(
                    self.hub, copy.deepcopy(location_object)
                )
                loc = get_location(copy.deepcopy(location_object))
                after_save = location_hub_coverage(
                    self.hub, copy.deepcopy(location_object)
                )
                project_shown, org_shown = self._shown_on_hub_lists(loc, index)

                self.assertEqual(before_save, (True, expected))
                self.assertEqual(after_save, (True, expected))
                self.assertEqual(project_shown, expected)
                self.assertEqual(org_shown, expected)

    def test_hub_location_itself_is_covered(self, _lookup):
        self.assertEqual(
            location_hub_coverage(self.hub, copy.deepcopy(self.erlangen_object)),
            (True, True),
        )

    def test_global_is_outside(self, _lookup):
        self.assertEqual(
            location_hub_coverage(
                self.hub, {"type": "global", "osm_class": "global", "osm_id": -1}
            ),
            (True, False),
        )

    def test_non_location_hub_does_not_apply(self, _lookup):
        custom = Hub.objects.create(
            name="C", url_slug="custom", hub_type=Hub.CUSTOM_HUB_TYPE
        )
        self.assertEqual(
            location_hub_coverage(custom, _node(3001, "X", 49.6, 11.0)),
            (False, None),
        )

    def test_subhub_of_location_hub_uses_parent_area(self, _lookup):
        sub = Hub.objects.create(
            name="Erlangen Energy",
            url_slug="erlangen_energy",
            hub_type=Hub.SECTOR_HUB_TYPE,
            parent_hub=self.hub,
        )
        self.assertEqual(
            location_hub_coverage(sub, _node(3002, "In", 49.60, 11.00)), (True, True)
        )
        self.assertEqual(
            location_hub_coverage(sub, _node(3003, "Out", 52.52, 13.40)),
            (True, False),
        )

    def test_failed_lookup_falls_back_to_point_like_get_location(self, lookup):
        # Same degrade path as the save: no polygon → a point at lat/lon.
        lookup.side_effect = lambda osm_id, osm_type: None
        inside = _area(3004, "Unresolvable", ERLANGEN, 49.60, 11.00)
        outside = _area(3005, "Unresolvable 2", ERLANGEN, 52.52, 13.40)
        self.assertEqual(location_hub_coverage(self.hub, inside), (True, True))
        self.assertEqual(location_hub_coverage(self.hub, outside), (True, False))

    def test_existing_location_uses_db_geometry_without_lookup(self, lookup):
        location_object = _area(
            3006, "Known district", _square(11.00, 49.56, 11.03, 49.58), 49.57, 11.015
        )
        get_location(copy.deepcopy(location_object))
        lookup.reset_mock()

        self.assertEqual(location_hub_coverage(self.hub, location_object), (True, True))
        lookup.assert_not_called()


@LOOKUP
class TestLocationCoverageEndpoint(HubAreaTestBase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.user = User.objects.create_user(username="u", password="p")
        self.client.force_authenticate(self.user)
        self.url = reverse("hubs:hub-location-coverage", args=["erlangen"])

    def test_inside_and_outside(self, _lookup):
        inside = self.client.post(
            self.url, _node(4001, "In", 49.60, 11.00), format="json"
        )
        outside = self.client.post(
            self.url, _node(4002, "Out", 52.52, 13.40), format="json"
        )
        self.assertEqual(inside.status_code, status.HTTP_200_OK)
        self.assertEqual(inside.data, {"applies": True, "covered": True})
        self.assertEqual(outside.data, {"applies": True, "covered": False})

    def test_new_area_never_creates_a_location_row(self, lookup):
        count = Location.objects.count()
        response = self.client.post(
            self.url,
            _area(4003, "New county", _square(10.9, 49.6, 11.3, 49.9), 49.75, 11.1),
            format="json",
        )
        self.assertEqual(response.data, {"applies": True, "covered": False})
        self.assertEqual(Location.objects.count(), count)
        lookup.assert_called_once_with(4003, "relation")

    def test_non_location_hub(self, _lookup):
        Hub.objects.create(name="C", url_slug="custom", hub_type=Hub.CUSTOM_HUB_TYPE)
        response = self.client.post(
            reverse("hubs:hub-location-coverage", args=["custom"]),
            _node(4004, "X", 49.6, 11.0),
            format="json",
        )
        self.assertEqual(response.data, {"applies": False, "covered": None})

    def test_unknown_hub_is_404(self, _lookup):
        response = self.client.post(
            reverse("hubs:hub-location-coverage", args=["nope"]),
            _node(4005, "X", 49.6, 11.0),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_missing_coordinates_is_400(self, _lookup):
        response = self.client.post(self.url, {"osm_id": 1}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_geometry_that_cannot_be_built_is_400_not_500(self, _lookup):
        # E.g. malformed geojson, or a GEOS/GDAL error: the info text is purely
        # informational, so the frontend just shows nothing.
        with patch(
            "location.hub_area.build_location_geometry",
            side_effect=Exception("GEOS error"),
        ):
            response = self.client.post(
                self.url, _node(4007, "X", 49.6, 11.0), format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_line_geometry_from_lookup_is_checked_by_its_centre(self, lookup):
        # A street relation comes back from /lookup as MultiLineString; it used
        # to raise "Unsupported location type" (500).
        lookup.side_effect = lambda osm_id, osm_type: {
            "type": "MultiLineString",
            "coordinates": [[[11.0, 49.6], [11.01, 49.61]]],
        }
        inside = {**_area(4008, "Hauptstraße", ERLANGEN, 49.60, 11.00)}
        response = self.client.post(self.url, inside, format="json")
        self.assertEqual(response.data, {"applies": True, "covered": True})

    def test_global_is_accepted_without_coordinates(self, _lookup):
        response = self.client.post(
            self.url, {"type": "global", "osm_class": "global"}, format="json"
        )
        self.assertEqual(response.data, {"applies": True, "covered": False})

    def test_requires_authentication(self, _lookup):
        response = APIClient().post(
            self.url, _node(4006, "X", 49.6, 11.0), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_is_throttled(self, _lookup):
        with patch.object(HubLocationCoverageThrottle, "rate", "2/min"):
            codes = [
                self.client.post(
                    self.url, _node(4007, "X", 49.6, 11.0), format="json"
                ).status_code
                for _ in range(3)
            ]
        self.assertEqual(codes[-1], status.HTTP_429_TOO_MANY_REQUESTS)

    def _saved(self, location_object, slug):
        loc = get_location(copy.deepcopy(location_object))
        Project.objects.create(
            name=slug, url_slug=slug, is_active=True, status=self.status, loc=loc
        )
        Organization.objects.create(name=slug, url_slug=slug, location=loc)

    def test_saved_project_and_organization_on_edit_page_load(self, _lookup):
        self._saved(_node(4101, "In", 49.60, 11.00), "inside-entity")
        self._saved(_node(4102, "Out", 52.52, 13.40), "outside-entity")
        for entity_type in ("project", "organization"):
            with self.subTest(entity_type):
                inside = self.client.post(
                    self.url,
                    {"entity_type": entity_type, "entity_slug": "inside-entity"},
                    format="json",
                )
                outside = self.client.post(
                    self.url,
                    {"entity_type": entity_type, "entity_slug": "outside-entity"},
                    format="json",
                )
                self.assertEqual(inside.data, {"applies": True, "covered": True})
                self.assertEqual(outside.data, {"applies": True, "covered": False})

    def test_saved_entity_without_location(self, _lookup):
        Project.objects.create(
            name="n", url_slug="no-location", is_active=True, status=self.status
        )
        response = self.client.post(
            self.url,
            {"entity_type": "project", "entity_slug": "no-location"},
            format="json",
        )
        self.assertEqual(response.data, {"applies": True, "covered": None})

    def test_saved_entity_errors(self, _lookup):
        unknown = self.client.post(
            self.url,
            {"entity_type": "project", "entity_slug": "nope"},
            format="json",
        )
        bad_type = self.client.post(
            self.url, {"entity_type": "user", "entity_slug": "x"}, format="json"
        )
        self.assertEqual(unknown.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(bad_type.status_code, status.HTTP_400_BAD_REQUEST)

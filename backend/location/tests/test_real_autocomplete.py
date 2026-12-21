"""
MODE_AUTOCOMPLETE of the location proxy (LOCATIONIQ_REAL_AUTOCOMPLETE on):
LocationIQ /v1/autocomplete, normalized results, exclusion list, language and
hub viewbox handling, and the separate cache key space.

The MODE_SEARCH contract (toggle off) is covered in test_queue.py.
Spec: doc/spec/20261124_1205_issue_2245_locationiq_real_autocomplete.md
"""

import json
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from location.cache import lookup_key, normalize_query
from location.providers import (
    MODE_AUTOCOMPLETE,
    MODE_SEARCH,
    autocomplete_language,
    excluded_tag_param,
    fetch_results,
    is_excluded_result,
    normalize_autocomplete_result,
    resolve_mode,
)
from location.queue import LOCATIONIQ_LOOKUP_KEY_PREFIX
from location.tasks import fetch_autocomplete
from location.tests.test_queue import (
    _make_mock_redis,
    _set_locationiq_toggle,
    _set_real_autocomplete_toggle,
)

# Shaped like LocationIQ /v1/autocomplete results (see its API reference).
POTSDAM = {
    "place_id": "321",
    "osm_id": "62369",
    "osm_type": "relation",
    "lat": "52.4009",
    "lon": "13.0591",
    "class": "boundary",
    "type": "administrative",
    "display_name": "Potsdam, Brandenburg, Germany",
    "display_place": "Potsdam",
    "display_address": "Brandenburg, Germany",
    "address": {
        "name": "Potsdam",
        "city": "Potsdam",
        "state": "Brandenburg",
        "country": "Germany",
        "country_code": "de",
    },
}
CAFE = {
    "place_id": "654",
    "osm_id": "123456",
    "osm_type": "node",
    "lat": "52.5",
    "lon": "13.4",
    "class": "amenity",
    "type": "cafe",
    "display_name": "Café X, Oranienstraße 1, Berlin, Germany",
    "display_place": "Café X",
    "display_address": "Oranienstraße 1, Berlin, Germany",
    "address": {"name": "Café X", "road": "Oranienstraße", "city": "Berlin"},
}
COUNTRY = {
    "osm_id": "51477",
    "osm_type": "relation",
    "lat": "51.1",
    "lon": "10.4",
    "class": "boundary",
    "type": "administrative",
    "display_name": "Germany",
    "display_place": "Germany",
    "display_address": "",
    "address": {"name": "Germany", "country": "Germany"},
}


def _response(status_code, body):
    return MagicMock(status_code=status_code, json=lambda: body)


@override_settings(LOCATIONIQ_API_KEY="test-key")
class TestAutocompleteUpstreamCall(TestCase):
    def setUp(self):
        _set_locationiq_toggle(True)

    @patch("location.providers.requests.get")
    def test_calls_autocomplete_endpoint_with_spec_params(self, mock_get):
        mock_get.return_value = _response(200, [POTSDAM])

        fetch_results("Pots", "", "de", mode=MODE_AUTOCOMPLETE)

        url = mock_get.call_args[0][0]
        params = mock_get.call_args[1]["params"]
        self.assertEqual(url, "https://api.locationiq.com/v1/autocomplete")
        self.assertEqual(params["q"], "Pots")
        self.assertEqual(params["limit"], 10)
        self.assertEqual(params["dedupe"], 1)
        self.assertEqual(params["normalizecity"], 1)
        self.assertEqual(params["accept-language"], "de")
        self.assertEqual(params["tag"], excluded_tag_param())
        for not_supported in (
            "format",
            "addressdetails",
            "polygon_geojson",
            "polygon_threshold",
            "viewbox",
            "bounded",
            "countrycodes",
        ):
            self.assertNotIn(not_supported, params)

    @patch("location.providers.requests.get")
    def test_viewbox_is_sent_bounded(self, mock_get):
        mock_get.return_value = _response(200, [])
        viewbox = "10.9500,49.5500,11.0600,49.6400"

        fetch_results("Schloss", "", "de", mode=MODE_AUTOCOMPLETE, viewbox=viewbox)

        params = mock_get.call_args[1]["params"]
        self.assertEqual(params["viewbox"], viewbox)
        self.assertEqual(params["bounded"], 1)

    @patch("location.providers.requests.get")
    def test_countrycodes_passed_through(self, mock_get):
        # The Perth hub's UK-wide restriction (spec §3.2).
        mock_get.return_value = _response(200, [])
        fetch_results("Perth", "gb", "en", mode=MODE_AUTOCOMPLETE)
        self.assertEqual(mock_get.call_args[1]["params"]["countrycodes"], "gb")

    @patch("location.providers._try_nominatim")
    @patch("location.providers.requests.get")
    def test_404_is_no_matches_not_a_fallback(self, mock_get, mock_nominatim):
        mock_get.return_value = _response(404, {"error": "Unable to geocode"})

        results, provider = fetch_results("zzzqqq", "", "en", mode=MODE_AUTOCOMPLETE)

        self.assertEqual((results, provider), ([], "locationiq"))
        mock_nominatim.assert_not_called()

    @patch("location.providers.requests.get")
    def test_search_mode_still_calls_search_endpoint(self, mock_get):
        mock_get.return_value = _response(200, [])
        fetch_results("Berlin", "", "en", mode=MODE_SEARCH)
        self.assertEqual(
            mock_get.call_args[0][0], "https://us1.locationiq.com/v1/search"
        )
        self.assertIn("polygon_geojson", mock_get.call_args[1]["params"])


class TestNominatimFallbackInAutocompleteMode(TestCase):
    @override_settings(LOCATIONIQ_API_KEY="")
    @patch("location.providers._try_nominatim")
    def test_fallback_is_filtered_and_normalized(self, mock_nominatim):
        mock_nominatim.return_value = (
            [
                {
                    "osm_id": 1,
                    "osm_type": "relation",
                    "class": "waterway",
                    "type": "river",
                    "display_name": "Rhein, Germany",
                },
                {
                    "osm_id": 2,
                    "osm_type": "node",
                    "class": "natural",
                    "type": "peak",
                    "display_name": "Zugspitze, Germany",
                },
                {
                    "osm_id": 3,
                    "osm_type": "node",
                    "class": "railway",
                    "type": "station",
                    "lat": "51.3",
                    "lon": "9.4",
                    "display_name": "Kassel Hbf, Kassel, Hessen, Germany",
                    "address": {"railway": "Kassel Hbf", "city": "Kassel"},
                    "geojson": {"type": "Point", "coordinates": [9.4, 51.3]},
                },
            ],
            "nominatim",
        )

        results, provider = fetch_results(
            "Kassel", "", "de-DE,de;q=0.9", mode=MODE_AUTOCOMPLETE, viewbox="1,2,3,4"
        )

        self.assertEqual(provider, "nominatim")
        self.assertEqual([r["osm_id"] for r in results], [3])
        station = results[0]
        self.assertEqual(station["display_place"], "Kassel Hbf")
        self.assertEqual(station["display_address"], "Kassel, Hessen, Germany")
        self.assertEqual(station["source"], "autocomplete")
        # Same language and area restriction as the LocationIQ call would get.
        mock_nominatim.assert_called_once_with("Kassel", "", "de", "1,2,3,4")

    @override_settings(LOCATIONIQ_API_KEY="")
    @patch("location.providers._try_nominatim", return_value=(None, None))
    def test_both_providers_failing_is_none(self, _mock_nominatim):
        self.assertEqual(
            fetch_results("Kassel", "", "de", mode=MODE_AUTOCOMPLETE), (None, None)
        )


class TestExclusions(TestCase):
    def test_tag_param_excludes_terrain_water_and_lines_but_not_beaches(self):
        tags = excluded_tag_param().split(",")
        for excluded in (
            "!natural:peak",
            "!natural:water",
            "!waterway:*",
            "!water:*",
            "!railway:rail",
            "!aeroway:runway",
            "!man_made:pipeline",
        ):
            self.assertIn(excluded, tags)
        for kept in ("!natural:*", "!natural:beach", "!place:postcode"):
            self.assertNotIn(kept, tags)

    def test_is_excluded_result(self):
        excluded = [
            ("waterway", "river"),
            ("natural", "peak"),
            ("natural", "water"),
            # How LocationIQ actually returns the Bodensee.
            ("water", "lake"),
        ]
        kept = [
            ("natural", "beach"),
            ("railway", "station"),
            ("aeroway", "aerodrome"),
            ("man_made", "tower"),
            ("place", "postcode"),
            ("place", "isolated_dwelling"),
            ("boundary", "administrative"),
            ("amenity", "cafe"),
        ]
        for osm_class, osm_type in excluded:
            with self.subTest(f"{osm_class}:{osm_type}"):
                self.assertTrue(
                    is_excluded_result({"class": osm_class, "type": osm_type})
                )
        for osm_class, osm_type in kept:
            with self.subTest(f"{osm_class}:{osm_type}"):
                self.assertFalse(
                    is_excluded_result({"class": osm_class, "type": osm_type})
                )


class TestNormalization(TestCase):
    def test_node_gets_point_geometry(self):
        normalized = normalize_autocomplete_result(CAFE)
        self.assertEqual(
            normalized["geojson"], {"type": "Point", "coordinates": [13.4, 52.5]}
        )
        self.assertEqual(normalized["source"], "autocomplete")
        self.assertEqual(normalized["display_place"], "Café X")

    def test_way_and_relation_get_unresolved_marker(self):
        for osm_type in ("way", "relation"):
            with self.subTest(osm_type):
                normalized = normalize_autocomplete_result(
                    {**POTSDAM, "osm_type": osm_type}
                )
                self.assertEqual(
                    normalized["geojson"], {"type": None, "coordinates": None}
                )

    def test_does_not_mutate_input(self):
        normalize_autocomplete_result(POTSDAM)
        self.assertNotIn("geojson", POTSDAM)
        self.assertNotIn("source", POTSDAM)

    def test_country_keeps_empty_display_address(self):
        self.assertEqual(normalize_autocomplete_result(COUNTRY)["display_address"], "")


class TestLanguage(TestCase):
    def test_reduced_to_a_single_supported_code(self):
        self.assertEqual(autocomplete_language("de-DE,de;q=0.9,en;q=0.8"), "de")
        self.assertEqual(autocomplete_language("en-US,en;q=0.9"), "en")
        self.assertEqual(autocomplete_language("DE"), "de")
        self.assertEqual(autocomplete_language("fr-FR"), "en")
        self.assertEqual(autocomplete_language(""), "en")
        self.assertEqual(autocomplete_language(None), "en")


class TestCacheKeys(TestCase):
    def test_modes_never_share_keys(self):
        self.assertNotEqual(
            normalize_query("Berlin", "", "en", mode=MODE_SEARCH),
            normalize_query("Berlin", "", "en", mode=MODE_AUTOCOMPLETE),
        )

    def test_search_mode_key_is_unchanged(self):
        # Entries cached before this change stay valid in MODE_SEARCH.
        self.assertEqual(normalize_query("Berlin", "de", "en"), "berlin|de|en")

    def test_viewbox_is_part_of_the_key(self):
        a = normalize_query("Schloss", "", "de", MODE_AUTOCOMPLETE, "1,2,3,4")
        b = normalize_query("Schloss", "", "de", MODE_AUTOCOMPLETE, "5,6,7,8")
        same = normalize_query("Schloss", "", "de", MODE_AUTOCOMPLETE, "1,2,3,4")
        self.assertNotEqual(a, b)
        self.assertEqual(a, same)

    def test_languages_are_separate(self):
        self.assertNotEqual(
            normalize_query("Munich", "", "de", MODE_AUTOCOMPLETE),
            normalize_query("Munich", "", "en", MODE_AUTOCOMPLETE),
        )


class TestModeToggle(TestCase):
    def test_resolve_mode_follows_toggle(self):
        _set_real_autocomplete_toggle(True)
        self.assertEqual(resolve_mode(), MODE_AUTOCOMPLETE)
        _set_real_autocomplete_toggle(False)
        self.assertEqual(resolve_mode(), MODE_SEARCH)


@override_settings(RATELIMIT_ENABLE=False)
class TestAutocompleteView(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = reverse("location:location-autocomplete")
        _set_real_autocomplete_toggle(True)
        cache.clear()

    @patch("location.location_views.get_hub_viewbox", return_value="")
    @patch("location.location_views.fetch_autocomplete.apply_async")
    @patch("location.location_views.get_redis_conn")
    def test_dispatches_task_with_mode_and_page_language(
        self, mock_conn, mock_apply_async, _viewbox
    ):
        mock_conn.return_value = _make_mock_redis()

        response = self.client.get(
            self.url,
            {"q": "Pots", "accept-language": "de"},
            HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9",
        )

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        args = mock_apply_async.call_args[1]["args"]
        kwargs = mock_apply_async.call_args[1]["kwargs"]
        # The explicit page language wins over the browser header.
        self.assertEqual(args[2:], ["Pots", "", "de"])
        self.assertEqual(kwargs, {"mode": MODE_AUTOCOMPLETE, "viewbox": ""})
        self.assertEqual(
            args[0],
            lookup_key(normalize_query("Pots", "", "de", MODE_AUTOCOMPLETE, "")),
        )

    @patch("location.location_views.get_hub_viewbox", return_value="1,2,3,4")
    @patch("location.location_views.fetch_autocomplete.apply_async")
    @patch("location.location_views.get_redis_conn")
    def test_hub_param_resolves_to_viewbox(self, mock_conn, mock_apply_async, viewbox):
        mock_conn.return_value = _make_mock_redis()

        self.client.get(self.url, {"q": "Schloss", "hub": "erlangen"})

        viewbox.assert_called_once_with("erlangen")
        self.assertEqual(mock_apply_async.call_args[1]["kwargs"]["viewbox"], "1,2,3,4")

    @patch("location.location_views.get_redis_conn")
    def test_search_mode_entry_is_not_served_in_autocomplete_mode(self, mock_conn):
        mock_redis = _make_mock_redis()
        mock_conn.return_value = mock_redis
        legacy_key = f"{LOCATIONIQ_LOOKUP_KEY_PREFIX}berlin||en"
        mock_redis._store[legacy_key] = json.dumps(
            {
                "status": "done",
                "results": [{"display_name": "/search-shaped Berlin"}],
                "provider": "locationiq",
                "job_id": "j",
            }
        )

        with patch(
            "location.location_views.fetch_autocomplete.apply_async"
        ) as mock_apply_async:
            response = self.client.get(self.url, {"q": "Berlin"})

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        mock_apply_async.assert_called_once()

    @patch("location.location_views.get_hub_viewbox", return_value="")
    @patch("location.location_views.fetch_results")
    @patch(
        "location.location_views.fetch_autocomplete.apply_async",
        side_effect=Exception("broker down"),
    )
    @patch("location.location_views.get_redis_conn")
    def test_inline_fallback_keeps_mode(
        self, mock_conn, _mock_apply_async, mock_fetch, _viewbox
    ):
        mock_conn.return_value = _make_mock_redis()
        mock_fetch.return_value = ([normalize_autocomplete_result(CAFE)], "locationiq")

        response = self.client.get(self.url, {"q": "Café X", "accept-language": "en"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        mock_fetch.assert_called_once_with(
            "Café X", "", "en", mode=MODE_AUTOCOMPLETE, viewbox=""
        )
        self.assertEqual(response.data[0]["source"], "autocomplete")

    @patch("location.location_views.get_hub_viewbox")
    @patch("location.location_views.fetch_autocomplete.apply_async")
    @patch("location.location_views.get_redis_conn")
    def test_hub_param_ignored_in_search_mode(
        self, mock_conn, mock_apply_async, viewbox
    ):
        _set_real_autocomplete_toggle(False)
        mock_conn.return_value = _make_mock_redis()

        self.client.get(self.url, {"q": "Schloss", "hub": "erlangen"})

        viewbox.assert_not_called()
        self.assertEqual(
            mock_apply_async.call_args[1]["kwargs"],
            {"mode": MODE_SEARCH, "viewbox": ""},
        )


class TestFetchAutocompleteTaskModes(TestCase):
    @patch("location.tasks.log_autocomplete_request")
    @patch("location.tasks.fetch_results", return_value=([], "locationiq"))
    @patch("location.tasks.get_redis_conn")
    def test_mode_and_viewbox_passed_to_fetch(self, mock_conn, mock_fetch, _log):
        mock_conn.return_value = _make_mock_redis()
        fetch_autocomplete.run(
            "k", "j", "Pots", "", "de", mode=MODE_AUTOCOMPLETE, viewbox="1,2,3,4"
        )
        mock_fetch.assert_called_once_with(
            "Pots", "", "de", mode=MODE_AUTOCOMPLETE, viewbox="1,2,3,4"
        )

    @patch("location.tasks.log_autocomplete_request")
    @patch("location.tasks.fetch_results", return_value=([], "locationiq"))
    @patch("location.tasks.get_redis_conn")
    def test_messages_from_previous_version_default_to_search(
        self, mock_conn, mock_fetch, _log
    ):
        # Queued before the deploy with five positional args.
        mock_conn.return_value = _make_mock_redis()
        fetch_autocomplete.run("k", "j", "Berlin", "", "en")
        mock_fetch.assert_called_once_with(
            "Berlin", "", "en", mode=MODE_SEARCH, viewbox=""
        )

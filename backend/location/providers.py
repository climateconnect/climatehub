"""
Upstream geocoding providers for autocomplete.

Everything that knows *which* external service is called and how to read its
response lives here: the LocationIQ call, the Nominatim fallback, the toggle
and quota guards that decide whether LocationIQ is used at all, and the
geometry stripping applied to whatever comes back.

Nothing in here touches Redis — see `location.cache` for the result cache and
`location.queue` for the lookup rendezvous key contract.
"""

import logging
from datetime import datetime, timezone

import requests
from django.conf import settings

logger = logging.getLogger("django")

# Which upstream contract a lookup follows. Resolved once per request in the
# view (from the LOCATIONIQ_REAL_AUTOCOMPLETE toggle) and passed down to the
# Celery task, so a toggle flip between enqueue and fetch can't make a task
# write a result of one shape under the other mode's cache key.
MODE_SEARCH = "search"
MODE_AUTOCOMPLETE = "autocomplete"

# The only languages the UI is offered in. LocationIQ's /autocomplete accepts a
# single 2-letter code, so anything else falls back to English.
AUTOCOMPLETE_LANGUAGES = ("de", "en")
DEFAULT_AUTOCOMPLETE_LANGUAGE = "en"

# Marker on every result produced in MODE_AUTOCOMPLETE. The frontend renders by
# this marker rather than by its own (possibly stale) view of the toggle.
AUTOCOMPLETE_SOURCE_MARKER = "autocomplete"


def locationiq_real_autocomplete_enabled():
    """
    Whether the proxy uses LocationIQ's real /autocomplete endpoint
    (MODE_AUTOCOMPLETE) instead of /search (MODE_SEARCH).

    Independent of LOCATIONIQ_AUTOCOMPLETE, which decides whether the frontend
    goes through this proxy at all. Defaults to False: if the toggle can't be
    read, keep the /search behavior that is live in production.
    """
    from feature_toggles.utility import is_feature_enabled_for_current_environment

    return is_feature_enabled_for_current_environment(
        "LOCATIONIQ_REAL_AUTOCOMPLETE", default=False
    )


def resolve_mode():
    return MODE_AUTOCOMPLETE if locationiq_real_autocomplete_enabled() else MODE_SEARCH


def autocomplete_language(accept_language):
    """
    Reduce a language value ("de", "de-DE,de;q=0.9", "fr", "") to the single
    2-letter code /autocomplete accepts, restricted to the UI languages.
    """
    primary = (
        (accept_language or "")
        .split(",")[0]
        .split(";")[0]
        .split("-")[0]
        .strip()
        .lower()
    )
    return (
        primary if primary in AUTOCOMPLETE_LANGUAGES else DEFAULT_AUTOCOMPLETE_LANGUAGE
    )


def excluded_tag_param():
    """LOCATIONIQ_AUTOCOMPLETE_EXCLUDED_TAGS as LocationIQ's `tag` value."""
    return ",".join(f"!{tag}" for tag in settings.LOCATIONIQ_AUTOCOMPLETE_EXCLUDED_TAGS)


def is_excluded_result(entry):
    """
    Whether a result's class:type is on the exclusion list. Used for the
    Nominatim fallback, which has no `tag` parameter, so that it hides the same
    things LocationIQ does (rivers, peaks, …).
    """
    osm_class = entry.get("class") or entry.get("osm_class") or ""
    osm_type = entry.get("type") or entry.get("osm_class_type") or ""
    for tag in settings.LOCATIONIQ_AUTOCOMPLETE_EXCLUDED_TAGS:
        tag_class, _, tag_type = tag.partition(":")
        if osm_class == tag_class and tag_type in ("*", osm_type):
            return True
    return False


def _display_parts_from_display_name(entry):
    """
    Derive (display_place, display_address) for a /search-shaped result, which
    only has display_name. display_place is the place's own name, the rest of
    display_name is its context.
    """
    address = entry.get("address") or {}
    display_name = entry.get("display_name") or ""
    place = (
        address.get(entry.get("class") or "")
        or address.get(entry.get("type") or "")
        or entry.get("name")
        or display_name.split(",")[0].strip()
    )
    if display_name.startswith(place + ", "):
        rest = display_name[len(place) + 2 :]
    elif "," in display_name:
        rest = display_name.split(",", 1)[1].strip()
    else:
        rest = ""
    return place, rest


def _geometry_marker(entry):
    """
    /autocomplete returns no geometry. Give each result the geojson the save
    path understands (see location.utility.get_location):

    - nodes are points, so their geometry is complete: lat/lon.
    - ways and relations get {type: None, coordinates: None}: "geometry not
      resolved yet", which makes get_location() fetch the real polygon from
      /lookup before saving a new Location. Without this marker an absent
      geojson means "point", and every city would be saved as a point.
    """
    if entry.get("osm_type") in ("way", "relation"):
        return {"type": None, "coordinates": None}
    try:
        return {
            "type": "Point",
            "coordinates": [float(entry["lon"]), float(entry["lat"])],
        }
    except (KeyError, TypeError, ValueError):
        return {"type": None, "coordinates": None}


def normalize_autocomplete_result(entry):
    """
    Bring one result, from either provider, into the MODE_AUTOCOMPLETE response
    shape: display_place, display_address, a geojson the save path understands,
    and the source marker. Doesn't mutate the input.
    """
    normalized = dict(entry)
    if not normalized.get("display_place"):
        place, rest = _display_parts_from_display_name(normalized)
        normalized["display_place"] = place
        normalized.setdefault("display_address", rest)
    normalized.setdefault("display_address", "")
    if not isinstance(normalized.get("geojson"), dict):
        normalized["geojson"] = _geometry_marker(normalized)
    normalized["source"] = AUTOCOMPLETE_SOURCE_MARKER
    return normalized


def locationiq_autocomplete_enabled():
    """
    Whether the LocationIQ autocomplete path is switched on for this backend.

    When the LOCATIONIQ_AUTOCOMPLETE toggle is off the frontend calls Nominatim
    directly from the browser, so the proxy only ever sees requests from
    clients still running a cached JS bundle. Those keep working — they just
    get the Nominatim fallback instead of consuming paid LocationIQ quota.

    Defaults to False: if the toggle can't be read at all, degrade to the
    behaviour that was proven on master.

    **Flipping this toggle requires clearing the result cache.** Cache entries
    are provider-agnostic — `_serve_cached` returns any stored result whatever
    produced it — so entries fetched from Nominatim while the toggle was off go
    on being served for up to LOCATION_PROXY_MAX_CACHE_AGE_S after it is turned
    on. The hottest query prefixes are the most likely to be cached, so those
    are exactly the ones that would *not* reach LocationIQ, and both the
    provider mix in AutocompleteStatsView and the new hit-rate counters would
    misreport the first two days after a flip. See "Flipping the toggle" in
    doc/spec/20260804_1202_locationiq_feature_toggle_and_result_caching.md.
    """
    # Imported lazily so this module stays importable during app loading.
    from feature_toggles.utility import is_feature_enabled_for_current_environment

    return is_feature_enabled_for_current_environment(
        "LOCATIONIQ_AUTOCOMPLETE", default=False
    )


def _locationiq_daily_budget_exceeded():
    """
    IP-agnostic backstop: caps total LocationIQ calls per day regardless of
    who's sending them, independent of the per-second/per-IP rate limits.
    No-op unless LOCATIONIQ_DAILY_BUDGET is configured.
    """
    if not settings.LOCATIONIQ_DAILY_BUDGET:
        return False

    from location.models import AutocompletePeriodStats

    today_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    total_today = (
        AutocompletePeriodStats.objects.filter(
            period_type="day", period_key=today_key, provider="locationiq"
        )
        .values_list("total_requests", flat=True)
        .first()
    ) or 0
    return total_today >= settings.LOCATIONIQ_DAILY_BUDGET


def _locationiq_usable(q):
    """The guards shared by both LocationIQ endpoints."""
    if not locationiq_autocomplete_enabled():
        logger.debug(
            "LOCATIONIQ_AUTOCOMPLETE is off, serving %r from Nominatim instead", q
        )
        return False
    if not settings.LOCATIONIQ_API_KEY:
        return False
    if _locationiq_daily_budget_exceeded():
        logger.warning(
            "LocationIQ daily budget (%s) exceeded, skipping to Nominatim",
            settings.LOCATIONIQ_DAILY_BUDGET,
        )
        return False
    return True


def _get_locationiq(url, params, q):
    """
    Call one LocationIQ endpoint. Returns (results, "locationiq"), or
    (None, None) on a failure worth falling back to Nominatim for.
    """
    try:
        resp = requests.get(url, params=params, timeout=settings.LOCATIONIQ_TIMEOUT)
        if resp.status_code == 200:
            data = resp.json()
            # A valid-but-empty list is a real "no matches" result, not a
            # failure — only a non-list (or unexpected-status) body should
            # fall through to the Nominatim fallback.
            if isinstance(data, list):
                return data, "locationiq"
        elif resp.status_code == 404:
            # LocationIQ returns 404 "Unable to geocode" (not 200 + []) when a
            # query has zero matches — also a real "no matches" result, not a
            # provider failure worth falling back to Nominatim for.
            return [], "locationiq"
        logger.warning(
            "LocationIQ returned status %d for query '%s'", resp.status_code, q
        )
    except requests.RequestException as exc:
        logger.warning("LocationIQ request failed for query '%s': %s", q, exc)
    return None, None


def _try_locationiq_autocomplete(q, countrycodes, language, viewbox=""):
    """
    MODE_AUTOCOMPLETE: LocationIQ's real typeahead endpoint. `language` must
    already be a single 2-letter code (see autocomplete_language).
    """
    if not _locationiq_usable(q):
        return None, None
    params = {
        "key": settings.LOCATIONIQ_API_KEY,
        "q": q,
        "limit": settings.LOCATIONIQ_AUTOCOMPLETE_LIMIT,
        "dedupe": 1,
        "normalizecity": 1,
        "accept-language": language,
        "tag": excluded_tag_param(),
    }
    if countrycodes:
        params["countrycodes"] = countrycodes
    if viewbox:
        params["viewbox"] = viewbox
        params["bounded"] = 1
    return _get_locationiq(settings.LOCATIONIQ_AUTOCOMPLETE_URL, params, q)


def _try_locationiq(q, countrycodes, accept_language):
    """MODE_SEARCH: LocationIQ's Nominatim-compatible /search endpoint."""
    if not _locationiq_usable(q):
        return None, None
    params = {
        "key": settings.LOCATIONIQ_API_KEY,
        "q": q,
        "limit": 10,
        "accept-language": accept_language,
        "format": "json",
        "addressdetails": 1,
        "polygon_geojson": 1,
        "polygon_threshold": 0.001,
    }
    if countrycodes:
        params["countrycodes"] = countrycodes
    return _get_locationiq(settings.LOCATIONIQ_SEARCH_URL, params, q)


def _try_nominatim(q, countrycodes, accept_language, viewbox=""):
    if not settings.LOCATION_SERVICE_BASE_URL:
        logger.warning(
            "LOCATION_SERVICE_BASE_URL is not configured, skipping Nominatim fallback"
        )
        return None, None

    url = settings.LOCATION_SERVICE_BASE_URL + "/search"
    params = {
        "q": q,
        "format": "json",
        "addressdetails": 1,
        "polygon_geojson": 1,
        "polygon_threshold": 0.001,
    }
    if countrycodes:
        params["countrycodes"] = countrycodes
    if viewbox:
        # Nominatim takes the same lon/lat corner format as LocationIQ.
        params["viewbox"] = viewbox
        params["bounded"] = 1
    headers = {
        "User-Agent": settings.CUSTOM_USER_AGENT,
        "Accept-Language": accept_language,
    }
    try:
        resp = requests.get(
            url, params=params, headers=headers, timeout=settings.NOMINATIM_TIMEOUT
        )
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list):
                return data, "nominatim"
        logger.warning(
            "Nominatim fallback returned status %d for query '%s'",
            resp.status_code,
            q,
        )
    except requests.RequestException as exc:
        logger.warning("Nominatim fallback failed for query '%s': %s", q, exc)
    return None, None


def fetch_results(q, countrycodes, accept_language, mode=MODE_SEARCH, viewbox=""):
    """
    Resolve one autocomplete query upstream: LocationIQ first, Nominatim as
    fallback. Returns (results, provider), or (None, None) when both failed.

    An empty list is a real answer ("no matches") and is *not* retried on the
    other provider — only a genuine failure falls through.

    MODE_SEARCH is the behavior live before LOCATIONIQ_REAL_AUTOCOMPLETE and
    returns raw /search results (`viewbox` is ignored). MODE_AUTOCOMPLETE uses
    /autocomplete and returns normalized results (normalize_autocomplete_result);
    its Nominatim fallback still calls /search, but gets the same exclusion list
    and normalization, so the frontend sees one shape whichever provider answered.
    """
    if mode != MODE_AUTOCOMPLETE:
        results, provider = _try_locationiq(q, countrycodes, accept_language)
        if results is None:
            results, provider = _try_nominatim(q, countrycodes, accept_language)
        return results, provider

    language = autocomplete_language(accept_language)
    results, provider = _try_locationiq_autocomplete(q, countrycodes, language, viewbox)
    if results is None:
        results, provider = _try_nominatim(q, countrycodes, language, viewbox)
        if results is not None:
            results = [r for r in results if not is_excluded_result(r)]
    if results is None:
        return None, None
    return [normalize_autocomplete_result(r) for r in results], provider


def strip_geometry(results):
    """
    Drop bulky polygon coordinates from autocomplete results before they are
    cached and returned.

    We request `polygon_geojson=1` because the geometry is what ends up in
    Location.multi_polygon — but a single country/region polygon at
    polygon_threshold=0.001 can be megabytes, and autocomplete never *shows*
    the geometry, it only shows names. Caching those payloads in Redis (which
    is also the Celery broker and the Channels layer) is what makes this
    expensive.

    So we keep the geometry *type* and drop only the coordinates:

        {"type": "MultiPolygon", "coordinates": [[...huge...]]}
        ->  {"type": "MultiPolygon", "coordinates": None}

    The type is what the frontend needs (it drives Point-vs-area handling),
    and it is also the marker the backend uses later: when a location is
    saved for the first time, `location.utility.get_location()` sees the
    missing coordinates and re-fetches the real geometry from the provider by
    osm_id/osm_type, so the DB still gets the full polygon.

    Point geometries are left untouched — they are two floats, and keeping
    them avoids a pointless upstream lookup for the most common case.
    """
    if not results:
        return results

    stripped = []
    for entry in results:
        geojson = entry.get("geojson") if isinstance(entry, dict) else None
        if isinstance(geojson, dict) and geojson.get("type") != "Point":
            entry = {**entry, "geojson": {**geojson, "coordinates": None}}
        stripped.append(entry)
    return stripped

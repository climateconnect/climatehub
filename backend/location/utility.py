import json
import logging

import requests
from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.contrib.gis.geos import (
    GEOSGeometry,
    LinearRing,
    MultiPolygon,
    Point,
    Polygon,
)
from django.contrib.gis.measure import D
from rest_framework.exceptions import ValidationError

from location.models import Location, LocationTranslation

logger = logging.getLogger("django")


# Adapter: Converts a Django Location instance to a dict compatible with format_location_name
def location_obj_to_dict(location):
    """
    Converts a Django Location model instance to a dict with the structure expected by format_location_name.
    """
    # Compose a fake Nominatim-like dict
    address = {
        "city": location.city or "",
        "state": location.state or "",
        "country": location.country or "",
    }
    # Add more address fields if needed
    display_name = (
        location.display_name
        if hasattr(location, "display_name") and location.display_name
        else location.name
    )
    loc_type = getattr(location, "type", "administrative")
    return {
        "type": loc_type,
        "address": address,
        "display_name": display_name,
    }


def _build_location_name(first_part: str, middle_part: str, last_part: str) -> str:
    """
    Mirror of the frontend ``buildLocationName`` function in locationOperations.ts.
    Joins non-empty, non-duplicate parts with ", ".
    """
    parts = []
    if first_part:
        parts.append(first_part)
    show_middle = middle_part and middle_part != first_part and middle_part != last_part
    if show_middle:
        parts.append(middle_part)
    if last_part and last_part != first_part:
        parts.append(last_part)
    return ", ".join(parts)


def format_exact_location_name(
    place_name: str,
    exact_address: str,
    city: str,
    state: str,
    country: str,
    country_code: str = "",
) -> str:
    """
    Build the exact-location display name for a project location, mirroring
    the frontend's ``getDisplayLocationFromExactLocation`` logic.

    Args:
        place_name:    The specific venue / landmark name (stored on Location.place_name).
        exact_address: The street address (stored on Location.exact_address).
        city:          City name (translated if available).
        state:         State name. Used for MAP_STATE_AS_COUNTRY_CODES substitution
                       (e.g. "Scotland" replaces "United Kingdom" for GB locations).
                       Not otherwise included in the display string.
        country:       Country name (translated if available).
        country_code:  ISO country code (e.g. "gb"). When absent, inferred from ``country``
                       via MAP_COUNTRY_TO_CODE so that MAP_STATE_AS_COUNTRY_CODES can still
                       be applied without storing country_code on the Location model.

    Returns:
        A human-readable name such as "City Hall, Main Street 1, Berlin, Germany".
    """
    # Apply MAP_STATE_AS_COUNTRY_CODES: for certain countries (e.g. GB) show the
    # state (e.g. "Scotland") as the country part rather than the full country name.
    resolved_code = (country_code or MAP_COUNTRY_TO_CODE.get(country, "")).lower()
    display_country = (
        state if (resolved_code in MAP_STATE_AS_COUNTRY_CODES and state) else country
    )

    # Build "city, country" tail; omit city when it equals the place name
    if city and city != place_name:
        city_and_country = f"{city}, {display_country}" if display_country else city
    else:
        city_and_country = display_country or ""

    name = _build_location_name(
        venue_name_without_street(place_name, exact_address),
        exact_address or "",
        city_and_country,
    )
    return CUSTOM_NAME_MAPPINGS.get(name, name)


def venue_name_without_street(place_name, exact_address):
    """
    The venue's own name, or "" if it's only the street of `exact_address`:
    an address without a name of its own comes with its street as name
    ("Rathausstraße" for "Rathausstraße 1b"), which would otherwise be shown
    twice ("Rathausstraße, Rathausstraße 1b, …"). Mirrors the frontend's
    getVenueNameWithoutStreet.
    """
    place_name = (place_name or "").strip()
    street = (exact_address or "").strip()
    if place_name and street:
        # lower(), not casefold(): casefold turns "ß" into "ss", which shifts
        # the lengths the house-number check below relies on.
        if place_name.lower() == street.lower():
            return ""
        # "Rathausstraße 1b": the street plus a house number.
        prefix = place_name.lower() + " "
        rest = street[len(prefix) :]
        if street.lower().startswith(prefix) and rest[:1].isdigit():
            return ""
    return place_name


def get_translated_exact_location_name(location, language_code: str) -> str:
    """
    Return the exact-location display name for a project location: the
    translation's venue_name_translation when there is one (the venue's own
    name translated where OSM has it, "Cologne Cathedral, …"), otherwise built
    from place_name/exact_address and the translated city/country.

    Expects ``location.translate_location`` to be pre-fetched.
    Falls back to the untranslated Location fields when no translation is found.
    """
    city = location.city or ""
    state = location.state or ""
    country = location.country or ""
    # Derive country_code from the canonical (untranslated) country name so that
    # MAP_STATE_AS_COUNTRY_CODES can be applied even when country_code is not stored.
    country_code = MAP_COUNTRY_TO_CODE.get(country, "")

    if language_code:
        primary_tag = language_code.split("-")[0].lower()
        for translation in location.translate_location.all():
            if translation.language.language_code.lower() == primary_tag:
                if translation.venue_name_translation:
                    return translation.venue_name_translation
                city = translation.city_translation or city
                state = translation.state_translation or state
                country = translation.country_translation or country
                break

    return format_exact_location_name(
        place_name=location.place_name or "",
        exact_address=location.exact_address or "",
        city=city,
        state=state,
        country=country,
        country_code=country_code,
    )


def get_translated_location_name(location, language_code: str) -> str:
    """
    The name of a location as every page shows it, in the given language:
    for a venue (place_name/exact_address set) the venue name, exactly as
    the user saw it in the search field before saving ("Kölner Dom,
    Domkloster 4, Köln, Deutschland" / "Cologne Cathedral, …, Cologne,
    Germany", see get_translated_exact_location_name); for an area its
    translated name (get_translated_area_name).

    Expects ``location.translate_location`` to be pre-fetched.
    """
    if is_concrete_place(location):
        return get_translated_exact_location_name(location, language_code)
    return get_translated_area_name(location, language_code)


def get_translated_area_name(location, language_code: str) -> str:
    """
    Return the translated name_translation for a location in the given
    language_code. For a venue this is the surrounding area ("Mitte, Kassel,
    …"); pages show get_translated_location_name instead.

    Falls back to ``location.name`` when no translation exists for the
    requested language. That name is in the language the location was first
    saved in (the creator's page language), not necessarily English: the
    translations are created afterwards by a Celery task
    (``fetch_and_create_location_translations``), and until then the creator
    sees the location in their own language.

    Expects ``location.translate_location`` to be pre-fetched (via
    ``prefetch_related("translate_location__language")``) to avoid N+1 queries.
    """
    if language_code:
        # Normalise to the primary subtag, e.g. "de-DE" → "de"
        primary_tag = language_code.split("-")[0].lower()
        for translation in location.translate_location.all():
            if translation.language.language_code.lower() == primary_tag:
                if translation.name_translation:
                    return translation.name_translation
                break
    return location.name


def get_language_code_from_context(context: dict) -> str:
    """
    Extract the best language code from a DRF serializer context dict.

    Priority:
    1. ``request.LANGUAGE_CODE`` (set by Django's LocaleMiddleware)
    2. ``context["language_code"]``
    3. ``"en"`` as the final fallback
    """
    request = context.get("request") if context else None
    lang = getattr(request, "LANGUAGE_CODE", None) if request else None
    if lang:
        return lang
    lang = context.get("language_code") if context else None
    return lang or "en"


def format_translation_data(translation_data: dict) -> dict:
    formatted_data = {}
    formatted_data["address"] = {
        "city": translation_data.get("city_translation") or "",
        "state": translation_data.get("state_translation") or "",
        "country": translation_data.get("country_translation") or "",
    }

    formatted_data["display_name"] = translation_data.get("name_translation") or ""

    return formatted_data


def _osm_type_char(v):
    if v is None:
        return None
    mapping = {"relation": "R", "way": "W", "node": "N", "r": "R", "w": "W", "n": "N"}
    return mapping.get(str(v).lower())


def _has_non_empty_value(value):
    return value is not None and value != ""


def _geometry_was_stripped(location_object):
    """
    True if this payload carries a geometry *type* but no coordinates.

    That is the marker left by location.providers.strip_geometry(), which drops
    bulky polygons from autocomplete responses so they don't get cached in
    Redis. It means "the real geometry has to be fetched before saving", and
    is deliberately distinct from geojson being absent entirely — an absent
    geojson has always meant "treat as a point at lat/lon".
    """
    geojson = location_object.get("geojson")
    return isinstance(geojson, dict) and geojson.get("coordinates") is None


def _fetch_geometry_from_provider(osm_id, osm_type):
    """
    Fetch the full geometry for one OSM object, so Location.multi_polygon is
    stored at full fidelity even though autocomplete no longer ships polygons.

    Returns a geojson dict, or None if it can't be resolved (callers fall
    back to treating the location as a point).
    """
    osm_type_char = _osm_type_char(osm_type)
    if not _has_non_empty_value(osm_id) or not osm_type_char:
        return None

    base_url = settings.LOCATION_SERVICE_BASE_URL
    if not base_url:
        logger.warning("LOCATION_SERVICE_BASE_URL is not configured, skipping lookup")
        return None

    url = base_url + "/lookup"
    params = {
        "osm_ids": f"{osm_type_char}{osm_id}",
        "format": "json",
        "polygon_geojson": 1,
        "polygon_threshold": 0.001,
    }
    try:
        response = requests.get(
            url,
            params=params,
            headers={"User-Agent": settings.CUSTOM_USER_AGENT},
            timeout=10,
        )
        if response.status_code != 200:
            logger.warning(
                "Geometry lookup returned status %s for osm_ids=%s%s",
                response.status_code,
                osm_type_char,
                osm_id,
            )
            return None
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning(
            "Geometry lookup failed for osm_ids=%s%s: %s", osm_type_char, osm_id, exc
        )
        return None

    if not isinstance(data, list) or not data:
        return None
    geojson = data[0].get("geojson")
    if not isinstance(geojson, dict) or geojson.get("coordinates") is None:
        return None
    return geojson


def _has_osm_composite_key(location_object):
    return (
        _has_non_empty_value(location_object.get("osm_id"))
        and _has_non_empty_value(_osm_type_char(location_object.get("osm_type")))
        and _has_non_empty_value(location_object.get("osm_class"))
    )


def _get_newest_location_by_osm_composite(osm_id, osm_type, osm_class):
    return (
        Location.objects.filter(
            osm_id=osm_id,
            osm_type=_osm_type_char(osm_type),
            osm_class=osm_class,
        )
        .order_by("-id")
        .first()
    )


def _get_newest_location_by_osm_id_and_type(osm_id, osm_type):
    """Backward-compatible fallback when osm_class is not yet available."""
    return (
        Location.objects.filter(
            osm_id=osm_id,
            osm_type=_osm_type_char(osm_type),
        )
        .order_by("-id")
        .first()
    )


def _get_newest_location_by_place_id(place_id):
    if not _has_non_empty_value(place_id):
        return None
    return Location.objects.filter(place_id=place_id).order_by("-id").first()


def get_location(location_object, language_code=None):
    """
    The Location for what the user picked: an existing row (same OSM object),
    or a new one.

    With `language_code` (the page language of a create/edit page), the
    picked name is also stored as the location's translation in that
    language, if it has none yet (save_creator_location_translation). Both
    happen in one transaction: the translation task, queued when a new
    Location is committed (location.signals), then only fetches the other
    languages.
    """
    if not language_code:
        return _get_or_create_location(location_object)
    with transaction.atomic():
        location = _get_or_create_location(location_object)
        save_creator_location_translation(location, location_object, language_code)
    return location


def _get_or_create_location(location_object):
    if location_object.get("type") == "global":
        return get_global_location()

    # --- Try DB first (before validating required fields for creation) ---
    # This allows backward-compatible place_id-only requests to resolve
    # to an existing record even when OSM fields are not provided.
    has_osm_composite_key = _has_osm_composite_key(location_object)

    if has_osm_composite_key:
        # Migration note: OSM composite key is the primary, stable identifier.
        # If duplicates still exist for the same key, we always use the newest row.
        loc = _get_newest_location_by_osm_composite(
            osm_id=location_object.get("osm_id"),
            osm_type=location_object.get("osm_type"),
            osm_class=location_object.get("osm_class"),
        )
        if loc:
            return loc

    place_id = location_object.get("place_id")
    if _has_non_empty_value(place_id):
        logger.warning(
            "Using deprecated place_id lookup for location. place_id=%s", place_id
        )
        loc = _get_newest_location_by_place_id(place_id)
        if loc:
            return loc

    # Location not found in DB; validate required fields before creating a new record.
    required_params = [
        "country",
        "name",
        "type",
        "lon",
        "lat",
        "osm_id",
        "osm_type",
        "osm_class",
        "osm_class_type",
        "display_name",
    ]
    for param in required_params:
        if param not in location_object:
            raise ValidationError("Required parameter is missing:" + param)

    if not location_object.get("is_stub") and not has_osm_composite_key:
        raise ValidationError(
            "Required OSM composite key is missing: osm_id, osm_type, osm_class"
        )

    optional_attribute_names = ["city", "state", "place_name", "exact_address"]

    for attr in optional_attribute_names:
        location_object[attr] = location_object.get(attr, "")

    resolve_location_geometry(location_object)
    centre_point, multipolygon = build_location_geometry(location_object)

    loc = Location.objects.create(
        osm_id=location_object.get("osm_id"),
        osm_type=_osm_type_char(location_object.get("osm_type")),
        osm_class=location_object.get("osm_class"),
        osm_class_type=location_object.get("osm_class_type"),
        place_id=location_object.get("place_id"),
        city=location_object["city"],
        state=location_object["state"],
        place_name=location_object["place_name"],
        display_name=location_object.get("display_name"),
        exact_address=location_object["exact_address"],
        country=COUNTRY_NAME_TO_ENGLISH.get(
            location_object["country"], location_object["country"]
        ),
        name=location_object["name"],
        centre_point=centre_point,
        multi_polygon=multipolygon,
        is_formatted=True,
    )

    return loc


def resolve_location_geometry(location_object):
    """
    Make sure `location_object` carries a complete geometry, mutating it the
    way get_location() always has.

    Autocomplete responses ship geometry without coordinates: a type with
    coordinates=None from location.providers.strip_geometry, or type=None too
    for /autocomplete ways and relations ("not resolved yet", see
    location.providers._geometry_marker). This fetches the real thing from
    /lookup, and degrades to a point at lat/lon if that fails, rather than
    failing the user's save.
    """
    if not _geometry_was_stripped(location_object):
        return
    geojson = _fetch_geometry_from_provider(
        location_object.get("osm_id"), location_object.get("osm_type")
    )
    if geojson:
        location_object["geojson"] = geojson
        location_object["type"] = geojson["type"]
        location_object["coordinates"] = geojson["coordinates"]
    else:
        logger.warning(
            "Falling back to point geometry for osm_id=%s (%s) — polygon "
            "lookup failed",
            location_object.get("osm_id"),
            location_object.get("name"),
        )
        location_object["type"] = "Point"
        location_object["geojson"] = {
            "type": "Point",
            "coordinates": [
                float(location_object["lon"]),
                float(location_object["lat"]),
            ],
        }


def build_location_geometry(location_object):
    """
    Return (centre_point, multipolygon) exactly as get_location() stores them
    for a resolved `location_object` (see resolve_location_geometry).

    Note the stored axis order: points are Point(lat, lon) and polygons go
    through get_multipolygon_from_geojson, which swaps to (lat, lon) as well.
    Anything comparing geometry with stored Locations (hub coverage) must be
    built here so it uses the same order.

    Line geometries (streets, also street relations that /lookup returns as
    MultiLineString) are stored as their centre point, like a LineString always
    was. Any other geometry type (e.g. GeometryCollection) degrades to a point
    at lat/lon with a warning instead of failing the user's save: since the
    real autocomplete, every result type can be picked in every form.
    """
    location_type = location_object["type"]
    multipolygon = None
    if location_type == "Point":
        point = GEOSGeometry(json.dumps(location_object["geojson"]))
        coords = list(point)
        centre_point = Point(coords[1], coords[0])
    elif location_type in ("Polygon", "MultiPolygon"):
        multipolygon = get_multipolygon_from_geojson(location_object["geojson"])
        centre_point = _centre_point_from_lat_lon(location_object)
    else:
        if location_type not in ("LineString", "MultiLineString"):
            logger.warning(
                "Unsupported geometry type %r for osm_id=%s (%s), storing it as "
                "a point at lat/lon",
                location_type,
                location_object.get("osm_id"),
                location_object.get("name"),
            )
        centre_point = _centre_point_from_lat_lon(location_object)
    return centre_point, multipolygon


def _centre_point_from_lat_lon(location_object):
    # Stored axis order is (lat, lon), see build_location_geometry.
    return Point(float(location_object["lat"]), float(location_object["lon"]))


def get_multipolygon_from_geojson(geojson):
    geojson_str = geojson if isinstance(geojson, str) else json.dumps(geojson)
    input_polygon = GEOSGeometry(geojson_str)

    if isinstance(input_polygon, Polygon):
        return MultiPolygon(get_polygon_with_switched_coordinates(input_polygon))
    elif isinstance(input_polygon, MultiPolygon):
        polygons = list(input_polygon)
        switched_multipolygon = []
        for polygon in polygons:
            switched_polygon = get_polygon_with_switched_coordinates(polygon)
            switched_multipolygon.append(switched_polygon)
        return MultiPolygon(switched_multipolygon)
    else:
        raise Exception("PolygonInstanceNotFound: Wrong input")


def get_polygon_with_switched_coordinates(polygon):
    switched_poly = []
    linear_rings = list(polygon)
    for ring in linear_rings:
        switched_ring = []
        points = list(ring)
        for point in points:
            switched_point = (point[1], point[0])
            switched_ring.append(switched_point)
        switched_poly.append(LinearRing(switched_ring))

    return Polygon(*switched_poly)


# Commenter: Chris
# The code for formatting a location is the same code as in the frontend pythonized.
# The reason why we have it here as well is to format locations that we retrieved
# with direct requests from the backend to nominatim.
# This means changes made here or in the equivelant function in the frontend also need to
# be applied to the other function so they stay consistent
# This whole setup is less than ideal and should be changed in the future.


def format_location(location_string, already_loaded):
    if already_loaded:
        location_object = location_string
    else:
        if isinstance(location_string, dict):
            location_object = location_string
        else:
            location_object = json.loads(location_string)[0]
    location_name = format_location_name(location_object)
    return {
        "type": location_object["geojson"]["type"],
        "place_id": location_object["place_id"],
        "osm_id": location_object["osm_id"],
        "osm_type": _osm_type_char(location_object["osm_type"]),
        "osm_class": location_object["class"],
        "osm_class_type": location_object["type"],
        "name": location_name["name"],
        "display_name": location_object["display_name"],
        "city": location_name["city"],
        "state": location_name["state"],
        "country": location_name["country"],
        "geojson": location_object["geojson"],
        "coordinates": location_object["geojson"]["coordinates"],
        "lon": location_object["lon"],
        "lat": location_object["lat"],
    }


CUSTOM_NAME_MAPPINGS = {"Scotland (state), Scotland": "Scotland"}

# Maps localized country names to their English equivalents.
# Used when persisting locations so that hub filtering (which
# compares country strings) works consistently regardless of
# the UI language that was active when the location was saved.
COUNTRY_NAME_TO_ENGLISH = {
    "Deutschland": "Germany",
    "Vereinigtes Königreich": "United Kingdom",
}

# These country codes have states that should be shown as the location's "country" part
# because the actual country name is less meaningful for display (e.g. UK nations)
MAP_STATE_AS_COUNTRY_CODES = {"gb"}

# Reverse mapping: canonical English country name → ISO country code.
# Allows format_exact_location_name to apply MAP_STATE_AS_COUNTRY_CODES logic
# when country_code is not explicitly available (e.g. from stored Location fields).
MAP_COUNTRY_TO_CODE = {
    "United Kingdom": "gb",
}


# This function has an equivalent in backend/location/utility.py -> format_location_name
# We should consider using the same codebase for these
def translation_fields_from_nominatim(nominatim_result, autocomplete_naming=None):
    """
    The LocationTranslation fields for one Nominatim /lookup result in one
    language. Shared by the translation task and the rebuild_location_names
    command, so both always compute them the same way. name_translation is ""
    if no name can be built.
    """
    address = nominatim_result.get("address", {})
    return {
        "name_translation": format_location_name(
            nominatim_result, autocomplete_naming=autocomplete_naming
        ).get("name")
        or "",
        "city_translation": (
            address.get("city") or address.get("town") or address.get("village")
        ),
        "state_translation": address.get("state"),
        "country_translation": address.get("country"),
    }


# OSM classes of areas (country, city, village, district, postcode, ...).
# Mirrors the frontend's isConcretePlaceResult.
AREA_OSM_CLASSES = ("place", "boundary", "global")


def is_concrete_place(location):
    """
    A venue (café, station, street, address): place_name or exact_address is
    set, and it isn't an area. The class check matters for older rows: the
    legacy project/event form also filled place_name for villages and towns
    (class "place"), and those rows are shared with every other entity at
    that place, which must show the area name ("Fuldabrück, Landkreis
    Kassel, Deutschland"), not a venue-style one.
    """
    if (location.osm_class or "") in AREA_OSM_CLASSES:
        return False
    return bool(location.place_name or location.exact_address)


def translation_fields_for_location(
    location, nominatim_result, autocomplete_naming=None
):
    """
    The LocationTranslation fields for this location in one language
    (translation_fields_from_nominatim), plus, for a venue,
    venue_name_translation: the full venue name in that language, built like
    the project page builds it, "Cologne Cathedral, Domkloster 4, Cologne,
    Germany". name_translation stays the surrounding area, as it always was.
    For an area venue_name_translation is None.

    Pass a /lookup result requested with namedetails=1 to get the venue's own
    name translated (see localized_venue_name).
    """
    fields = translation_fields_from_nominatim(
        nominatim_result, autocomplete_naming=autocomplete_naming
    )
    fields["venue_name_translation"] = None
    if is_concrete_place(location):
        address = nominatim_result.get("address", {})
        fields["venue_name_translation"] = format_exact_location_name(
            place_name=localized_venue_name(location, nominatim_result),
            exact_address=location.exact_address or "",
            city=fields["city_translation"] or location.city or "",
            state=fields["state_translation"] or location.state or "",
            country=fields["country_translation"] or location.country or "",
            country_code=address.get("country_code", ""),
        )
    return fields


def localized_venue_name(location, nominatim_result):
    """
    The venue's own name in the language of this /lookup result, where OSM
    has one ("Kölner Dom" -> "Cologne Cathedral"), else location.place_name.

    Only if the stored place_name is one of the object's OSM names (name,
    name:de, name:en, ...): otherwise it wasn't taken from OSM and is kept.
    Needs a result requested with namedetails=1.
    """
    place_name = location.place_name or ""
    localized = (nominatim_result.get("name") or "").strip()
    osm_names = {
        str(value).strip()
        for value in (nominatim_result.get("namedetails") or {}).values()
        if value
    }
    if place_name and localized and place_name.strip() in osm_names:
        return localized
    return place_name


def save_creator_location_translation(location, location_object, language_code):
    """
    Store the location the user just picked as its translation in the page
    language, so the user sees exactly what they picked straight away, on
    every page including the edit pages, without waiting for the translation
    task. Never overwrites an existing translation: an existing location
    keeps the names it has, only a missing language is added.

    The name is the one the frontend built and showed in the search field.
    For a venue that's the venue name ("Kassel Hauptbahnhof,
    Franz-Ulrich-Straße, Kassel, Deutschland"), stored as
    venue_name_translation; its name_translation (the surrounding area, which
    the frontend doesn't know) is left empty and filled by the translation
    task. City, state and country are in the page language too, unlike
    Location.country, which is stored in English.
    """
    from climateconnect_api.models.language import Language

    if location is None or not isinstance(location_object, dict):
        return None
    if location_object.get("type") == "global" or location.osm_class == "global":
        return None
    name = (location_object.get("name") or "").strip()
    primary_tag = (language_code or "").split("-")[0].lower()
    if not name or not primary_tag:
        return None
    language = Language.objects.filter(language_code=primary_tag).first()
    if language is None:
        return None
    if LocationTranslation.objects.filter(
        location=location, language=language
    ).exists():
        return None
    try:
        with transaction.atomic():
            # Decided by the stored row (same OSM object and class as the
            # pick), so the translation matches how every page shows it.
            is_venue = is_concrete_place(location)
            return LocationTranslation.objects.create(
                location=location,
                language=language,
                name_translation=None if is_venue else name,
                venue_name_translation=name if is_venue else None,
                city_translation=location_object.get("city") or None,
                state_translation=location_object.get("state") or None,
                country_translation=location_object.get("country") or None,
            )
    except IntegrityError:
        # Created concurrently (another request): keep that one.
        return None


def format_location_name(location, autocomplete_naming=None):
    """
    Name, city, state and country for a Nominatim result.

    `autocomplete_naming` picks the naming rules: True for the real
    autocomplete's rules, False for the legacy ones. None (the default) follows
    the LOCATIONIQ_REAL_AUTOCOMPLETE toggle.
    """
    first_part_order = [
        "hamlet",
        "village",
        "town",
        "city_district",
        "suburb",
        "borough",
        "subdivision",
        "neighbourhood",
        "place",
        "city",
        "district",
        "municipality",
        "county",
        "state_district",
        "province",
        "state",
        "region",
    ]
    middle_part_order = [
        "city_district",
        "county",
        "district",
        "suburb",
        "borough",
        "subdivision",
        "neighbourhood",
        "town",
        "village",
    ]
    if is_country(location):
        return {
            "country": location["address"]["country"],
            "city": "",
            "state": "",
            "name": location["display_name"],
        }

    # With the real autocomplete, names follow the frontend's
    # getDisplayLocationFromAutocompleteArea (spec §1.1). Toggle off: unchanged.
    if autocomplete_naming is None:
        autocomplete_naming = _autocomplete_naming_enabled()
    if autocomplete_naming:
        # The neighbourhood a place is in before its borough, and a district
        # before the town it belongs to: Junkersdorf (suburb) rather than
        # Lindenthal (city_district) for "50858".
        first_part_order = [
            "hamlet",
            "village",
            "suburb",
            "city_district",
            *[
                key
                for key in first_part_order
                if key not in ("hamlet", "village", "suburb", "city_district")
            ],
        ]

    middle_part_suffixes = ["town", "city", "county", "state"]
    first_part = get_first_part(location["address"], first_part_order)
    last_part = (
        location["address"]["state"]
        if location["address"].get("country_code", "").lower()
        in MAP_STATE_AS_COUNTRY_CODES
        and location["address"].get("state")
        else location["address"].get("country", "")
    )
    # With the real autocomplete, like the frontend's builder: always look for
    # the next larger unit (legacy: only if the address has a district or
    # county key, so independent cities like Wiesbaden lost their state), and
    # skip a value that just repeats the place or the last part:
    # "Germersheim, Landkreis Germersheim, Deutschland" instead of
    # "Germersheim, Deutschland", "Wiesbaden, Hessen, Deutschland" instead of
    # "Wiesbaden, Deutschland". A state result's first part carries " (state)",
    # so its plain name counts as a repeat too.
    if autocomplete_naming:
        place = first_part.removesuffix(" (state)")
        middle_part = get_middle_part(
            location["address"],
            None,
            middle_part_suffixes,
            skip_values=(first_part, place, last_part),
        )
    else:
        middle_part = get_middle_part(
            location["address"], middle_part_order, middle_part_suffixes
        )
    # A district (a place inside a city or town of another name) also names
    # the state: "Junkersdorf, Köln, Nordrhein-Westfalen, Deutschland".
    settlement = location["address"].get("city") or location["address"].get("town")
    if (
        autocomplete_naming
        and first_part
        and settlement
        and settlement not in (first_part, last_part)
    ):
        name = build_district_location_name(
            first_part, settlement, location["address"].get("state"), last_part
        )
    else:
        name = build_location_name(first_part, middle_part, last_part)

    # For certain locations our automatic name generation doesn't work. In this case we
    # want to override the name with a custom one
    if name in CUSTOM_NAME_MAPPINGS:
        name = CUSTOM_NAME_MAPPINGS[name]
    return {
        "city": first_part,
        "state": location["address"].get("state") or middle_part,
        "country": location["address"].get("country", ""),
        "name": name,
    }


def build_district_location_name(district, city, state, last_part):
    """
    "district, city, state, country". The state is left out when it repeats
    the city (Berlin, Hamburg) or is already the last part (UK). Mirrors the
    frontend's buildDistrictLocationName.
    """
    include_state = state and state not in (city, last_part)
    parts = [district, city, state if include_state else "", last_part]
    return ", ".join(part for part in parts if part)


def build_location_name(first_part, middle_part, last_part):
    name_parts = []
    if first_part:
        name_parts.append(first_part)
    if middle_part and middle_part != first_part and middle_part != last_part:
        name_parts.append(middle_part)
    if last_part and (not first_part or last_part != first_part):
        name_parts.append(last_part)
    return ", ".join(name_parts)


def is_country(location):
    if location.get("addresstype") == "state":
        return False

    if location.get("type") == "administrative":
        # treat as country if the address contains only country info
        for key in location["address"].keys():
            if key not in ["country", "country_code"]:
                return False
        return True

    # short circuit if the address contains any information other than country and country code
    for key in location["address"].keys():
        if key not in ["country", "country_code"]:
            return False
    return True


def get_first_part(address, order):
    for loc_type_descriptor in order:
        if loc_type_descriptor in address.keys():
            if loc_type_descriptor == "state":
                return address[loc_type_descriptor] + " (state)"
            return address[loc_type_descriptor]
    return ""


def get_middle_part(address, order, suffixes, skip_values=()):
    """
    The middle part of a location name: the first `suffixes` value, if the
    address has any of the `order` keys at all (order=None: no such condition).
    Values in `skip_values` (e.g. the first and last part) are skipped in favour
    of the next suffix; with no skip_values this is the legacy behavior, where
    a repeated value is dropped later by build_location_name without being
    replaced.
    """
    if order is not None and not any(key in address for key in order):
        return ""
    for suffix in suffixes:
        value = address.get(suffix)
        if suffix in address and value not in skip_values:
            return value
    return ""


def _autocomplete_naming_enabled():
    """
    Names built with the real autocomplete's rules (see format_location_name):
    no repeated middle part, districts before boroughs and towns, and
    "district, city, state, country" for districts. Tied to
    LOCATIONIQ_REAL_AUTOCOMPLETE, so that with the toggle off the translated
    names stay exactly as on master (spec AC-25).
    """
    from location.providers import locationiq_real_autocomplete_enabled

    return locationiq_real_autocomplete_enabled()


# How long a failed outline lookup in _location_with_outline is remembered.
OUTLINE_MISS_CACHE_TTL = 24 * 60 * 60


def outline_miss_cache_key(osm_type, osm_id):
    return f"location:outline_miss:{_osm_type_char(osm_type)}{osm_id}"


def _location_with_outline(location):
    """
    For filtering by an area (an OSM relation: city, region, country), make
    sure its outline is used, not just its centre point.

    A relation's row can lack its outline: saved while the polygon lookup
    failed (it then degrades to a point, see resolve_location_geometry), or a
    second row for the same OSM object under another class (the old /search
    stored "boundary", the autocomplete "place"). Filtering by a point means
    "contains exactly this point", which finds almost nothing.

    So: prefer the newest row of the same OSM object (any class) that has an
    outline; if there's none, fetch the outline once from Nominatim and store
    it on this row. If that fails too, the row is returned as it is, and the
    miss is cached (OUTLINE_MISS_CACHE_TTL) so the list endpoints, which are
    open to anyone, don't ask Nominatim again on every request.
    """
    if (
        location is None
        or _osm_type_char(location.osm_type) != "R"
        or location.multi_polygon is not None
    ):
        return location
    with_outline = (
        Location.objects.filter(
            osm_id=location.osm_id,
            osm_type=location.osm_type,
            multi_polygon__isnull=False,
        )
        .order_by("-id")
        .first()
    )
    if with_outline is not None:
        return with_outline
    miss_key = outline_miss_cache_key(location.osm_type, location.osm_id)
    if cache.get(miss_key):
        return location
    geojson = _fetch_geometry_from_provider(location.osm_id, location.osm_type)
    if not geojson or geojson.get("type") not in ("Polygon", "MultiPolygon"):
        # Lookup failed, or the object has no area (e.g. a route relation).
        cache.set(miss_key, True, OUTLINE_MISS_CACHE_TTL)
        return location
    try:
        location.multi_polygon = get_multipolygon_from_geojson(geojson)
    except Exception as exc:  # malformed geometry: keep filtering by the point
        logger.warning(
            "Could not store the outline of osm_id=%s for filtering: %s",
            location.osm_id,
            exc,
        )
        location.multi_polygon = None
        cache.set(miss_key, True, OUTLINE_MISS_CACHE_TTL)
        return location
    # save() (not update()) so hubs using this location refresh their area.
    location.save(update_fields=["multi_polygon"])
    logger.info("Stored the missing outline of osm_id=%s", location.osm_id)
    return location


def get_location_with_range(query_params):
    filter_place_id = query_params.get("place_id")
    filter_osm_type = query_params.get("osm_type")
    filter_osm_id = query_params.get("osm_id")
    filter_osm_class = query_params.get("osm_class")

    location = None
    if (
        _has_non_empty_value(filter_osm_id)
        and _has_non_empty_value(filter_osm_type)
        and _has_non_empty_value(filter_osm_class)
    ):
        location = _get_newest_location_by_osm_composite(
            osm_id=filter_osm_id,
            osm_type=filter_osm_type,
            osm_class=filter_osm_class,
        )

    if (
        not location
        and _has_non_empty_value(filter_osm_id)
        and _has_non_empty_value(filter_osm_type)
    ):
        # Backward-compatible fallback for requests without osm_class.
        location = _get_newest_location_by_osm_id_and_type(
            filter_osm_id, filter_osm_type
        )

    if not location and _has_non_empty_value(filter_place_id):
        logger.warning(
            "Using deprecated place_id lookup in location range filter. place_id=%s",
            filter_place_id,
        )
        location = _get_newest_location_by_place_id(filter_place_id)

    # shrink polygon by 1 meter to exclude places that share a border
    # Example: Don't show projects from the USA when searching for Mexico
    distance = -1  # distance in meter
    buffer_width = distance / 40000000.0 * 360.0

    normalized_osm_type = _osm_type_char(filter_osm_type)

    if not location:
        if not _has_non_empty_value(filter_osm_id) or not _has_non_empty_value(
            normalized_osm_type
        ):
            logger.warning(
                "Deprecated or missing location lookup parameters: osm_id and osm_type are required. "
                "Received osm_id=%s, osm_type=%s.",
                filter_osm_id,
                filter_osm_type,
            )
            raise ValidationError(
                "Missing required location lookup parameters: osm_id and osm_type are required."
            )

        if not settings.LOCATION_SERVICE_BASE_URL:
            logger.error(
                "LOCATION_SERVICE_BASE_URL is not configured, cannot look up osm_id=%s",
                filter_osm_id,
            )
            raise ValidationError("Upstream location service is unavailable.")

        url_root = settings.LOCATION_SERVICE_BASE_URL + "/lookup?osm_ids="

        # Append osm_id to first letter of osm_type as uppercase letter
        osm_id_param = normalized_osm_type + str(filter_osm_id)
        params = "&format=json&addressdetails=1&polygon_geojson=1&accept-language=en-US,en;q=0.9&polygon_threshold=0.001"
        url = url_root + osm_id_param + params
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        try:
            response = requests.get(url, headers=headers, timeout=5)
        except requests.RequestException as exc:
            raise ValidationError(
                f"Error while fetching location from upstream service: {exc}"
            ) from exc
        if response.status_code == 200:
            try:
                data = json.loads(response.text)
            except ValueError as exc:
                raise ValidationError(
                    "Invalid JSON response from upstream location service."
                ) from exc
            if not isinstance(data, list) or not data:
                raise ValidationError(
                    f"Location not found in upstream service for osm_id={filter_osm_id}, osm_type={normalized_osm_type}"
                )
            location_object = data[0]
        else:
            logger.error(
                "Error while fetching location: " + "\nresponse:" + response.text
            )

            # try to use the location within the query params (provided by the client via the post request)
            # as a backup if the location could not be fetched from the api
            if "location" not in query_params:
                raise ValidationError(
                    f"Error while fetching location and no backup option: {response.status_code} | "
                    + response.text
                )

            location_object = query_params.get("location")

        location = get_location(format_location(location_object, False))
        is_area = normalized_osm_type == "R" and location.multi_polygon is not None
        location_in_db = (
            location.multi_polygon.buffer(buffer_width)
            if is_area
            else location.centre_point
        )
    else:
        location = _location_with_outline(location)
        # For place_id-only requests normalized_osm_type may be None;
        # fall back to the resolved location's own osm_type.
        effective_osm_type = normalized_osm_type or location.osm_type
        is_area = effective_osm_type == "R" and location.multi_polygon is not None
        location_in_db = (
            location.multi_polygon.buffer(buffer_width)
            if is_area
            else location.centre_point
        )
    radius = 0
    if "radius" in query_params:
        radius_value = query_params.get("radius")
        radius = D(km=radius_value)
    return {
        "location": location_in_db,
        "radius": radius,
        "country": location.country,
        "name": location.name,
    }


def get_global_location():
    # The data migration 0018 ensures the existing "Global" row already has these
    # synthetic OSM fields populated, so get_or_create will find it rather than
    # create a duplicate.
    global_location, _ = Location.objects.get_or_create(
        osm_id=-1,
        osm_type="R",
        osm_class="global",
        defaults={
            "name": "Global",
            "city": "global",
            "country": "global",
            "display_name": "Global",
            "osm_class_type": "global",
            "place_id": 1,
            "is_formatted": True,
        },
    )
    return global_location

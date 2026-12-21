"""
Location hubs and the location search.

Two things, both derived from a location hub's area (the union of its
`Hub.location` polygons):

- `get_hub_viewbox`: the bounding box sent to the autocomplete provider so a
  hub's *filter* only suggests places in the hub (spec §3.1).
- `location_hub_coverage`: whether an entity with a given location will be
  listed on the hub's pages, for the "outside the hub" info text in create/edit
  forms (spec §3.3). It mirrors the predicate of the hub lists exactly —
  `organization.utility.project.apply_hub_filter` (projects/events) and the
  hub branch of `ListOrganizationsAPIView` (organizations):

      loc.country == hub_locations.first().country
      AND (loc is one of the hub's locations
           OR loc.centre_point is covered by the union of the hub polygons
           OR loc.multi_polygon is covered by that union)

  applied for the hub and, for a sub-hub, its parent. A parity test keeps the
  two in sync (location/tests/test_hub_area.py).

Spec: doc/spec/20261124_1205_issue_2245_locationiq_real_autocomplete.md
"""

import copy
import logging

from django.contrib.gis.db.models import GeometryField
from django.core.cache import cache
from django.contrib.gis.db.models import Union as GISUnion
from django.db import connection
from django.db.models import Q
from django.db.models.functions import Cast

from location.models import Location
from location.utility import (
    COUNTRY_NAME_TO_ENGLISH,
    _get_newest_location_by_osm_composite,
    _has_osm_composite_key,
    build_location_geometry,
    resolve_location_geometry,
)

logger = logging.getLogger("django")

# Stored geometries use SRID 4326 (geography columns).
_SRID = 4326


def _location_hub_chain(hub):
    """
    The location hubs whose area restricts `hub`'s lists: the hub itself and,
    for a sub-hub, its parent — each only if it is a location hub. Same order
    and rule as apply_hub_filter.
    """
    from hubs.models.hub import Hub

    chain = [hub]
    if hub.parent_hub:
        chain.append(hub.parent_hub)
    return [h for h in chain if h.hub_type == Hub.LOCATION_HUB_TYPE]


def _hub_area_union(hub):
    """
    Union of the hub's location polygons, computed exactly as the hub lists do
    (multi_polygon cast to geometry, then aggregated). None if no polygons.
    """
    return hub.location.annotate(
        geom_as_geometry=Cast("multi_polygon", GeometryField())
    ).aggregate(combined=GISUnion("geom_as_geometry"))["combined"]


# The viewbox is resolved on every autocomplete request of a hub filter (each
# keystroke and each 202 poll, cache hits included), but hub areas almost never
# change. So it's cached per slug: invalidated when a hub's locations, the hub
# itself or one of its locations change (location.signals), and expired after
# an hour as a safety net for any change that bypasses those signals.
HUB_VIEWBOX_CACHE_TIMEOUT = 3600  # seconds
HUB_VIEWBOX_CACHE_KEY_PREFIX = "location:hub_viewbox:"


def hub_viewbox_cache_key(url_slug):
    return f"{HUB_VIEWBOX_CACHE_KEY_PREFIX}{url_slug}"


def invalidate_hub_viewbox(hubs):
    """
    Drop the cached viewbox of each hub in `hubs` and of their sub-hubs, which
    fall back to their parent's area.
    """
    from hubs.models.hub import Hub

    hub_ids = {hub.pk for hub in hubs if hub.pk is not None}
    slugs = {hub.url_slug for hub in hubs if hub.url_slug}
    if hub_ids:
        slugs.update(
            Hub.objects.filter(parent_hub_id__in=hub_ids).values_list(
                "url_slug", flat=True
            )
        )
    if slugs:
        cache.delete_many([hub_viewbox_cache_key(slug) for slug in slugs])


def get_hub_viewbox(url_slug):
    """
    LocationIQ/Nominatim `viewbox` ("min_lon,min_lat,max_lon,max_lat") for a
    location hub's area, or "" when the search shouldn't be restricted:
    unknown hub, not a location hub (nor a sub-hub of one), or no polygons.

    A sub-hub without polygons of its own uses its parent's area.

    Cached per slug, see HUB_VIEWBOX_CACHE_TIMEOUT. Unknown slugs aren't
    cached: the `hub` param comes from an AllowAny endpoint, and caching
    arbitrary values would let anyone fill the cache.
    """
    from hubs.models.hub import Hub

    if not url_slug:
        return ""
    key = hub_viewbox_cache_key(url_slug)
    cached = cache.get(key)
    if cached is not None:
        return cached
    hub = Hub.objects.select_related("parent_hub").filter(url_slug=url_slug).first()
    if not hub:
        return ""
    viewbox = _compute_hub_viewbox(hub)
    cache.set(key, viewbox, HUB_VIEWBOX_CACHE_TIMEOUT)
    return viewbox


def _compute_hub_viewbox(hub):
    """
    The uncached get_hub_viewbox for a resolved hub.

    Stored polygons have their axes swapped to (lat, lon) — see
    location.utility.get_multipolygon_from_geojson — so the extent comes back
    as (min_lat, min_lon, max_lat, max_lon) and is swapped back here.
    """
    for current_hub in _location_hub_chain(hub):
        area = _hub_area_union(current_hub)
        if area is None or area.empty:
            continue
        min_lat, min_lon, max_lat, max_lon = area.extent
        # Rounded so the cache key is stable; 4 decimals is ~10m.
        return ",".join(
            f"{value:.4f}" for value in (min_lon, min_lat, max_lon, max_lat)
        )
    if _location_hub_chain(hub):
        logger.warning(
            "Location hub %r has no polygon geometry; location search is not "
            "restricted to it",
            hub.url_slug,
        )
    return ""


def _covered_in_db(geometry_sql, params, area):
    """ST_CoveredBy on geography, the operation the hub lists' filters run."""
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT ST_CoveredBy({geometry_sql}, ST_GeogFromText(%s))",
            [*params, area.ewkt],
        )
        return bool(cursor.fetchone()[0])


def _existing_location_covered(location, hub_locations, area):
    if location.id in set(hub_locations.values_list("id", flat=True)):
        return True
    if area is None:
        return False
    return (
        Location.objects.filter(id=location.id)
        .filter(Q(centre_point__coveredby=area) | Q(multi_polygon__coveredby=area))
        .exists()
    )


def _new_geometry_covered(centre_point, multipolygon, area):
    if area is None:
        return False
    for geometry in (centre_point, multipolygon):
        if geometry is None:
            continue
        geometry.srid = _SRID
        if _covered_in_db("ST_GeogFromText(%s)", [geometry.ewkt], area):
            return True
    return False


def _resolve_unsaved_geometry(location_object):
    """
    (centre_point, multipolygon) for a location that has no Location row yet,
    built exactly as get_location() would before saving it. Works on a copy:
    nothing is saved.
    """
    data = copy.deepcopy(location_object)
    if not isinstance(data.get("geojson"), dict):
        # Legacy payloads without geojson have always meant "a point".
        data["geojson"] = {
            "type": "Point",
            "coordinates": [float(data["lon"]), float(data["lat"])],
        }
        data["type"] = "Point"
    elif data.get("type") is None:
        data["type"] = data["geojson"].get("type")
    resolve_location_geometry(data)
    return build_location_geometry(data)


def is_global_location(location_object):
    return (
        location_object.get("type") == "global"
        or location_object.get("osm_class") == "global"
        or location_object.get("class") == "global"
    )


def _coverage(chain, existing=None, country="", centre_point=None, multipolygon=None):
    """The hub lists' predicate, for a saved Location or unsaved geometry."""
    for current_hub in chain:
        hub_locations = current_hub.location.all()
        if not hub_locations.exists():
            # The lists show nothing at all for such a hub.
            return False
        if country != hub_locations.first().country:
            return False
        area = _hub_area_union(current_hub)
        if existing is not None:
            covered = _existing_location_covered(existing, hub_locations, area)
        else:
            covered = _new_geometry_covered(centre_point, multipolygon, area)
        if not covered:
            return False
    return True


def location_hub_coverage(hub, location_object):
    """
    Whether an entity located at `location_object` is listed on `hub`'s pages.

    Returns (applies, covered):
    - applies: False when neither the hub nor its parent is a location hub —
      then location doesn't decide anything and covered is None.
    - covered: the hub lists' predicate (see module docstring).

    `location_object` is what the frontend sends to the save endpoints
    (parseLocation): osm_id/osm_type/osm_class, lat/lon, country, geojson.
    An existing Location (same OSM composite key) is evaluated from the DB;
    otherwise its geometry is built like get_location() would, without
    creating a row. Raises KeyError/ValueError for unusable payloads.
    """
    chain = _location_hub_chain(hub)
    if not chain:
        return False, None
    if is_global_location(location_object):
        return True, False

    existing = None
    if _has_osm_composite_key(location_object):
        existing = _get_newest_location_by_osm_composite(
            location_object.get("osm_id"),
            location_object.get("osm_type"),
            location_object.get("osm_class"),
        )
    if existing is not None:
        return True, _coverage(chain, existing=existing, country=existing.country)

    raw_country = location_object.get("country") or ""
    centre_point, multipolygon = _resolve_unsaved_geometry(location_object)
    return True, _coverage(
        chain,
        country=COUNTRY_NAME_TO_ENGLISH.get(raw_country, raw_country),
        centre_point=centre_point,
        multipolygon=multipolygon,
    )


def saved_location_hub_coverage(hub, location):
    """
    location_hub_coverage for a Location that is already saved — e.g. the
    stored location of the project or organization an edit page shows, whose
    edit API only returns the location's name. `location` may be None (entity
    without a location): then covered is None and no info text is shown.
    """
    chain = _location_hub_chain(hub)
    if not chain:
        return False, None
    if location is None:
        return True, None
    return True, _coverage(chain, existing=location, country=location.country)

import logging

from rest_framework.generics import ListAPIView
from django.db.models import Q
from hubs.serializers.hub import (
    HubAmbassadorSerializer,
    HubSerializer,
    HubStubSerializer,
    HubSupporterSerializer,
    HubThemeSerializer,
)
from hubs.models.hub import Hub, HubSupporter
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import UserRateThrottle

from location.hub_area import (
    is_global_location,
    location_hub_coverage,
    saved_location_hub_coverage,
)
from organization.models import Organization, Project
from rest_framework.response import Response
from rest_framework import status

logger = logging.getLogger("django")


class HubAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, url_slug):
        try:
            hub = Hub.objects.get(url_slug=str(url_slug))
        except Hub.DoesNotExist:
            return Response(
                {"message": "Hub not found: {}".format(url_slug)},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = HubSerializer(hub, many=False)
        return Response(serializer.data, status=status.HTTP_200_OK)


class LinkedHubsAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, url_slug):
        try:
            hub = Hub.objects.get(url_slug=str(url_slug))
        except Hub.DoesNotExist:
            return Response(
                {"message": "Hub not found: {}".format(url_slug)},
                status=status.HTTP_404_NOT_FOUND,
            )

        # parent:
        parent = hub.parent_hub
        parent_serializer = HubStubSerializer(
            parent, many=False, context={"request": request}
        )

        # children:
        children = Hub.objects.filter(parent_hub=hub)
        child_serializers = HubStubSerializer(
            children, many=True, context={"request": request}
        )

        # combine all linked hubs
        linked_hubs = {
            "siblings": [],
            "parent": parent_serializer.data if parent else None,
            "children": child_serializers.data,
        }
        # print(child_serializers.data)

        # siblings:
        if hub.parent_hub:
            siblings = Hub.objects.filter(parent_hub=hub.parent_hub).exclude(
                url_slug=hub.url_slug
            )
            sibling_serializers = HubStubSerializer(
                siblings, many=True, context={"request": request}
            )
            linked_hubs["siblings"] = sibling_serializers.data
        return Response(linked_hubs, status=status.HTTP_200_OK)


class HubAmbassadorAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, url_slug):
        try:
            hub = Hub.objects.get(url_slug=str(url_slug))
        except Hub.DoesNotExist:
            return Response(
                {"message": "Hub not found: {}".format(url_slug)},
                status=status.HTTP_404_NOT_FOUND,
            )
        # themes should be inherited from parent hubs

        ambassador = hub.ambassador_hub.first()

        if ambassador is None and hub.parent_hub:
            ambassador = hub.parent_hub.ambassador_hub.first()

        # "if ambassador" does not suffice, because ambassador_hub is
        # a foreign key. Therefore, hub.ambassador_hub will not be None
        # but 'hubs.HubAmbassador.None'
        if ambassador and hasattr(ambassador, "title"):
            serializer = HubAmbassadorSerializer(ambassador, many=False)
            return Response(serializer.data, status=status.HTTP_200_OK)
        else:
            return Response(None, status=status.HTTP_404_NOT_FOUND)


class ListHubsView(ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = HubStubSerializer

    def get_queryset(self):
        return Hub.objects.filter(
            Q(parent_hub__isnull=True) & Q(importance__gte=1)
        ).prefetch_related("language", "translate_hub__language")


class ListSectorHubsView(ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = HubStubSerializer

    def get_queryset(self):
        return (
            Hub.objects.filter(hub_type=Hub.SECTOR_HUB_TYPE)
            .filter(importance__gte=1)
            .prefetch_related("language", "translate_hub__language")
        )


class HubSupporterAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, url_slug):
        try:
            hub = Hub.objects.get(url_slug=str(url_slug))
        except Hub.DoesNotExist:
            return Response(
                {"message": "Hub not found: {}".format(url_slug)},
                status=status.HTTP_404_NOT_FOUND,
            )
        supporter = HubSupporter.objects.filter(hub=hub, importance__gte=1)

        if supporter.exists():
            serializer = HubSupporterSerializer(supporter, many=True)
            return Response(serializer.data, status=status.HTTP_200_OK)
        else:
            return Response(None, status=status.HTTP_404_NOT_FOUND)


class HubThemeAPIView(APIView):
    def get(self, request, url_slug):
        try:
            hub = Hub.objects.get(url_slug=str(url_slug))
        except Hub.DoesNotExist:
            return Response(
                {"message": "Hub not found: {}".format(url_slug)},
                status=status.HTTP_404_NOT_FOUND,
            )

        # themes should be inherited from parent hubs

        hub_theme = None
        if hasattr(hub, "hub_theme"):
            hub_theme = hub.hub_theme

        if not hub_theme and hub.parent_hub and hasattr(hub.parent_hub, "hub_theme"):
            hub_theme = hub.parent_hub.hub_theme

        if not hub_theme:
            return Response(
                {"message": "Hub theme not found: {}".format(url_slug)},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = HubThemeSerializer(hub_theme)
        return Response(serializer.data, status=status.HTTP_200_OK)


class HubLocationCoverageThrottle(UserRateThrottle):
    # Called once per location selection in a create/edit form, plus once when
    # an edit form loads — far below this for a human.
    rate = "30/min"


class HubLocationCoverageAPIView(APIView):
    """
    POST /api/hubs/<url_slug>/location_coverage/

    Whether an entity (project, event, idea, organization) with the posted
    location would be listed on this hub's pages. Drives the "outside the hub"
    info text in create/edit forms. Uses the hub lists' own predicate (see
    location.hub_area) and never creates a Location row.

    Body, one of:
    - the location as the frontend's parseLocation() sends it to the save
      endpoints (osm_id, osm_type, osm_class, lat, lon, country, geojson, type),
      for a location the user just selected;
    - {"entity_type": "project" | "organization", "entity_slug": "<url_slug>"},
      for the saved location shown when an edit page loads (the edit APIs only
      return the location's name). covered is null if the entity has no location.

    200: {"applies": bool, "covered": bool | null}
         applies=false when neither the hub nor its parent is a location hub.
    400: body without coordinates or OSM key, or geometry that can't be built.
    404: unknown hub, or unknown entity.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [HubLocationCoverageThrottle]

    def post(self, request, url_slug):
        hub = (
            Hub.objects.select_related("parent_hub")
            .filter(url_slug=str(url_slug))
            .first()
        )
        if hub is None:
            return Response(
                {"message": "Hub not found: {}".format(url_slug)},
                status=status.HTTP_404_NOT_FOUND,
            )

        location_object = request.data
        if not isinstance(location_object, dict):
            return Response(
                {"message": "Expected a location object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if "entity_type" in location_object:
            return self._saved_entity_coverage(hub, location_object)
        if not is_global_location(location_object) and not (
            location_object.get("osm_id") not in (None, "")
            and location_object.get("lat") not in (None, "")
            and location_object.get("lon") not in (None, "")
        ):
            return Response(
                {"message": "osm_id, lat and lon are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            applies, covered = location_hub_coverage(hub, dict(location_object))
        except (KeyError, TypeError, ValueError) as exc:
            return Response(
                {"message": "Invalid location: {}".format(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as exc:
            # Geometry that can't be built (malformed geojson, GEOS/GDAL
            # errors). The check is purely informational and the frontend
            # shows nothing on an error, so answer 400 rather than 500.
            logger.warning(
                "Hub location coverage failed for hub %r, osm_id=%s: %s",
                hub.url_slug,
                location_object.get("osm_id"),
                exc,
            )
            return Response(
                {"message": "Invalid location: {}".format(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {"applies": applies, "covered": covered}, status=status.HTTP_200_OK
        )

    def _saved_entity_coverage(self, hub, data):
        entity_type = data.get("entity_type")
        entity_slug = str(data.get("entity_slug") or "")
        if entity_type == "project":
            entity = (
                Project.objects.select_related("loc")
                .filter(url_slug=entity_slug)
                .first()
            )
            location = entity.loc if entity else None
        elif entity_type == "organization":
            entity = (
                Organization.objects.select_related("location")
                .filter(url_slug=entity_slug)
                .first()
            )
            location = entity.location if entity else None
        else:
            return Response(
                {"message": "entity_type must be 'project' or 'organization'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if entity is None:
            return Response(
                {"message": "Not found: {} {}".format(entity_type, entity_slug)},
                status=status.HTTP_404_NOT_FOUND,
            )
        applies, covered = saved_location_hub_coverage(hub, location)
        return Response(
            {"applies": applies, "covered": covered}, status=status.HTTP_200_OK
        )

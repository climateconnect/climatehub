from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from hubs.models.hub import Hub


class HubAPIViewImportanceTest(APITestCase):
    """The hub detail endpoint exposes `importance` so the frontend can add a
    noindex meta tag to hidden hubs (importance 0)."""

    def _create_hub(self, url_slug, importance, parent_hub=None):
        return Hub.objects.create(
            name=f"Hub {url_slug}",
            url_slug=url_slug,
            hub_type=Hub.CUSTOM_HUB_TYPE,
            segway_text="segway",
            importance=importance,
            parent_hub=parent_hub,
        )

    def test_hidden_hub_is_reachable_and_returns_importance_zero(self):
        hub = self._create_hub("hidden-hub", 0)
        response = self.client.get(reverse("hubs:hub-api-view", args=[hub.url_slug]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["importance"], 0)

    def test_visible_hub_returns_importance(self):
        hub = self._create_hub("visible-hub", 50)
        response = self.client.get(reverse("hubs:hub-api-view", args=[hub.url_slug]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["importance"], 50)

    def test_sub_hub_returns_parent_hub_importance(self):
        parent = self._create_hub("hidden-parent", 0)
        sub_hub = self._create_hub("hidden-parent_sub", 100, parent_hub=parent)
        response = self.client.get(
            reverse("hubs:hub-api-view", args=[sub_hub.url_slug])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["importance"], 100)
        self.assertEqual(response.data["parent_hub"]["importance"], 0)

    def test_hidden_hub_is_excluded_from_hub_list(self):
        self._create_hub("hidden-hub", 0)
        self._create_hub("visible-hub", 50)
        response = self.client.get(reverse("hubs:list-hubs"))
        slugs = [h["url_slug"] for h in response.data["results"]]
        self.assertIn("visible-hub", slugs)
        self.assertNotIn("hidden-hub", slugs)

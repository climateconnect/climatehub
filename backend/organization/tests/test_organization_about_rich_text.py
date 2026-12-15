"""Rich-text organisation About (spec 20261215_0712, issue #2435).

Covers the About limit, sanitising, the empty editor, the legacy conversion on
save, DeepL HTML mode, reads, images and usage sync, the usage constraints and
the conversion command.
"""

from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from climateconnect_api.models import Language, RichTextImage, RichTextImageUsage, Role
from climateconnect_api.tests.test_rich_text_image_html import _jpeg_file, figure
from climateconnect_api.utility.rich_text import (
    ORGANIZATION_ABOUT_LIMIT,
    PROJECT_DESCRIPTION_LIMIT,
    check_rich_text_length,
    is_empty_rich_text,
)
from organization.models import Organization, OrganizationMember, Project
from organization.models.translations import OrganizationTranslation


def _fake_translate(text, original_lang, *args, **kwargs):
    return {"translated_text": text, "original_lang": original_lang}


def paragraph(length):
    return "<p>" + "a" * length + "</p>"


class AboutTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.english = Language.objects.get(language_code="en")
        self.german = Language.objects.get(language_code="de")
        self.user = User.objects.create_user(username="author", password="x")
        self.other = User.objects.create_user(username="other", password="x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.role = Role.objects.create(name="Admin", role_type=Role.ALL_TYPE)
        # DeepL is not called; it returns the text unchanged.
        patcher = mock.patch(
            "climateconnect_api.utility.translation.translate_text",
            side_effect=_fake_translate,
        )
        self.translate = patcher.start()
        self.addCleanup(patcher.stop)

    def make_org(self, about_html="", user=None, name=None):
        name = name or f"Org {Organization.objects.count()}"
        org = Organization.objects.create(
            name=name,
            url_slug=name.lower().replace(" ", "-"),
            language=self.english,
            about_html=about_html,
        )
        OrganizationMember.objects.create(
            user=user or self.user, organization=org, role=self.role
        )
        return org

    def patch(self, org, data, user=None):
        client = self.client
        if user is not None:
            client = APIClient()
            client.force_authenticate(user)
        return client.patch(
            reverse("organization:organization-api-view", args=[org.url_slug]),
            data,
            format="json",
        )

    def create(self, data):
        payload = {"name": "New org", "is_draft": True, "source_language": "en"}
        payload.update(data)
        return self.client.post(
            reverse("organization:create-organization-api-view"),
            payload,
            format="json",
        )

    def upload(self, user=None):
        client = APIClient()
        client.force_authenticate(user or self.user)
        response = client.post(
            reverse("rich-text-image-upload-api"),
            {"image": _jpeg_file()},
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return RichTextImage.objects.get(id=response.data["id"])

    def usage_ids(self, org):
        return set(
            RichTextImageUsage.objects.filter(
                organization=org, field=RichTextImageUsage.ORGANIZATION_ABOUT
            ).values_list("image_id", flat=True)
        )

    def html_translate_calls(self):
        return [
            call for call in self.translate.call_args_list if call.kwargs.get("is_html")
        ]


class LengthCheckTests(TestCase):
    def test_about_limit(self):
        self.assertIsNone(
            check_rich_text_length(paragraph(8000), ORGANIZATION_ABOUT_LIMIT)
        )
        self.assertIn(
            "8001",
            check_rich_text_length(paragraph(8001), ORGANIZATION_ABOUT_LIMIT),
        )
        html = "<p><strong></strong></p>" * 1700  # 40 800 HTML, no text
        self.assertIsNotNone(check_rich_text_length(html, ORGANIZATION_ABOUT_LIMIT))

    def test_project_limit_unchanged(self):
        limit = PROJECT_DESCRIPTION_LIMIT
        self.assertIsNone(check_rich_text_length(paragraph(4000), limit))
        self.assertEqual(
            check_rich_text_length(paragraph(4001), limit),
            "Your description text is too long (max 4000 characters). Please shorten it.",
        )
        self.assertEqual(
            check_rich_text_length("<p></p>" * 3000, limit),
            "Description HTML is too long (max 20000 characters).",
        )

    def test_empty_rich_text(self):
        for html in ("", None, "<p></p>", "  <p> </p><p>&nbsp;</p>", "<p><br></p>"):
            self.assertTrue(is_empty_rich_text(html), html)
        self.assertFalse(is_empty_rich_text("<p>x</p>"))
        self.assertFalse(is_empty_rich_text(figure(1)))


class EditAboutTests(AboutTestCase):
    def test_about_html_is_sanitised_and_saved(self):
        org = self.make_org()
        response = self.patch(
            org, {"about_html": "<p><strong>Hi</strong><script>x()</script></p>"}
        )
        self.assertEqual(response.status_code, 200, response.data)
        org.refresh_from_db()
        self.assertEqual(org.about_html, "<p><strong>Hi</strong></p>")

    def test_limit_text_and_html(self):
        org = self.make_org(about_html="<p>old</p>")
        self.assertEqual(
            self.patch(org, {"about_html": paragraph(8000)}).status_code, 200
        )
        response = self.patch(org, {"about_html": paragraph(8001), "name": "Renamed"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("8000", response.data["message"])
        response = self.patch(org, {"about_html": "<p><em></em></p>" * 2600})
        self.assertEqual(response.status_code, 400)
        org.refresh_from_db()
        self.assertEqual(org.about_html, paragraph(8000))
        self.assertNotEqual(org.name, "Renamed")

    def test_limit_message_is_translated(self):
        org = self.make_org()
        response = self.client.patch(
            reverse("organization:organization-api-view", args=[org.url_slug]),
            {"about_html": paragraph(8001)},
            format="json",
            HTTP_ACCEPT_LANGUAGE="de",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["message"],
            "Dein Über-uns-Text ist zu lang (8001 von max. 8000 Zeichen)."
            " Bitte kürze ihn.",
        )

    def test_limit_on_manual_translation_nothing_saved(self):
        org = self.make_org(about_html="<p>old</p>")
        response = self.patch(
            org,
            {
                "about_html": "<p>new</p>",
                "translations": {
                    "de": {"is_manual_translation": True, "about_html": paragraph(8001)}
                },
            },
        )
        self.assertEqual(response.status_code, 400)
        org.refresh_from_db()
        self.assertEqual(org.about_html, "<p>old</p>")
        self.assertFalse(
            OrganizationTranslation.objects.filter(organization=org).exists()
        )

    def test_manual_translation_is_sanitised(self):
        org = self.make_org()
        response = self.patch(
            org,
            {
                "about_html": "<p>Hello</p>",
                "translations": {
                    "de": {
                        "is_manual_translation": True,
                        "about_html": '<p onclick="x()">Hallo</p><script>y()</script>',
                    }
                },
            },
        )
        self.assertEqual(response.status_code, 200, response.data)
        translation = OrganizationTranslation.objects.get(organization=org)
        self.assertEqual(translation.about_html_translation, "<p>Hallo</p>")

    def test_deepl_translates_html_and_is_not_limited(self):
        org = self.make_org()
        long_html = paragraph(9000)
        self.translate.side_effect = lambda text, original_lang, *a, **kw: {
            "translated_text": long_html if kw.get("is_html") else text,
            "original_lang": original_lang,
        }
        response = self.patch(org, {"about_html": "<p>Hello</p>", "translations": {}})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(self.html_translate_calls()), 1)
        self.assertEqual(self.html_translate_calls()[0].args[0], "<p>Hello</p>")
        translation = OrganizationTranslation.objects.get(organization=org)
        self.assertEqual(translation.about_html_translation, long_html)

    def test_deepl_output_is_sanitised_on_edit(self):
        org = self.make_org()
        self.patch(org, {"about_html": "<p>Hello</p>", "translations": {}})
        self.assertTrue(
            OrganizationTranslation.objects.filter(organization=org).exists()
        )
        self.translate.side_effect = lambda text, original_lang, *a, **kw: {
            "translated_text": (
                '<p onclick="x()">Hallo</p><script>y()</script>'
                if kw.get("is_html")
                else text
            ),
            "original_lang": original_lang,
        }
        response = self.patch(
            org, {"about_html": "<p>Hello again</p>", "translations": {}}
        )
        self.assertEqual(response.status_code, 200, response.data)
        translation = OrganizationTranslation.objects.get(organization=org)
        self.assertEqual(translation.about_html_translation, "<p>Hallo</p>")

    def test_empty_editor_is_stored_empty(self):
        org = self.make_org(about_html="<p>old</p>")
        self.patch(org, {"about_html": "<p></p>"})
        org.refresh_from_db()
        self.assertEqual(org.about_html, "")

    def test_legacy_about_is_converted(self):
        org = self.make_org(about_html="<p>old</p>")
        response = self.patch(
            org,
            {
                "about": "Line one\nhttps://example.org\n\n" + "b" * 9000,
                "translations": {
                    "de": {"is_manual_translation": True, "about": "Zeile eins"}
                },
            },
        )
        # No limit on the legacy path.
        self.assertEqual(response.status_code, 200, response.data)
        org.refresh_from_db()
        self.assertTrue(org.about.startswith("Line one"))
        self.assertTrue(org.about_html.startswith("<p>Line one<br><a href"))
        translation = OrganizationTranslation.objects.get(organization=org)
        self.assertEqual(translation.about_translation, "Zeile eins")
        self.assertEqual(translation.about_html_translation, "<p>Zeile eins</p>")

    def test_legacy_about_auto_translation_uses_html_mode(self):
        org = self.make_org()
        self.patch(org, {"about": "Hello", "translations": {}})
        calls = self.html_translate_calls()
        self.assertEqual([c.args[0] for c in calls], ["<p>Hello</p>"])
        translation = OrganizationTranslation.objects.get(organization=org)
        self.assertEqual(translation.about_translation, "Hello")
        self.assertEqual(translation.about_html_translation, "<p>Hello</p>")

    def test_html_wins_over_legacy(self):
        org = self.make_org()
        self.patch(org, {"about": "plain", "about_html": "<p><em>rich</em></p>"})
        org.refresh_from_db()
        self.assertEqual(org.about, "plain")
        self.assertEqual(org.about_html, "<p><em>rich</em></p>")

    def test_other_fields_stay_plain(self):
        org = self.make_org()
        OrganizationTranslation.objects.create(organization=org, language=self.german)
        self.patch(
            org,
            {
                "short_description": "<b>x</b>",
                "get_involved": "<i>y</i>",
                "translations": {},
            },
        )
        org.refresh_from_db()
        self.assertEqual(org.short_description, "<b>x</b>")
        self.assertEqual(org.get_involved, "<i>y</i>")
        self.assertEqual(self.html_translate_calls(), [])


class CreateAboutTests(AboutTestCase):
    def test_create_with_about_html_and_manual_translation(self):
        image = self.upload()
        foreign = self.upload(self.other)
        response = self.create(
            {
                "about_html": "<p>Hi</p><script>x()</script>" + figure(image.id),
                "translations": {
                    "de": {
                        "is_manual_translation": True,
                        "about_html": '<p onclick="y()">Hallo</p>' + figure(foreign.id),
                    }
                },
            }
        )
        self.assertEqual(response.status_code, 201, response.data)
        org = Organization.objects.get(url_slug=response.data["url_slug"])
        self.assertTrue(org.about_html.startswith("<p>Hi</p><figure"))
        self.assertIn(f'data-image-id="{image.id}"', org.about_html)
        translation = OrganizationTranslation.objects.get(organization=org)
        self.assertEqual(translation.about_html_translation, "<p>Hallo</p>")
        self.assertEqual(self.usage_ids(org), {image.id})

    def test_create_deepl_html_mode(self):
        response = self.create({"about_html": "<p>Hello</p>", "translations": {}})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            [c.args[0] for c in self.html_translate_calls()], ["<p>Hello</p>"]
        )
        org = Organization.objects.get(url_slug=response.data["url_slug"])
        translation = OrganizationTranslation.objects.get(organization=org)
        self.assertEqual(translation.about_html_translation, "<p>Hello</p>")

    def test_create_over_limit_creates_nothing(self):
        response = self.create({"about_html": paragraph(8001), "translations": {}})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Organization.objects.filter(name="New org").exists())
        response = self.create(
            {
                "about_html": "<p>ok</p>",
                "translations": {
                    "de": {"is_manual_translation": True, "about_html": paragraph(8001)}
                },
            }
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Organization.objects.filter(name="New org").exists())

    def test_create_legacy_about(self):
        response = self.create({"about": "Hello\nWorld", "translations": {}})
        self.assertEqual(response.status_code, 201, response.data)
        org = Organization.objects.get(url_slug=response.data["url_slug"])
        self.assertEqual(org.about, "Hello\nWorld")
        self.assertEqual(org.about_html, "<p>Hello<br>World</p>")


class ReadAboutTests(AboutTestCase):
    def test_detail_returns_translated_html_with_fallback(self):
        org = self.make_org(about_html="<p>English</p>")
        org.about = "English"
        org.save()
        url = reverse("organization:organization-api-view", args=[org.url_slug])

        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de")
        self.assertEqual(response.data["about_html"], "<p>English</p>")
        self.assertEqual(response.data["about"], "English")

        OrganizationTranslation.objects.create(
            organization=org,
            language=self.german,
            about_translation="Deutsch",
            about_html_translation="<p>Deutsch</p>",
        )
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de")
        self.assertEqual(response.data["about_html"], "<p>Deutsch</p>")
        self.assertEqual(response.data["about"], "Deutsch")

        # An existing row is returned as-is, no fallback to the source HTML.
        OrganizationTranslation.objects.filter(organization=org).update(
            about_html_translation=None
        )
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de")
        self.assertIsNone(response.data["about_html"])

        response = self.client.get(url + "?edit_view=true", HTTP_ACCEPT_LANGUAGE="de")
        self.assertEqual(response.data["about_html"], "<p>English</p>")
        self.assertEqual(response.data["about"], "English")
        self.assertIsNone(response.data["translations"][0]["about_html_translation"])
        self.assertEqual(
            response.data["translations"][0]["about_translation"], "Deutsch"
        )


class AboutImageTests(AboutTestCase):
    def test_adding_and_removing_images_syncs_usages(self):
        org = self.make_org()
        first, second = self.upload(), self.upload()
        response = self.patch(org, {"about_html": figure(first.id) + figure(second.id)})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.usage_ids(org), {first.id, second.id})
        self.patch(org, {"about_html": figure(second.id)})
        self.assertEqual(self.usage_ids(org), {second.id})

    def test_someone_elses_image_is_removed(self):
        org = self.make_org()
        foreign = self.upload(self.other)
        self.patch(org, {"about_html": "<p>x</p>" + figure(foreign.id)})
        org.refresh_from_db()
        self.assertEqual(org.about_html, "<p>x</p>")
        self.assertEqual(self.usage_ids(org), set())

    def test_co_admin_keeps_images_of_another_admin(self):
        org = self.make_org()
        OrganizationMember.objects.create(
            user=self.other, organization=org, role=self.role
        )
        foreign = self.upload(self.other)
        self.patch(org, {"about_html": figure(foreign.id)}, user=self.other)
        self.assertEqual(self.usage_ids(org), {foreign.id})
        response = self.patch(org, {"about_html": "<p>a</p>" + figure(foreign.id)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.usage_ids(org), {foreign.id})

    def test_image_of_other_organization_cannot_be_copied(self):
        org = self.make_org()
        other_org = self.make_org(user=self.other)
        foreign = self.upload(self.other)
        self.patch(other_org, {"about_html": figure(foreign.id)}, user=self.other)
        self.patch(org, {"about_html": figure(foreign.id)})
        self.assertEqual(self.usage_ids(org), set())

    def test_image_kept_while_used_in_a_translation(self):
        org = self.make_org()
        image = self.upload()
        self.patch(
            org,
            {
                "about_html": figure(image.id),
                "translations": {
                    "de": {
                        "is_manual_translation": True,
                        "about_html": figure(image.id),
                    }
                },
            },
        )
        self.patch(org, {"about_html": "<p>No images in English</p>"})
        self.assertEqual(self.usage_ids(org), {image.id})

    def test_invalid_sectors_rejected_before_translations_are_written(self):
        org = self.make_org()
        image = self.upload()
        response = self.patch(
            org,
            {
                "about_html": "<p>Hello</p>",
                "sectors": 42,
                "translations": {
                    "de": {
                        "is_manual_translation": True,
                        "about_html": figure(image.id),
                    }
                },
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            OrganizationTranslation.objects.filter(organization=org).exists()
        )
        self.assertEqual(self.usage_ids(org), set())

    def test_failure_after_translations_leaves_their_images_used(self):
        old_image = self.upload()
        org = self.make_org()
        self.patch(org, {"about_html": figure(old_image.id)})
        self.assertEqual(self.usage_ids(org), {old_image.id})
        new_image = self.upload()
        with mock.patch(
            "organization.views.organization_views.OrganizationTagging.objects.filter",
            side_effect=RuntimeError("boom"),
        ):
            with self.assertRaises(RuntimeError):
                self.patch(
                    org,
                    {
                        "about_html": "<p>No images</p>",
                        "translations": {
                            "de": {
                                "is_manual_translation": True,
                                "about_html": figure(new_image.id),
                            }
                        },
                    },
                )
        translation = OrganizationTranslation.objects.get(organization=org)
        self.assertIn(str(new_image.id), translation.about_html_translation)
        org.refresh_from_db()
        # The stored About (not saved by the failed request) keeps its image,
        # and the new translation's image is recorded.
        self.assertIn(str(old_image.id), org.about_html)
        self.assertEqual(self.usage_ids(org), {old_image.id, new_image.id})

    def test_more_than_ten_images_is_rejected(self):
        org = self.make_org()
        image = self.upload()
        response = self.patch(org, {"about_html": figure(image.id) * 11})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["message"], "A text can contain at most 10 images."
        )

    def test_legacy_save_unlinks_images(self):
        org = self.make_org()
        image = self.upload()
        self.patch(org, {"about_html": figure(image.id)})
        self.patch(org, {"about": "Plain"})
        self.assertEqual(self.usage_ids(org), set())

    def test_same_image_in_project_and_org_and_org_deletion(self):
        org = self.make_org()
        image = self.upload()
        self.patch(org, {"about_html": figure(image.id)})
        project = Project.objects.create(name="P", url_slug="p", language=self.english)
        RichTextImageUsage.objects.create(
            image=image, project=project, field=RichTextImageUsage.PROJECT_DESCRIPTION
        )
        org.delete()
        self.assertTrue(RichTextImage.objects.filter(id=image.id).exists())
        self.assertEqual(
            list(RichTextImageUsage.objects.values_list("project_id", flat=True)),
            [project.id],
        )


class UsageConstraintTests(AboutTestCase):
    def test_exactly_one_entity(self):
        image = self.upload()
        org = self.make_org()
        project = Project.objects.create(name="P", url_slug="p", language=self.english)
        RichTextImageUsage.objects.create(
            image=image, project=project, field=RichTextImageUsage.PROJECT_DESCRIPTION
        )
        RichTextImageUsage.objects.create(
            image=image, organization=org, field=RichTextImageUsage.ORGANIZATION_ABOUT
        )
        for kwargs in ({}, {"project": project, "organization": org}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                RichTextImageUsage.objects.create(
                    image=image, field=RichTextImageUsage.ORGANIZATION_ABOUT, **kwargs
                )
        with self.assertRaises(IntegrityError), transaction.atomic():
            RichTextImageUsage.objects.create(
                image=image,
                organization=org,
                field=RichTextImageUsage.ORGANIZATION_ABOUT,
            )


class ConvertCommandTests(AboutTestCase):
    def run_command(self, *args):
        out = StringIO()
        call_command("migrate_organization_about_to_tiptap", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_changes_nothing(self):
        org = self.make_org(about_html=None)
        Organization.objects.filter(id=org.id).update(about="Hello")
        output = self.run_command("--dry-run")
        self.assertIn("1 would be converted", output)
        org.refresh_from_db()
        self.assertIsNone(org.about_html)

    def test_converts_keeps_updated_at_and_is_idempotent(self):
        org = self.make_org(about_html=None)
        empty_org = self.make_org(about_html=None)
        long_text = "c" * 8763
        Organization.objects.filter(id=org.id).update(about="Hello\nWorld")
        translation = OrganizationTranslation.objects.create(
            organization=org, language=self.german, about_translation=long_text
        )
        org.refresh_from_db()
        translation.refresh_from_db()
        org_updated, translation_updated = org.updated_at, translation.updated_at

        output = self.run_command()
        self.assertIn("organisations: 2 checked, 2 converted, 1 empty", output)
        self.assertIn("translations: 1 checked, 1 converted, 0 empty, 1 over", output)
        org.refresh_from_db()
        translation.refresh_from_db()
        empty_org.refresh_from_db()
        self.assertEqual(org.about_html, "<p>Hello<br>World</p>")
        self.assertEqual(translation.about_html_translation, f"<p>{long_text}</p>")
        self.assertEqual(empty_org.about_html, "")
        self.assertEqual(org.updated_at, org_updated)
        self.assertEqual(translation.updated_at, translation_updated)

        output = self.run_command()
        self.assertIn("organisations: 2 checked, 0 converted", output)
        org.refresh_from_db()
        self.assertEqual(org.about_html, "<p>Hello<br>World</p>")

    def test_deployed_at_skips_rows_edited_since(self):
        org = self.make_org(about_html="<p>edited in new editor</p>")
        Organization.objects.filter(id=org.id).update(about="old plain")
        deployed_at = (timezone.now() - timedelta(hours=1)).isoformat()
        self.run_command("--deployed-at", deployed_at)
        org.refresh_from_db()
        self.assertEqual(org.about_html, "<p>edited in new editor</p>")

        future = (timezone.now() + timedelta(hours=1)).isoformat()
        self.run_command("--deployed-at", future)
        org.refresh_from_db()
        self.assertEqual(org.about_html, "<p>old plain</p>")

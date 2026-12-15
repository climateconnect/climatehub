from django.db import migrations


def create_toggle(apps, schema_editor):
    FeatureToggle = apps.get_model("feature_toggles", "FeatureToggle")
    FeatureToggle.objects.get_or_create(
        name="ORGANIZATION_ABOUT_RICH_TEXT",
        defaults={
            "description": (
                "Shows the rich-text editor and display for the organisation "
                "About section (about_html) instead of the plain-text about."
            ),
            "production_is_active": False,
            "staging_is_active": False,
            "development_is_active": True,
        },
    )


def remove_toggle(apps, schema_editor):
    FeatureToggle = apps.get_model("feature_toggles", "FeatureToggle")
    FeatureToggle.objects.filter(name="ORGANIZATION_ABOUT_RICH_TEXT").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("feature_toggles", "0009_add_project_join_request_respond_chat_toggle"),
    ]

    operations = [
        migrations.RunPython(create_toggle, reverse_code=remove_toggle),
    ]

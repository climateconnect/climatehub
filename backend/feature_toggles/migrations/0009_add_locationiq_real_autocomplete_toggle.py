from django.db import migrations


def create_toggle(apps, schema_editor):
    FeatureToggle = apps.get_model("feature_toggles", "FeatureToggle")
    FeatureToggle.objects.get_or_create(
        name="LOCATIONIQ_REAL_AUTOCOMPLETE",
        defaults={
            "description": (
                "Location search uses LocationIQ's real /autocomplete endpoint "
                "(prefix matching, type exclusions, hub-area restriction in hub "
                "filters, de/en names) and shows two-line suggestions without "
                "client-side filtering. Only has an effect while "
                "LOCATIONIQ_AUTOCOMPLETE is on (the backend proxy path). When "
                "disabled, the proxy keeps using /v1/search as before. See "
                "doc/spec/20261124_1205_issue_2245_locationiq_real_autocomplete.md."
            ),
            "production_is_active": False,
            "staging_is_active": True,
            "development_is_active": True,
        },
    )


def remove_toggle(apps, schema_editor):
    FeatureToggle = apps.get_model("feature_toggles", "FeatureToggle")
    FeatureToggle.objects.filter(name="LOCATIONIQ_REAL_AUTOCOMPLETE").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("feature_toggles", "0008_add_project_join_request_confirmation_toggle"),
    ]

    operations = [
        migrations.RunPython(create_toggle, reverse_code=remove_toggle),
    ]

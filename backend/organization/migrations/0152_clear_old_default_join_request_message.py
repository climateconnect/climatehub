from django.db import migrations

OLD_DEFAULT_MESSAGE = "Would like to join the project!"


def clear_old_default_message(apps, schema_editor):
    MembershipRequests = apps.get_model("organization", "MembershipRequests")
    MembershipRequests.objects.filter(message=OLD_DEFAULT_MESSAGE).update(message="")


class Migration(migrations.Migration):

    dependencies = [
        ("organization", "0151_organization_image_variants_project_image_variants"),
    ]

    operations = [
        # The old default text is not restorable, and it was never written by the user.
        migrations.RunPython(clear_old_default_message, migrations.RunPython.noop),
    ]

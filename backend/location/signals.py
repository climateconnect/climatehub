import logging

from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save
from django.dispatch import receiver

from hubs.models.hub import Hub
from location.hub_area import invalidate_hub_viewbox
from location.models import Location
from location.tasks import fetch_and_create_location_translations

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Location)
def find_location_translations(sender, instance, created, **kwargs):
    """this functions is triggered whenever a Location is created successfully
    or save() was called successfully."""

    if created:
        # Queued once the new row is committed: get_location() stores the
        # creator's translation in the same transaction, and the task must see
        # it (it only fetches the languages that are still missing). Outside a
        # transaction this runs right away.
        location_id = instance.pk
        transaction.on_commit(lambda: _queue_location_translations(location_id))


def _queue_location_translations(location_id):
    try:
        fetch_and_create_location_translations.delay(location_id)
    except Exception as e:
        logger.warning(
            f"Could not queue translation task for location {location_id}: {e}"
        )


# --- Cached hub viewbox (location.hub_area.get_hub_viewbox) -----------------
# Invalidated after the change is committed: deleting earlier would let a
# concurrent request re-cache the old area from the not-yet-committed state.


def _invalidate_hub_viewbox_on_commit(hubs):
    hubs = list(hubs)
    if hubs:
        transaction.on_commit(lambda: invalidate_hub_viewbox(hubs))


@receiver(m2m_changed, sender=Hub.location.through)
def hub_locations_changed(sender, instance, action, reverse, pk_set, **kwargs):
    """A hub's locations were added, removed or cleared (from either side)."""
    if not reverse:
        # hub.location.add/remove/clear(...): `instance` is the Hub.
        if action in ("post_add", "post_remove", "post_clear"):
            _invalidate_hub_viewbox_on_commit([instance])
        return
    # location.hub_location.add/remove/clear(...): `instance` is the Location.
    if action in ("post_add", "post_remove") and pk_set:
        _invalidate_hub_viewbox_on_commit(Hub.objects.filter(pk__in=pk_set))
    elif action == "pre_clear":
        # pk_set isn't given for a clear, so collect the hubs before it.
        _invalidate_hub_viewbox_on_commit(instance.hub_location.all())


@receiver(pre_save, sender=Hub)
def remember_previous_hub_slug(sender, instance, **kwargs):
    """Keep the old slug, so a rename also drops the entry under the old one."""
    instance._previous_url_slug = None
    if instance.pk:
        instance._previous_url_slug = (
            Hub.objects.filter(pk=instance.pk)
            .values_list("url_slug", flat=True)
            .first()
        )


@receiver(post_save, sender=Hub)
@receiver(post_delete, sender=Hub)
def hub_changed(sender, instance, **kwargs):
    """hub_type, parent_hub or url_slug may have changed the hub's viewbox."""
    hubs = [instance]
    previous_slug = getattr(instance, "_previous_url_slug", None)
    if previous_slug and previous_slug != instance.url_slug:
        hubs.append(Hub(url_slug=previous_slug))
    _invalidate_hub_viewbox_on_commit(hubs)


@receiver(post_save, sender=Location)
def hub_location_geometry_changed(sender, instance, created, **kwargs):
    """An existing Location was edited, e.g. a hub polygon fixed in admin."""
    if not created:
        _invalidate_hub_viewbox_on_commit(instance.hub_location.all())

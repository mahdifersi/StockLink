from django.db import models


class ImmutableQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise RuntimeError("Immutable history: updates are forbidden")

    def delete(self):
        raise RuntimeError("Immutable history: deletes are forbidden")


class ImmutableModel(models.Model):
    """Append-only rows. Also enforced in PostgreSQL by triggers (see common migration)."""

    objects = ImmutableQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("Immutable history: updates are forbidden")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Immutable history: deletes are forbidden")

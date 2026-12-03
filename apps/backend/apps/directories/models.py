from django.db import models

from common.models import VersionedModel


class Catalog(VersionedModel):
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=250)
    is_active = models.BooleanField(default=True)
    description = models.TextField(blank=True, max_length=2000)

    class Meta:
        abstract = True
        ordering = ["code", "id"]

    def __str__(self):
        return self.name


class Position(Catalog):
    pass


class ExternalCatalog(Catalog):
    external_id = models.CharField(max_length=100, blank=True)

    class Meta(Catalog.Meta):
        abstract = True
        constraints = [
            models.UniqueConstraint(
                fields=["external_id"],
                condition=~models.Q(external_id=""),
                name="%(app_label)s_%(class)s_external_unique",
            )
        ]


class Service(ExternalCatalog):
    short_name = models.CharField(max_length=100, blank=True)


class Concessionaire(ExternalCatalog):
    pass


class WorkType(Catalog):
    pass


class RateType(Catalog):
    class Code(models.TextChoices):
        REGULAR = "REGULAR", "Работа по норме"
        OVERTIME = "OVERTIME", "Сверхурочная работа"
        WEEKEND_HOLIDAY = "WEEKEND_HOLIDAY", "Выходные и праздники"

    code = models.CharField(max_length=40, unique=True, choices=Code.choices)

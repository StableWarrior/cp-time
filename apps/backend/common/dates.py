from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone


def business_today():
    return timezone.now().astimezone(ZoneInfo(settings.BUSINESS_TIME_ZONE)).date()

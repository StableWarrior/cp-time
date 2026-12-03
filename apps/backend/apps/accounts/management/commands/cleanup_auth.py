from datetime import timedelta

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import LoginBucket


class Command(BaseCommand):
    help = "Удалить истёкшие сессии и устаревшие счётчики входа."

    def handle(self, *args, **options):
        now = timezone.now()
        buckets, _ = LoginBucket.objects.filter(
            window_started_at__lt=now - timedelta(seconds=settings.AUTH_LOGIN_WINDOW_SECONDS * 2)
        ).delete()
        sessions, _ = Session.objects.filter(expire_date__lt=now).delete()
        self.stdout.write(f"Удалено счётчиков: {buckets}; истёкших сессий: {sessions}.")

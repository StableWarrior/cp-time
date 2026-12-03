import json
import os
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import APIException

from apps.accounts.models import User
from apps.reports.demo import seed_demo


class Command(BaseCommand):
    help = "Явно добавить локальный набор DEMO. Существующие данные не изменяются."

    def add_arguments(self, parser):
        parser.add_argument("--actor", required=True)
        parser.add_argument("--month", required=True, type=date.fromisoformat)
        parser.add_argument("--allow-demo-data", action="store_true")

    def handle(self, *args, **options):
        if (
            os.environ.get("DJANGO_SETTINGS_MODULE") != "config.settings.development"
            or not options["allow_demo_data"]
        ):
            raise CommandError("Команда доступна только локально, с --allow-demo-data.")
        actor = User.objects.filter(username=options["actor"], is_active=True).first()
        if actor is None:
            raise CommandError("Действующий администратор не найден.")
        try:
            result = seed_demo(actor=actor, month=options["month"])
        except APIException as exc:
            raise CommandError(str(exc)) from exc
        # Passwords are returned only once; never persist them in the audit or repository.
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))

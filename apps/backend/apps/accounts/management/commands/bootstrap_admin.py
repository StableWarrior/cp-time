from getpass import getpass

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import APIException

from apps.accounts.roles import Role
from apps.accounts.serializers import CreateAccountSerializer
from apps.accounts.services import create_account


class Command(BaseCommand):
    help = "Явно создать первого бизнес-администратора. Пароль вводится скрыто."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--email", required=True)

    def handle(self, *args, **options):
        password = getpass("Пароль: ")
        if password != getpass("Повторите пароль: "):
            raise CommandError("Пароли не совпадают.")
        serializer = CreateAccountSerializer(
            data={
                "username": options["username"],
                "email": options["email"],
                "password": password,
                "roles": [Role.ADMIN],
                "reason": "Первичная настройка оператором",
            }
        )
        try:
            serializer.is_valid(raise_exception=True)
            user = create_account(actor=None, bootstrap=True, **serializer.validated_data)
        except (APIException, ValidationError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"Администратор создан: id={user.pk}"))

from django.core.management.base import BaseCommand, CommandError

from common.db_privileges import verify_runtime_permissions


class Command(BaseCommand):
    help = "Fail when the current database connection can rewrite protected history or perform DDL."

    def handle(self, *args, **options):
        problems = verify_runtime_permissions()
        if problems:
            raise CommandError(", ".join(problems))
        self.stdout.write(
            "Runtime privileges verified: append-only history, no ownership/DDL/TRUNCATE."
        )

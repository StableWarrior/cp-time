import os

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from common.db_privileges import provision_runtime_role


class Command(BaseCommand):
    help = "Apply migrations as owner and reconcile the separate runtime role."

    def handle(self, *args, **options):
        call_command("migrate", interactive=False)
        try:
            provision_runtime_role(
                os.environ["POSTGRES_RUNTIME_USER"], os.environ["POSTGRES_RUNTIME_PASSWORD"]
            )
        except Exception as exc:
            # Connection/SQL errors may contain credentials: never echo them.
            raise CommandError(
                f"Runtime privilege provisioning failed ({type(exc).__name__})."
            ) from None
        self.stdout.write("Runtime role provisioned; protected history is append-only.")

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Grant or revoke the direct wallet.can_credit permission for one account."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=("grant", "revoke"))
        parser.add_argument("username")

    def handle(self, *args, **options):
        User = get_user_model()
        username = User.normalize_username(options["username"])

        try:
            user = User.objects.get(username=username)

        except User.DoesNotExist as exc:
            raise CommandError("Register the user first.") from exc

        permission = Permission.objects.get(
            content_type__app_label="wallet",
            content_type__model="wallet",
            codename="can_credit",
        )

        if options["action"] == "grant":
            user.user_permissions.add(permission)
            self.stdout.write(f"Granted wallet.can_credit to {user.username}.")

        else:
            user.user_permissions.remove(permission)
            self.stdout.write(f"Removed direct wallet.can_credit from {user.username}.")

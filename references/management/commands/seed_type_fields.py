from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import connection, transaction

from references.default_profiles import install


class Command(BaseCommand):
    help = "Дополнить справочник недостающими полями и шаблонами без перезаписи настроек."

    @transaction.atomic
    def handle(self, *args, **options):
        install(apps, connection.alias)
        self.stdout.write(self.style.SUCCESS("Справочник дополнен."))

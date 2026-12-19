"""Восстановление отсутствующего примера без создания дубликатов типов."""
from importlib import import_module

from django.core.management.base import BaseCommand
from django.db import transaction

from references.models import PublicationType


class Command(BaseCommand):
    help = 'Добавить пример в каждый пустой раздел исходного справочника.'

    @transaction.atomic
    def handle(self, *args, **options):
        source = import_module('references.migrations.0010_seed_examples_all_types')
        for code, title, text, order in source.EXAMPLES_BY_CODE:
            pt = PublicationType.objects.filter(code=code).first()
            if pt and not pt.examples.exists():
                pt.examples.create(variant_title=title, example_text=text, display_order=order)
        self.stdout.write(self.style.SUCCESS('Справочник примеров дополнен.'))

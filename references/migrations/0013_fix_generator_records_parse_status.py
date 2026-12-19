# Записи из генератора (без списка) считаем разобранными

from django.utils import timezone
from django.db import migrations


def set_generator_records_parsed(apps, schema_editor):
    ReferenceRaw = apps.get_model('references', 'ReferenceRaw')
    ReferenceRaw.objects.filter(
        reference_list__isnull=True,
        parse_status='not_parsed',
    ).update(parse_status='parsed', parsed_at=timezone.now())


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('references', '0012_book_1_3_extra_one_author'),
    ]

    operations = [
        migrations.RunPython(set_generator_records_parsed, noop),
    ]

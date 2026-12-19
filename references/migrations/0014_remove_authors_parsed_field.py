# Удалить служебное поле authors из распознанных полей (дублирует first_author)

from django.db import migrations


def remove_authors_field(apps, schema_editor):
    ReferenceParsedField = apps.get_model('references', 'ReferenceParsedField')
    ReferenceParsedField.objects.filter(field_code='authors').delete()


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('references', '0013_fix_generator_records_parse_status'),
    ]

    operations = [
        migrations.RunPython(remove_authors_field, noop),
    ]

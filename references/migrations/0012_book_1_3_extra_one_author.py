# Добавить первый дополнительный пример книги (1 автор, Издательство 2019)

from django.db import migrations


def add_first_extra_book_example(apps, schema_editor):
    PublicationType = apps.get_model('references', 'PublicationType')
    PublicationExample = apps.get_model('references', 'PublicationExample')
    pt = PublicationType.objects.filter(code='BOOK_1_3').first()
    if not pt:
        return
    PublicationExample.objects.get_or_create(
        publication_type=pt,
        variant_title='1 автор (доп.)',
        defaults={
            'example_text': 'Петров П. П. Введение в программирование. — М. : Издательство, 2019. — 200 с.',
            'display_order': 2,
            'is_active': True,
        },
    )


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('references', '0011_fix_single_section_examples'),
    ]

    operations = [
        migrations.RunPython(add_first_extra_book_example, noop),
    ]

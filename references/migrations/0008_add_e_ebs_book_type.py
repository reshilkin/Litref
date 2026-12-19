# Generated manually

from django.db import migrations


def add_e_ebs_book_type(apps, schema_editor):
    PublicationType = apps.get_model('references', 'PublicationType')
    parent = PublicationType.objects.filter(code='ELECTRONIC').first()
    if parent and not PublicationType.objects.filter(code='E_EBS_BOOK').exists():
        PublicationType.objects.create(
            code='E_EBS_BOOK',
            name='Электронная книга из ЭБС',
            category='электронные',
            parent=parent,
        )


def remove_e_ebs_book_type(apps, schema_editor):
    PublicationType = apps.get_model('references', 'PublicationType')
    PublicationType.objects.filter(code='E_EBS_BOOK').delete()


class Migration(migrations.Migration):

    dependencies = [
        ('references', '0007_publication_type_field'),
    ]

    operations = [
        migrations.RunPython(add_e_ebs_book_type, remove_e_ebs_book_type),
    ]

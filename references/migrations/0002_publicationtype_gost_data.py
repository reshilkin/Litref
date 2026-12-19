# Generated manually for GOST initial data

from django.db import migrations


def create_publication_types(apps, schema_editor):
    PublicationType = apps.get_model('references', 'PublicationType')

    # Основные разделы (parent=None) (parent=None)
    sections = [
        {'code': 'SINGLE', 'name': 'Одночастные ресурсы', 'category': 'одночастные'},
        {'code': 'MULTI', 'name': 'Многочастные ресурсы', 'category': 'многочастные'},
        {'code': 'ELECTRONIC', 'name': 'Электронные ресурсы', 'category': 'электронные'},
        {'code': 'PART', 'name': 'Составные части ресурсов', 'category': 'составные'},
    ]
    created = {}
    for s in sections:
        created[s['code']] = PublicationType.objects.create(parent=None, **s)

    # Подпункты: (code, name), раздел
    single_children = [
        ('BOOK_1_3', 'книга (1–3 автора)'),
        ('BOOK_4', 'книга (4 автора)'),
        ('BOOK_5_PLUS', 'книга (5 и более авторов)'),
        ('TEXTBOOK', 'учебник'),
        ('STUDY_GUIDE', 'учебное пособие'),
        ('MONOGRAPH', 'монография'),
        ('DICTIONARY', 'словарь'),
        ('CONFERENCE', 'материалы конференции'),
        ('GOST', 'ГОСТ, стандарт'),
        ('LEGISLATION', 'законодательные материалы'),
        ('DISSERTATION_ABSTRACT', 'автореферат диссертации'),
        ('DISSERTATION', 'диссертация'),
    ]
    for code, name in single_children:
        PublicationType.objects.create(
            code=code, name=name, category='одночастные', parent=created['SINGLE']
        )

    multi_children = [
        ('MULTIVOLUME', 'издание в целом (многотомное)'),
        ('VOLUME', 'отдельный том'),
    ]
    for code, name in multi_children:
        PublicationType.objects.create(
            code=code, name=name, category='многочастные', parent=created['MULTI']
        )

    electronic_children = [
        ('E_TEXTBOOK', 'электронный учебник'),
        ('E_STUDY_GUIDE', 'электронное учебное пособие'),
        ('E_MONOGRAPH', 'электронная монография'),
        ('E_CONFERENCE', 'материалы конференции (электронные)'),
        ('E_COLLECTION', 'сборник (электронный)'),
        ('E_JOURNAL_ARTICLE', 'статья из электронного журнала'),
        ('CDROM', 'мультимедийное издание (CD-ROM)'),
        ('OFFICIAL_SITE', 'официальный сайт'),
        ('ORG_SITE', 'сайт организации'),
        ('PORTAL', 'портал'),
        ('E_LIBRARY', 'электронная библиотека'),
        ('E_JOURNAL', 'электронный журнал'),
    ]
    for code, name in electronic_children:
        PublicationType.objects.create(
            code=code, name=name, category='электронные', parent=created['ELECTRONIC']
        )

    part_children = [
        ('JOURNAL_ARTICLE', 'статья из журнала'),
        ('NEWSPAPER_ARTICLE', 'статья из газеты'),
        ('SERIAL_ARTICLE', 'статья из сериального издания'),
        ('MONOGRAPH_ARTICLE', 'статья из монографии'),
        ('TEXTBOOK_SECTION', 'раздел из учебника'),
        ('CONFERENCE_ARTICLE', 'статья из материалов конференции'),
        ('SITE_ARTICLE', 'статья с сайта'),
    ]
    for code, name in part_children:
        PublicationType.objects.create(
            code=code, name=name, category='составные', parent=created['PART']
        )


def reverse_publication_types(apps, schema_editor):
    PublicationType = apps.get_model('references', 'PublicationType')
    PublicationType.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('references', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(create_publication_types, reverse_publication_types),
    ]

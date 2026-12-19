# Исправление примеров на первой вкладке (Одночастные ресурсы)

from django.db import migrations


def fix_single_examples(apps, schema_editor):
    PublicationType = apps.get_model('references', 'PublicationType')
    PublicationExample = apps.get_model('references', 'PublicationExample')

    # Один основной пример для каждого типа (кроме BOOK_1_3 — у него несколько)
    SINGLE_EXAMPLES = [
        ('BOOK_4', 'Введение в программирование / П. П. Петров, С. С. Сидоров, К. К. Козлов, Н. Н. Новиков. — М. : Юрайт, 2023. — 200 с.'),
        ('BOOK_5_PLUS', 'Введение в программирование / П. П. Петров [и др.]. — М. : Юрайт, 2023. — 200 с.'),
        ('TEXTBOOK', 'Иванов И. И. Информатика : учебник / под ред. А. А. Смирнова. — 5-е изд. — М. : Юрайт, 2023. — 350 с.'),
        ('STUDY_GUIDE', 'Сидоров С. С. Практикум по Python : учеб. пособие. — М. : Юрайт, 2023. — 120 с.'),
        ('MONOGRAPH', 'Козлов К. К. Теория алгоритмов : монография. — М. : Юрайт, 2023. — 400 с.'),
        ('DICTIONARY', 'Словарь по информатике / гл. ред. Н. Н. Новиков. — М. : Юрайт, 2023. — 500 с.'),
        ('CONFERENCE', 'Материалы Международной конференции по информатике (Москва, 15–17 мая 2023 г.). — М. : Юрайт, 2023. — 300 с.'),
        ('GOST', 'ГОСТ 7.1–2003. Библиографическая запись. Библиографическое описание. Общие требования и правила составления. — М. : Стандартинформ, 2004. — 48 с.'),
        ('LEGISLATION', 'Об образовании в Российской Федерации : федер. закон от 29.12.2012 № 273-ФЗ. — М. : Проспект, 2023. — 160 с.'),
        ('DISSERTATION_ABSTRACT', 'Петрова А. А. Методы анализа данных : автореф. дис. … канд. техн. наук : 05.13.01. — М., 2023. — 24 с.'),
        ('DISSERTATION', 'Петрова А. А. Методы анализа данных : дис. … канд. техн. наук : 05.13.01. — М., 2023. — 180 с.'),
    ]
    for code, example_text in SINGLE_EXAMPLES:
        pt = PublicationType.objects.filter(code=code).first()
        if not pt:
            continue
        ex = PublicationExample.objects.filter(publication_type=pt).first()
        if ex:
            ex.example_text = example_text
            ex.save(update_fields=['example_text'])

    # Книга (1–3 автора): один основной пример
    pt_1_3 = PublicationType.objects.filter(code='BOOK_1_3').first()
    if pt_1_3:
        main = PublicationExample.objects.filter(publication_type=pt_1_3).first()
        if main:
            main.example_text = 'Петров П. П. Введение в программирование. — М. : Юрайт, 2023. — 200 с.'
            main.save(update_fields=['example_text'])

    # Дополнительные примеры «Книга» (BOOK_1_3) — ещё 5 вариантов
    BOOK_1_3_EXTRA = [
        (2, '2 автора', 'Петров П. П., Сидоров С. С. Введение в программирование. — М. : Издательство, 2019. — 200 с.'),
        (3, '3 автора', 'Петров П. П., Сидоров С. С., Козлов К. К. Введение в программирование. — М. : Издательство, 2019. — 200 с.'),
        (4, '4 автора', 'Введение в программирование / П. П. Петров, С. С. Сидоров, К. К. Козлов, Н. Н. Новиков. — М. : Издательство, 2019. — 200 с.'),
        (5, '5+ авторов', 'Введение в программирование / П. П. Петров [и др.]. — М. : Издательство, 2019. — 200 с.'),
        (6, 'под редакцией', 'Введение в программирование / под ред. П. П. Петрова. — М. : Издательство, 2019. — 200 с.'),
    ]
    if pt_1_3:
        for display_order, variant_title, example_text in BOOK_1_3_EXTRA:
            PublicationExample.objects.get_or_create(
                publication_type=pt_1_3,
                variant_title=variant_title,
                defaults={'example_text': example_text, 'display_order': display_order, 'is_active': True},
            )


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('references', '0010_seed_examples_all_types'),
    ]

    operations = [
        migrations.RunPython(fix_single_examples, noop),
    ]

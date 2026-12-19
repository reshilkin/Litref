"""Примеры ниже самостоятельны и не требуют файлов ВКР."""
from importlib import import_module
from io import StringIO

from django.apps import apps
from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase

from accounts.models import User
from .default_profiles import PROFILES
from .forms import ProfileForm, ReferenceInputForm
from .models import PublicationExample, PublicationType, ReferenceRaw
from .services.parser_by_type import parse_and_infer
from .services.profiles import profiles
from .services.renderer import render_template
from .services.run_parse import evaluate
from .services.type_fields import TYPE_FIELDS
from .services.validators import validate_field, validate_values
from .utils import clean_line


class InputTests(SimpleTestCase):
    def test_clean_only_numbering(self):
        for original, expected in [
            ('[3]   Наука\t–  век', 'Наука — век'), ('2) 1984', '1984'),
            ('22. 3D-модель', '3D-модель'), ('100 лет', '100 лет'),
            ('1984. О романе', '1984. О романе'), ('№ 42', '№ 42'),
            ('URL : URL: https://e.org/42', 'URL: https://e.org/42'),
        ]:
            with self.subTest(original=original):
                self.assertEqual(clean_line(original), expected)

    def test_limits(self):
        for value in (' \r\n\t', '1\n' * 501, 'я' * 3001):
            with self.subTest(length=len(value)):
                self.assertFalse(ReferenceInputForm({'text': value}).is_valid())
        self.assertTrue(ReferenceInputForm({'text': 'я' * 3000 + '\nп.' * 499}).is_valid())


class BibliographyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.catalog = profiles()

    def check_line(self, text):
        item = ReferenceRaw(raw_text=text)
        fields = evaluate(item, self.catalog, {})
        return item, {f.field_code: f.value for f in fields}

    def test_reference_examples(self):
        examples = PublicationExample.objects.filter(
            is_active=True, publication_type__is_active=True).select_related('publication_type')
        self.assertEqual(examples.count(), 40)
        seen = set()
        for ex in examples:
            code = ex.publication_type.code
            seen.add(code)
            with self.subTest(code=code, example=ex.variant_title):
                item, _ = self.check_line(ex.example_text)
                self.assertEqual(item.publication_type, ex.publication_type)
                self.assertEqual(parse_and_infer(ex.example_text)[0], code)
                incomplete = ex.variant_title == 'под редакцией' or code in ('CDROM', 'E_CONFERENCE')
                self.assertEqual(item.ready, not incomplete, item.issues)
                if item.ready:
                    self.assertNotIn('..', item.formatted_text)
                    again, _ = self.check_line(item.formatted_text)
                    self.assertEqual(again.publication_type, item.publication_type)
                    self.assertEqual(again.formatted_text, item.formatted_text)
                    self.assertEqual(again.issues, [])
        self.assertEqual(seen, set(self.catalog))

    def test_ebs_book(self):
        text = ('Лебедева, А. А. Анализ данных : учебник / А. А. Лебедева. – 2-е изд. – '
                'Санкт-Петербург : Наука, 2024. – 233 с. : ил. – (Высшее образование). – '
                'ISBN 978-5-534-11098-2. – Текст : электронный // ЭБС Университет. – '
                'URL: https://example.org/books/1998 (дата обращения: 02.12.2025).')
        item, values = self.check_line(text)
        self.assertEqual(item.publication_type.code, 'E_EBS_BOOK')
        self.assertEqual(values['year'], '2024')
        self.assertEqual(values['title'], 'Анализ данных')
        self.assertEqual(values['publisher'], 'Наука')
        self.assertEqual(values['access_date'], '02.12.2025')
        self.assertEqual(item.formatted_text.count('ISBN'), 1)
        self.assertEqual(item.formatted_text, clean_line(text))
        incomplete, values = self.check_line(text.split(' – URL:')[0])
        self.assertEqual(incomplete.publication_type.code, 'E_EBS_BOOK')
        self.assertEqual(values['platform'], 'ЭБС Университет')
        self.assertEqual({e['field'] for e in incomplete.issues if e['severity'] == 'error'},
                         {'url', 'access_date'})

    def test_article_keeps_journal_volume_pages(self):
        text = ('Иванов И. И. Анализ // Научный журнал. 2023. Т. 10. № 2. С. 15-25. '
                'DOI: 10.1234/example.')
        item, values = self.check_line(text)
        self.assertEqual(values['journal'], 'Научный журнал')
        self.assertEqual(item.publication_type.code, 'JOURNAL_ARTICLE')
        self.assertEqual(item.formatted_text,
                         'Иванов И. И. Анализ // Научный журнал. — 2023. — Т. 10. — № 2. '
                         '— С. 15–25. — DOI: 10.1234/example.')
        compact, _ = self.check_line(text.replace(' // ', '//'))
        self.assertEqual(compact.formatted_text, item.formatted_text)
        self.assertIn('punctuation', [e['code'] for e in compact.issues])

    def test_article_keeps_authors_title_and_publication(self):
        authors = 'Jane Doe, John Smith'
        title = 'Sample Study'
        event = 'Example Conference 2024'
        original = f'{authors}. {title} // {event}. — С. 10–15.'
        item, fields = self.check_line(original)
        self.assertEqual(item.publication_type.code, 'CONFERENCE_ARTICLE')
        self.assertEqual(fields['authors_full'], authors)
        self.assertEqual(fields['title'], title)
        self.assertEqual(fields['container_title'], event)
        self.assertNotIn('year', fields)  # Число входит в название мероприятия.
        self.assertEqual(fields['pages'], '10–15')
        self.assertEqual(item.formatted_text, f'{title} / {authors} // {event}. — С. 10–15.')
        self.assertEqual(item.issues, [])
        again, parsed = self.check_line(item.formatted_text)
        self.assertEqual(parsed, fields)
        self.assertEqual(again.formatted_text, item.formatted_text)
        self.assertEqual(again.issues, [])

    def test_article_metadata_does_not_leak_into_container(self):
        for end in ('. С. 10—15.', ', C. 10-15.', ', pp. 10–15.', '. — С. 10–15.'):
            with self.subTest(end=end):
                event = 'Example Symposium'
                item, fields = self.check_line('A study // ' + event + end)
                self.assertEqual(item.publication_type.code, 'CONFERENCE_ARTICLE')
                self.assertEqual(fields['container_title'], event)
                self.assertEqual(item.formatted_text, f'A study // {event}. — С. 10–15.')

    def test_difference_requires_changed_content_and_a_formatted_result(self):
        text = 'Обзор // Вестник. — 2024. — С. 15–20.'
        for raw in (text, '1. ' + text, text.replace(' // ', '//'), text.replace('15–20', '15-20')):
            with self.subTest(raw=raw):
                item, _ = self.check_line(raw)
                self.assertEqual(item.formatted_text, text)
                self.assertNotIn('difference', [e['code'] for e in item.issues])
        incomplete, _ = self.check_line('Обзор //Вестник. — 2024. — Приложение 7.')
        self.assertFalse(incomplete.formatted_text)
        self.assertNotIn('difference', [e['code'] for e in incomplete.issues])

    def test_changes_inside_a_field_still_require_review(self):
        item, _ = self.check_line('Обзор данных и методов // Журнал. — 2024. — С. 12–15.')
        for title in ('Обзор методов и данных', 'Обзор данных и методов методов', 'Обзор данных'):
            with self.subTest(title=title):
                evaluate(item, self.catalog, {'title': title})
                self.assertIn('difference', [e['code'] for e in item.issues])

    def test_journal_volume_issue_and_pages_are_separate(self):
        for volume in ('Т.', 'T.', 'Vol.'):
            with self.subTest(volume=volume):
                text = f'Conference planning // Sample Journal, {volume} 3, № 2. С. 12—18.'
                item, fields = self.check_line(text)
                self.assertEqual(item.publication_type.code, 'JOURNAL_ARTICLE')
                self.assertEqual(fields['journal'], 'Sample Journal')
                self.assertEqual(fields['volume_number'], '3')
                self.assertEqual(fields['number'], '2')
                self.assertEqual(fields['pages'], '12–18')
                self.assertFalse(item.ready)
                self.assertEqual([(e['code'], e['field']) for e in item.issues if e['severity'] == 'error'],
                                 [('missing', 'year')])
                evaluate(item, self.catalog, {'year': '2023'})
                self.assertEqual(item.formatted_text,
                                 'Conference planning // Sample Journal. — 2023. — Т. 3. — № 2. — С. 12–18.')

    def test_journal_issue_labels_preserve_number(self):
        for issue in ('№ 7', '№. 7', '№.7', 'No. 7'):
            with self.subTest(issue=issue):
                item, fields = self.check_line(f'Обзор // Вестник, {issue}, 2024. С. 18–21.')
                self.assertEqual(fields['journal'], 'Вестник')
                self.assertEqual(fields['number'], '7')
                self.assertEqual(item.formatted_text, 'Обзор // Вестник. — 2024. — № 7. — С. 18–21.')

    def test_latin_authors_and_journal_without_year_in_custom_template(self):
        profile = self.catalog['JOURNAL_ARTICLE']
        pt = profile.publication_type
        pt.type_fields.filter(field_code='year').update(is_active=False)
        pt.template.template_text = profile.template.replace('. — {year}', ' ')
        pt.template.save()
        item = ReferenceRaw(raw_text='Study / Jane A. Doe [и др.] // Journal, Т. 1, № 2. С. 5—8.')
        evaluate(item, profiles(), {})
        self.assertEqual(item.formatted_text, 'Study / Jane A. Doe [и др.] // Journal. — Т. 1. — № 2. — С. 5–8.')

    def test_conference_upgrade_respects_custom_template(self):
        pt = self.catalog['CONFERENCE_ARTICLE'].publication_type
        pt.type_fields.filter(field_code='authors_full').delete()
        custom = ('Доклад. [[{first_author} ]]{title} // {container_title}[[. — {conference_place}]]'
                  '[[, {conference_date}]][[, {year}]]. — С. {pages}')
        pt.template.template_text = custom
        pt.template.save()
        migration = import_module('references.migrations.0017_conference_article_authors')
        migration.add_authors(apps, connection.schema_editor())
        call_command('seed_type_fields', stdout=StringIO())
        profile = profiles()['CONFERENCE_ARTICLE']
        self.assertEqual(profile.template, custom)
        self.assertNotIn('authors_full', profile.keys)
        self.assertFalse(profile.problem)

    def test_seed_restores_complete_conference_profile(self):
        original = self.catalog['CONFERENCE_ARTICLE']
        original.publication_type.type_fields.all().delete()
        original.publication_type.template.delete()
        for _ in range(2):
            call_command('seed_type_fields', stdout=StringIO())
            restored = profiles()['CONFERENCE_ARTICLE']
            self.assertEqual(restored.template, original.template)
            self.assertEqual(restored.keys, original.keys)
            self.assertEqual(restored.required, original.required)
            self.assertEqual(restored.keys.count('authors_full'), 1)

    def test_electronic_resource_marker_before_subtitle_appears_once(self):
        item, fields = self.check_line('Проект [Электронный ресурс]: репозиторий. '
                                       'URL: https://example.org/repo (дата обращения: 15.05.2025).')
        self.assertEqual(fields['title'], 'Проект: репозиторий')
        self.assertEqual(item.formatted_text.count('[Электронный ресурс]'), 1)

    def test_url_is_not_an_access_mode_or_a_year(self):
        item, fields = self.check_line(
            'Базы данных : учебник. — М. : Наука, 2019. — Режим доступа: '
            'https://example.org/2020 (дата обращения: 12.12.2023).')
        self.assertEqual(item.publication_type.code, 'E_TEXTBOOK')
        self.assertEqual(fields['year'], '2019')
        self.assertNotIn('access_mode', fields)
        self.assertEqual(item.formatted_text.count('https://'), 1)
        item, fields = self.check_line('Текст. — URL: https://example.org/2019.')
        self.assertNotIn('year', fields)
        self.assertFalse(item.ready)

    def test_unresolved_type_requires_choice(self):
        for raw in ('???', 'Просто заглавие',
                    'Книга [Электронный ресурс]. — Москва : Наука, 2020. — 87 с.'):
            item, fields = self.check_line(raw)
            self.assertIsNone(item.publication_type)
            self.assertFalse(item.ready)
            self.assertEqual(item.issues[0]['code'], 'type')

    def test_invalid_fields(self):
        for code, key, v in [
            ('BOOK_1_3', 'first_author', 'Петров'),
            ('BOOK_1_3', 'authors_full', 'редакция'), ('BOOK_1_3', 'extent', '0 с.'),
            ('BOOK_1_3', 'authors_full', 'И. И. Иванов, без инициалов'),
            ('BOOK_4', 'authors_full', 'И. И. Иванов'),
            ('BOOK_5_PLUS', 'authors_full', 'И. И. Иванов, П. П. Петров'),
            ('BOOK_1_3', 'year', '202'), ('MULTIVOLUME', 'year', '2023–2012'),
            ('BOOK_1_3', 'isbn', '978 5 97060 204 4'), ('BOOK_1_3', 'isbn', '0-306-40615-3'),
            ('E_LIBRARY', 'url', 'ftp://example.org'), ('E_LIBRARY', 'url', 'https://'),
            ('E_LIBRARY', 'access_date', '31.02.2024'), ('E_LIBRARY', 'access_date', '2023-02-29'),
            ('JOURNAL_ARTICLE', 'pages', '21–3'), ('JOURNAL_ARTICLE', 'pages', '0-3'),
            ('JOURNAL_ARTICLE', 'doi', '10.1234'), ('JOURNAL_ARTICLE', 'number', '-2'),
            ('GOST', 'standard_designation', 'ГОСТ 7.0'),
        ]:
            with self.subTest(code=code, field=key, value=v):
                self.assertTrue(validate_field(self.catalog[code], key, v)[1])

    def test_valid_normalization(self):
        for code, key, raw, expected in [
            ('E_LIBRARY', 'access_date', '2024-02-29', '29.02.2024'),
            ('BOOK_1_3', 'isbn', '0-306-40615-2', '0-306-40615-2'),
            ('BOOK_1_3', 'isbn', '0-8044-2957-X', '0-8044-2957-X'),
            ('BOOK_1_3', 'isbn', '9780306406157', '9780306406157'),
            ('BOOK_1_3', 'extent', '250 стр.', '250 с.'),
            ('MULTIVOLUME', 'year', '2000-2005', '2000–2005'),
            ('JOURNAL_ARTICLE', 'pages', '10 - 20', '10–20'),
        ]:
            with self.subTest(value=raw):
                self.assertEqual(validate_field(self.catalog[code], key, raw), (expected, ''))

    def test_multiple_issues(self):
        item, fields = self.check_line(
            'Иванов И. И. Тема. — ISBN 1234.')
        self.assertEqual(set(e['field'] for e in item.issues if e['severity'] == 'error'),
                         {'city', 'publisher', 'year', 'isbn'})
        self.assertEqual(fields['isbn'], '1234')
        self.assertEqual(item.formatted_text, '')
        for issue in item.issues:
            self.assertEqual(set(issue), {'code', 'field', 'severity', 'label', 'message', 'hint'})
            self.assertTrue(all(issue.values()))

    def test_partial_imprint_keeps_publisher(self):
        for tail, violation in [('.', 'missing'), (', 20xx.', 'invalid')]:
            item, fields = self.check_line('Иванов И. И. Тема. — Москва : Наука' + tail)
            self.assertEqual(fields['city'], 'Москва')
            self.assertEqual(fields['publisher'], 'Наука')
            errors = [(e['field'], e['code']) for e in item.issues if e['severity'] == 'error']
            self.assertEqual(errors, [('year', violation)])

    def test_order_and_punctuation(self):
        item, fields = self.check_line('Петров П. П. Тема. — 100 стр. — Москва:Наука, 2020')
        self.assertEqual({e['code'] for e in item.issues}, {'punctuation', 'abbreviation', 'order'})
        self.assertTrue(all(e['severity'] == 'warning' for e in item.issues))
        self.assertEqual(item.formatted_text, 'Петров П. П. Тема. — Москва : Наука, 2020. — 100 с.')
        self.assertTrue(item.ready)
        self.assertEqual(self.check_line(item.formatted_text)[0].issues, [])

    def test_template_integrity(self):
        p = self.catalog['E_LIBRARY']
        for template in ('', '{title}', p.template + '{url}', p.template + '{unknown}',
                         p.template + '[[.]]', p.template.replace('[[', ''), p.template + '{{bad}}'):
            form = ProfileForm(p, {'template': template, 'required': list(p.required)})
            self.assertFalse(form.is_valid())
        self.assertFalse(ProfileForm(p, {'template': p.template, 'required': ['title']}).is_valid())
        self.assertEqual(render_template('{title}[[. — ISBN {isbn}]]', {'title': '{isbn}?!'}), '{isbn}?!')
        self.assertEqual(render_template('{title}. — {city}', {'title': 'Тема.', 'city': 'Москва'}),
                         'Тема. — Москва.')

    def test_minimum_fields_every_profile(self):
        sample = dict(first_author='И. И. Иванов', title='Заглавие', city='Москва', publisher='Издательство',
                      year='2021', url='https://example.org', access_date='2025-01-01', pages='1-3',
                      standard_designation='ГОСТ Р 7.0.100–2018', standard_title='Описание', law_title='Об образовании',
                      law_number='273-ФЗ', adoption_date='29.12.2012', thesis_type='диссертация', volumes_total='3',
                      volume='2', platform='ЭБС', journal='Обзор', newspaper='Вести', publication_date='30.01.2021',
                      extent='1 эл. опт. диск (CD-ROM)', container_title='Труды')
        for code, p in self.catalog.items():
            with self.subTest(code=code):
                sample['authors_full'] = ('И. И. Иванов [и др.]' if code == 'BOOK_5_PLUS' else
                                          'И. И. Иванов, П. П. Петров, С. С. Сидоров, А. А. Антонов')
                values, issues = validate_values(p, {key: sample[key] for key in p.required})
                self.assertEqual(issues, [])
                text = render_template(p.template, values)
                self.assertTrue(text.endswith('.'))
                self.assertNotRegex(text, r'\.\.| — \.| : \.| / \.|[\{\}]|\[\[')
                for key in p.required:
                    self.assertIn(values[key], text)
                for key in p.required:
                    _, errors = validate_values(p, {**values, key: ''})
                    self.assertIn(key, [e['field'] for e in errors])

    def test_seeded_database_and_repeatable_commands(self):
        self.assertEqual(len(self.catalog), 34)
        self.assertEqual(set(self.catalog), set(TYPE_FIELDS))
        for code, profile in self.catalog.items():
            self.assertFalse(profile.problem)
            template, required = PROFILES[code]
            self.assertEqual(profile.template, template)
            self.assertEqual(profile.required, set(required.split()))
            self.assertEqual(list(profile.keys), TYPE_FIELDS[code])
        p = self.catalog['E_LIBRARY']
        p.publication_type.type_fields.filter(field_code='content_type').update(is_required=True)
        for command in ('seed_type_fields', 'seed_examples'):
            call_command(command, stdout=StringIO())
        self.assertIn('content_type', profiles()['E_LIBRARY'].required)
        self.assertEqual(len(profiles()), 34)
        self.assertEqual(PublicationExample.objects.count(), 40)

    def test_upgrade_preserves_old_item(self):
        old = ReferenceRaw.objects.create(owner=User.objects.create(username='old'), raw_text='Старый текст')
        old.parsed_fields.create(field_code='title', value='Название', source='manual')
        PublicationType.objects.create(code='BOOK', name='Дубль', category='старый')
        migration = import_module('references.migrations.0015_review_profile')
        migration.initialise(apps, connection.schema_editor())
        old.refresh_from_db()
        self.assertEqual(old.origin, 'legacy')
        self.assertFalse(old.ready)
        self.assertEqual(old.raw_text, 'Старый текст')
        self.assertEqual(old.parsed_fields.get().value, 'Название')
        self.assertFalse(PublicationType.objects.get(code='BOOK').is_active)

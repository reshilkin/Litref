"""Сценарии пользователя от отправки формы до выгрузки TXT."""
from unittest.mock import patch

from django.db import IntegrityError, connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from accounts.models import User
from references.models import (
    SESSION_DONE, GeneratorSession, PublicationType, ReferenceList,
    ReferenceParsedField, ReferenceRaw,
)
from references.services.profiles import profiles
from references.services.run_parse import run_parse_for_list


BOOK = 'Петров П. П. Методика. — Москва : Наука, 2020. — 100 с.'
ARTICLE = 'Иванов И. И. Данные // Журнал. — 2023. — № 2. — С. 10–20.'
SITE = 'Электронная библиотека. — URL: https://example.org (дата обращения: 01.01.2025).'


class Scenario(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user('reader')
        cls.other = User.objects.create_user('other')
        cls.employee = User.objects.create_user('employee', role='employee')
        cls.specialist = User.objects.create_user('specialist', role='specialist')
        cls.superadmin = User.objects.create_user('chief', role='superadmin')

    def setUp(self):
        self.client.force_login(self.student)

    def submit(self, text=BOOK):
        response = self.client.post(reverse('references:create'), {'text': text, 'title': 'Курсовая'})
        saved = ReferenceList.objects.latest('pk')
        self.assertRedirects(response, reverse('reviews:list_detail', args=[saved.pk]))
        return saved


class ReviewTests(Scenario):
    def test_import_report_and_order(self):
        text = '  1.  ' + BOOK.replace('—', '-') + '\r\n\r\n[2] ' + ARTICLE
        saved = self.submit(text)
        self.assertEqual(saved.source_text, text)
        self.assertEqual(saved.owner, self.student)
        first, second = saved.items.order_by('pk')
        self.assertEqual(first.raw_text, text.splitlines()[0])
        self.assertEqual(first.cleaned_text, BOOK)
        self.assertEqual(second.cleaned_text, ARTICLE)
        self.assertEqual(first.publication_type.code, 'BOOK_1_3')
        self.assertTrue(first.ready and second.ready)

    def test_format_only_for_blocking_errors_with_known_type(self):
        saved = self.submit('\n'.join([BOOK, ARTICLE.rstrip('.'), 'Пример',
                                      'Петров П. П. Методика.', 'Данные // Журнал. — 2023.']))
        response = self.client.get(reverse('reviews:list_detail', args=[saved.pk]))
        self.assertEqual(response.context['ready'], 2)
        self.assertEqual(response.context['warnings'], 1)
        self.assertContains(response, 'Формат записи', count=2)
        self.assertContains(response, 'Место издания* : Издательство*, Год*')
        self.assertContains(response, 'Заглавие* / Авторы // Журнал*')
        self.assertContains(response, 'Выберите тип источника', count=1)
        self.assertNotContains(response, '{authors_full}')
        self.assertNotContains(response, '[[')
        for item in saved.items.filter(raw_text__in=[BOOK, ARTICLE.rstrip('.')]):
            card = self.client.get(reverse('reviews:item_detail', args=[item.pk]))
            self.assertNotContains(card, 'Формат записи')
            self.assertContains(card, 'Предложенное оформление')
        self.assertContains(response, 'Нет завершающего знака.')

    def test_difference_is_visible_alongside_punctuation_and_allows_export(self):
        source = ARTICLE.replace(' // ', ' //') + ' — Приложение 7.'
        saved = self.submit(source)
        item = saved.items.get()
        self.assertEqual(item.raw_text, source)
        self.assertEqual(item.formatted_text, ARTICLE)
        self.assertEqual({e['code'] for e in item.issues}, {'punctuation', 'difference'})
        self.assertTrue(item.ready)
        for url in (reverse('reviews:list_detail', args=[saved.pk]),
                    reverse('reviews:item_detail', args=[item.pk])):
            response = self.client.get(url)
            self.assertContains(response, 'Оформленная запись отличается от исходной.', count=1)
            self.assertContains(response, 'Проверьте, все ли сведения сохранились.', count=1)
            self.assertContains(response, 'Проверьте разделитель перед журналом.')
            self.assertNotContains(response, 'Формат записи')
        exported = self.client.get(reverse('reviews:list_export_txt', args=[saved.pk]))
        self.assertEqual(exported.content.decode(), ARTICLE)

    def test_refuse_entire_invalid_list(self):
        for text in [' ', BOOK + '\n' + 'а' * 3001, (BOOK + '\n') * 501]:
            response = self.client.post(reverse('references:create'), {'text': text})
            self.assertEqual(response.status_code, 200)
            self.assertIn('text', response.context['form'].errors)
        self.assertFalse(ReferenceList.objects.exists())
        self.assertFalse(ReferenceRaw.objects.exists())

    def test_manual_type_and_auto(self):
        item = self.submit('Пример').items.get()
        url = reverse('reviews:item_detail', args=[item.pk])
        report = reverse('reviews:list_detail', args=[item.reference_list_id])
        for path in (url, report):
            response = self.client.get(path)
            self.assertContains(response, 'Выберите тип источника')
            self.assertNotContains(response, 'Формат записи')
        self.assertEqual(self.client.post(url, {'action': 'type', 'publication_type': 'PART'}).status_code, 400)
        self.client.post(url, {'action': 'type', 'publication_type': 'E_LIBRARY'})
        response = self.client.get(url)
        self.assertContains(response, 'name="field_url"')
        self.assertContains(response, 'name="field_access_date"')
        for path in (url, report):
            response = self.client.get(path)
            self.assertContains(response, 'Формат записи')
            self.assertContains(response, 'дата обращения')
            self.assertNotContains(response, '{access_date}')
        self.client.post(url, {'action': 'fields', 'field_url': 'https://example.org',
                               'field_access_date': '2024-02-29'})
        run_parse_for_list(item.reference_list)
        item.refresh_from_db()
        self.assertTrue(item.ready and item.type_locked)
        self.assertIn('29.02.2024', item.formatted_text)
        self.client.post(url, {'action': 'type', 'publication_type': 'auto'})
        item.refresh_from_db()
        self.assertFalse(item.type_locked)
        self.assertIsNone(item.publication_type)
        self.assertNotContains(self.client.get(report), 'Формат записи')
        self.client.post(url, {'action': 'type', 'publication_type': 'E_LIBRARY'})
        item.refresh_from_db()
        self.assertTrue(item.ready)

    def test_corrections_survive_recheck(self):
        saved = self.submit(BOOK)
        item = saved.items.get()
        url = reverse('reviews:item_detail', args=[item.pk])
        response = self.client.post(url, {'action': 'fields', 'field_title': 'Новый текст',
                                          'field_extent': '', 'field_year': '2020'})
        self.assertRedirects(response, url)
        for _ in range(2):
            self.client.post(reverse('reviews:list_parse', args=[saved.pk]))
            item.refresh_from_db()
            self.assertEqual(item.formatted_text, 'Петров П. П. Новый текст. — Москва : Наука, 2020.')
            self.assertEqual(item.raw_text, BOOK)
            self.assertEqual(item.parsed_fields.get(field_code='extent').source, 'manual')
            self.assertEqual(item.parsed_fields.get(field_code='year').source, 'auto')
        self.client.post(url, {'action': 'fields', 'field_year': ''})
        item.refresh_from_db()
        self.assertFalse(item.ready)
        self.assertEqual(item.parsed_fields.get(field_code='year').value, '')
        self.assertContains(self.client.get(url), 'Нет обязательного значения')

    def test_revise_keeps_original_resets_manual_fields(self):
        item = self.submit(BOOK).items.get()
        url = reverse('reviews:item_detail', args=[item.pk])
        self.client.post(url, {'action': 'fields', 'field_title': 'Старое название'})
        self.client.post(url, {'action': 'revise', 'text': ARTICLE})
        item.refresh_from_db()
        self.assertEqual(item.raw_text, BOOK)
        self.assertEqual(item.revised_text, ARTICLE)
        self.assertEqual(item.formatted_text, ARTICLE)
        self.assertFalse(item.parsed_fields.filter(source='manual').exists())
        self.assertEqual(self.client.post(url, {'action': 'revise', 'text': 'a\nb'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'action': 'fields', 'field_owner': '0'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'action': 'delete'}).status_code, 400)

    def test_navigation_and_escaping(self):
        saved = self.submit(BOOK + '\n<script>bad()</script>\n' + SITE)
        first, middle, last = saved.items.order_by('pk')
        response = self.client.get(reverse('reviews:item_detail', args=[middle.pk]))
        for item in (first, last):
            self.assertContains(response, reverse('reviews:item_detail', args=[item.pk]))
        self.assertNotContains(response, '<script>bad()')
        self.assertContains(response, '&lt;script&gt;')
        self.assertContains(response, 'После очистки')

    def test_block_partial_export(self):
        saved = self.submit(BOOK + '\n???\n' + ARTICLE.rstrip('.'))
        url = reverse('reviews:list_export_txt', args=[saved.pk])
        response = self.client.get(reverse('reviews:list_detail', args=[saved.pk]))
        self.assertEqual(response.context['blocked'], 1)
        self.assertEqual(response.context['ready'], 2)
        self.assertEqual(response.context['warnings'], 1)
        self.assertNotContains(response, 'Скачать TXT')
        self.assertEqual(self.client.get(url).status_code, 409)
        middle = saved.items.get(raw_text='???')
        self.client.post(reverse('reviews:item_detail', args=[middle.pk]), {'action': 'revise', 'text': SITE})
        response = self.client.get(url)
        self.assertEqual(response['Content-Type'], 'text/plain; charset=utf-8')
        self.assertIn('.txt', response['Content-Disposition'])
        self.assertEqual(response.content.decode(), '\r\n\r\n'.join([BOOK, SITE, ARTICLE]))

    def test_old_records_require_recheck(self):
        saved = ReferenceList.objects.create(owner=self.student, source_text=BOOK)
        ReferenceRaw.objects.create(owner=self.student, reference_list=saved, raw_text=BOOK,
                                    parse_status='parsed', formatted_text='Старый расчёт')
        url = reverse('reviews:list_export_txt', args=[saved.pk])
        self.assertEqual(self.client.get(url).status_code, 409)
        self.client.post(reverse('reviews:list_parse', args=[saved.pk]))
        self.assertEqual(self.client.get(url).content.decode(), BOOK)

    def test_conference_paper_with_missing_pages(self):
        raw = 'Доклад // Материалы учебной конференции.'
        saved = self.submit(raw)
        item = saved.items.get()
        self.assertEqual(item.publication_type.code, 'CONFERENCE_ARTICLE')
        self.assertEqual([(e['code'], e['field']) for e in item.issues if e['severity'] == 'error'],
                         [('missing', 'pages')])
        self.assertFalse(item.parsed_fields.filter(field_code='pages').exists())
        detail = reverse('reviews:item_detail', args=[item.pk])
        download = reverse('reviews:list_export_txt', args=[saved.pk])
        self.assertEqual(self.client.get(download).status_code, 409)
        report = self.client.get(reverse('reviews:list_detail', args=[saved.pk]))
        card = self.client.get(detail)
        for page in (report, card):
            self.assertContains(page, 'Формат записи')
            self.assertContains(page, 'С. Страницы')
            self.assertContains(page, f'href="{detail}#field_pages"')
            self.assertContains(page, 'Указать страницы')
            self.assertContains(page, 'без «С.»')
            self.assertNotContains(page, 'Заполните обязательное поле.')
        self.assertContains(card, 'id="field_pages"')
        self.assertEqual(saved.items.get().parsed_at, item.parsed_at)

        self.client.post(detail, {'action': 'fields', 'field_pages': '10-15'})
        self.client.post(reverse('reviews:list_parse', args=[saved.pk]))
        item.refresh_from_db()
        self.assertTrue(item.ready)
        self.assertEqual(item.raw_text, raw)
        self.assertEqual(item.parsed_fields.get(field_code='pages').value, '10–15')
        self.assertNotContains(self.client.get(detail), 'Указать страницы')
        for path in (detail, reverse('reviews:list_detail', args=[saved.pk])):
            self.assertNotContains(self.client.get(path), 'Формат записи')
        result = self.client.get(download)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.content.decode(), raw + ' — С. 10–15.')

    def test_conference_paper_export_after_page_correction(self):
        raw = 'Методика / И. И. Иванов // Материалы конференции. — С. 1–5.'
        saved = self.submit(raw)
        item = saved.items.get()
        detail = reverse('reviews:item_detail', args=[item.pk])
        page = self.client.get(detail)
        self.assertContains(page, 'name="field_authors_full"')
        self.assertNotContains(page, 'Формат записи')
        self.client.post(detail, {'action': 'fields', 'field_pages': '2–5'})
        self.client.post(reverse('reviews:list_parse', args=[saved.pk]))
        self.assertEqual(saved.items.get().raw_text, raw)
        result = self.client.get(reverse('reviews:list_export_txt', args=[saved.pk]))
        self.assertEqual(result.content.decode(), 'Методика / И. И. Иванов // Материалы конференции. — С. 2–5.')

    def test_specialist_changes_affect_only_new_checks(self):
        saved = self.submit(BOOK)
        profile = profiles()['BOOK_1_3']
        url = reverse('references:profile_edit', args=[profile.code])
        download = reverse('reviews:list_export_txt', args=[saved.pk])
        self.client.force_login(self.specialist)
        original = saved.items.get()
        response = self.client.post(url, {'required': list(profile.required), 'template': '{title}'})
        self.assertContains(response, 'Состав полей')
        data = {'template': 'Книга. ' + profile.template, 'required': list(profile.required)}
        self.assertRedirects(self.client.post(url, data), reverse('core:rules'))
        self.assertEqual(self.client.get(download).content.decode(), BOOK)
        card = self.client.get(reverse('reviews:item_detail', args=[original.pk]))
        report = self.client.get(reverse('reviews:list_detail', args=[saved.pk]))
        self.assertContains(card, 'Правила изменились')
        for page in (card, report):
            self.assertNotContains(page, 'Формат записи')
        self.assertEqual(saved.items.get().parsed_at, original.parsed_at)
        self.client.post(reverse('reviews:list_parse', args=[saved.pk]))
        self.assertEqual(self.client.get(download).content.decode(), 'Книга. ' + BOOK)
        self.assertNotEqual(saved.items.get().rule_version, original.rule_version)
        data['required'].append('isbn')
        self.client.post(url, data)
        self.client.post(reverse('reviews:list_parse', args=[saved.pk]))
        self.assertEqual(self.client.get(download).status_code, 409)
        self.assertIn('isbn', [e['field'] for e in saved.items.get().issues])
        for name, pk in [('item_detail', original.pk), ('list_detail', saved.pk)]:
            page = self.client.get(reverse('reviews:' + name, args=[pk]))
            self.assertContains(page, 'Книга. Фамилия И. О.* Заглавие*')

    def test_new_custom_profile(self):
        self.client.force_login(self.superadmin)
        url = reverse('litref_admin:references_publicationtype_add')
        form = {
            'code': 'MAP', 'name': 'Карта', 'category': 'прочее', 'is_active': 'on',
            'parent': PublicationType.objects.get(code='SINGLE').pk,
            'type_fields-TOTAL_FORMS': 2, 'type_fields-INITIAL_FORMS': 0,
            'template-TOTAL_FORMS': 1, 'template-INITIAL_FORMS': 0,
            'template-0-template_text': '{title}. Масштаб {scale}', '_save': 'Сохранить',
        }
        for i, key in enumerate(['title', 'scale']):
            prefix = f'type_fields-{i}-'
            form.update({prefix + 'field_code': key, prefix + 'position': i + 1,
                         prefix + 'is_required': 'on', prefix + 'is_active': 'on'})
        self.assertEqual(self.client.post(url, form).status_code, 302)
        custom = PublicationType.objects.get(code='MAP')
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse('core:rules')), 'Карта')
        self.assertContains(self.client.get(reverse('generator:index')), 'Карта')
        item = self.submit('Атлас').items.get()
        url = reverse('reviews:item_detail', args=[item.pk])
        self.client.post(url, {'action': 'type', 'publication_type': 'MAP'})
        self.assertContains(self.client.get(url), 'Заглавие*. Масштаб scale*.')
        self.client.post(url, {'action': 'fields', 'field_scale': '1:200'})
        item.refresh_from_db()
        self.assertEqual(item.formatted_text, 'Атлас. Масштаб 1:200.')
        custom.is_active = False
        custom.save()
        self.assertNotContains(self.client.get(reverse('generator:index')), 'Карта')
        self.assertNotContains(self.client.get(url), 'Формат записи')
        self.client.post(url, {'action': 'check'})
        item.refresh_from_db()
        self.assertFalse(item.ready)

    def test_isolation_and_employee_access(self):
        saved = self.submit()
        item = saved.items.get()
        urls = [reverse('reviews:' + name, args=[saved.pk]) for name in
                ('list_detail', 'list_export_txt', 'list_parse')]
        urls.append(reverse('reviews:item_detail', args=[item.pk]))
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse('reviews:index')), saved.title)
        for url in urls:
            for method in (self.client.get, self.client.post):
                response = method(url, {'action': 'fields', 'field_title': 'Чужое'})
                self.assertIn(response.status_code, (404, 405), url)
        item.refresh_from_db()
        self.assertEqual(item.formatted_text, BOOK)
        for user in [self.employee, self.specialist, self.superadmin]:
            self.client.force_login(user)
            for url in (urls[0], urls[1], urls[3]):
                self.assertEqual(self.client.get(url).status_code, 200)
            self.assertRedirects(self.client.post(urls[2]), urls[0])
            self.assertRedirects(self.client.post(urls[3], {'action': 'check'}), urls[3])
            self.assertEqual(self.submit().owner, user)

    def test_statistics_do_not_infer_generator_from_missing_list(self):
        saved = self.submit(BOOK + '\n???')
        run_parse_for_list(saved)
        legacy = ReferenceRaw.objects.create(owner=self.student, raw_text='Из архива', origin='legacy')
        self.assertContains(self.client.get(reverse('reviews:index')), legacy.raw_text)
        self.client.force_login(self.specialist)
        stats = self.client.get(reverse('reviews:stats')).context['counts']
        self.assertEqual(stats, {'imported': 2, 'generated': 0, 'legacy': 1,
                                 'pending': 1, 'ready': 1, 'blocked': 1})

    def test_rollback(self):
        saved = self.submit()
        item = saved.items.get()
        old = list(item.parsed_fields.order_by('id').values())
        with patch.object(ReferenceParsedField.objects, 'bulk_create', side_effect=IntegrityError('ошибка')):
            with self.assertRaises(IntegrityError):
                run_parse_for_list(saved)
            with self.assertRaises(IntegrityError):
                self.client.post(reverse('references:create'), {'text': ARTICLE})
        self.assertEqual(ReferenceList.objects.count(), 1)
        self.assertEqual(item.parsed_at, saved.items.get().parsed_at)
        self.assertEqual(list(item.parsed_fields.order_by('id').values()), old)

    def test_large_list_and_read_queries(self):
        saved = self.submit('\n'.join([BOOK] * 500))
        self.assertEqual(saved.items.count(), 500)
        for name in ('list_detail', 'list_export_txt'):
            url = reverse('reviews:' + name, args=[saved.pk])
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertLessEqual(len(queries), 5)
            self.assertGreaterEqual(response.content.decode().count(BOOK), 500)


class GeneratorTests(Scenario):
    def start(self, code='E_LIBRARY'):
        self.profile = profiles()[code]
        response = self.client.post(reverse('generator:index'), {
            'publication_type_id': self.profile.publication_type.pk})
        self.session = GeneratorSession.objects.latest('pk')
        self.step = reverse('generator:step', args=[self.session.pk])
        self.preview = reverse('generator:preview', args=[self.session.pk])
        self.assertRedirects(response, self.step)
        self.save = {'action': 'save', 'version': self.profile.version}

    def fill(self, values):
        for key in self.profile.keys:
            response = self.client.post(self.step, {'key': key, 'value': values.get(key, '')})
            self.assertEqual(response.status_code, 302, key)
        self.assertRedirects(response, self.preview)

    def test_select_active_profile_only(self):
        for value in ['', 'abc', PublicationType.objects.get(code='SINGLE').pk]:
            response = self.client.post(reverse('generator:index'), {'publication_type_id': value})
            self.assertEqual(response.status_code, 400)
        self.assertFalse(GeneratorSession.objects.exists())

    def test_required_back_resume_and_bypass(self):
        self.start()
        self.assertContains(self.client.get(reverse('generator:index')), self.step)
        self.assertRedirects(self.client.get(self.preview), self.step)
        self.assertRedirects(self.client.post(self.preview, self.save), self.step)
        self.assertContains(self.client.post(self.step, {'value': ''}), 'Заполните обязательное поле')
        self.assertFalse(self.session.answers.exists())
        self.client.post(self.step, {'value': 'Портал'})
        self.assertRedirects(self.client.post(self.step, {'action': 'back'}), self.step)
        self.assertContains(self.client.get(self.step), 'value="Портал"')
        self.client.post(self.step, {'value': 'Сайт'})
        self.client.post(self.step, {'value': ''})
        self.assertContains(self.client.post(self.step, {'value': 'oops'}), 'Проверьте адрес')
        self.client.post(self.step, {'value': 'https://example.org'})
        self.assertContains(self.client.post(self.step, {'value': '31.04.2025'}), 'существующую дату')
        self.assertFalse(ReferenceRaw.objects.exists())
        self.assertEqual(self.session.answers.get(field_code='title').value, 'Сайт')

    def test_preview_save_recheck_stats(self):
        self.start()
        self.fill({'title': 'Электронная библиотека', 'url': 'https://example.org', 'access_date': '2025-01-01'})
        self.assertContains(self.client.get(self.preview), SITE)
        self.assertRedirects(self.client.post(self.preview, {'action': 'back'}), self.step)
        self.assertRedirects(self.client.post(self.step, {'value': ''}), self.preview)
        self.assertContains(self.client.post(self.preview, {'version': 'old'}), 'актуальный вариант')
        self.assertFalse(ReferenceRaw.objects.exists())
        response = self.client.post(self.preview, self.save)
        item = ReferenceRaw.objects.get()
        self.assertRedirects(response, reverse('reviews:list_detail', args=[item.reference_list_id]))
        self.assertEqual(item.origin, 'generator')
        self.assertEqual(item.raw_text, SITE)
        self.assertEqual(item.formatted_text, SITE)
        self.assertEqual(item.reference_list.owner, self.student)
        self.assertEqual(item.parsed_fields.get(field_code='url').source, 'manual')
        run_parse_for_list(item.reference_list)
        item.refresh_from_db()
        self.assertEqual(item.formatted_text, SITE)
        self.assertEqual(self.client.get(reverse('reviews:list_export_txt', args=[item.reference_list_id]))
                         .content.decode(), SITE)
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, SESSION_DONE)
        self.assertEqual(self.client.post(self.preview, self.save).status_code, 404)
        self.assertEqual(ReferenceRaw.objects.count(), 1)
        self.client.force_login(self.specialist)
        stats = self.client.get(reverse('reviews:stats')).context
        self.assertEqual(stats['counts']['generated'], 1)
        self.assertEqual(stats['counts']['imported'], 0)
        self.assertEqual(stats['sessions'], {'total': 1, 'done': 1})

    def test_partial_group_cannot_be_lost(self):
        self.start('LEGISLATION')
        self.fill({'law_title': 'Об образовании', 'law_number': '273-ФЗ',
                   'adoption_date': '29.12.2012', 'city': 'Москва'})
        self.assertContains(self.client.post(self.preview, self.save), 'Группа полей заполнена частично')
        self.assertFalse(ReferenceRaw.objects.exists())
        self.client.post(self.preview, {'action': 'back'})
        self.assertEqual(self.client.get(self.step).context['field']['field_code'], 'publisher')

    def test_same_profile_for_import_and_wizard(self):
        p = profiles()['E_LIBRARY']
        self.client.force_login(self.specialist)
        self.client.post(reverse('references:profile_edit', args=[p.code]), {
            'template': 'Каталог. ' + p.template, 'required': list(p.required)})
        self.client.force_login(self.student)
        item = self.submit(SITE).items.get()
        self.start()
        self.fill({'title': 'Электронная библиотека', 'url': 'https://example.org', 'access_date': '2025-01-01'})
        preview = self.client.get(self.preview)
        self.assertEqual(preview.context['text'], item.formatted_text)
        self.assertEqual(item.formatted_text, 'Каталог. ' + SITE)

    def test_drafts_private_for_all_roles(self):
        self.start()
        self.client.post(self.step, {'key': 'title', 'value': 'Личный черновик'})
        for user in [self.other, self.employee, self.specialist, self.superadmin]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('generator:index')).status_code, 200)
            self.assertNotContains(self.client.get(reverse('generator:index')), self.step)
            for url in [self.step, self.preview]:
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.post(url, self.save).status_code, 404)
        self.assertEqual(self.session.answers.get().value, 'Личный черновик')
        self.client.force_login(self.superadmin)
        for name in ['generatorsession', 'generatoranswer']:
            url = reverse('litref_admin:references_' + name + '_changelist')
            response = self.client.get(url)
            self.assertEqual(response.context['cl'].result_count, 0)

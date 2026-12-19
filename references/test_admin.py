"""Редактирование элементов библиографического описания через формы Django admin."""
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from .models import PublicationType, PublicationTypeField
from .services.profiles import profiles


class PublicationTypeAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user('admin', role='superadmin')
        cls.pt = PublicationType.objects.get(code='E_LIBRARY')
        cls.field = cls.pt.type_fields.get(field_code='content_type')
        cls.template = cls.pt.template
        cls.edit_type = reverse('litref_admin:references_publicationtype_change', args=[cls.pt.pk])
        cls.list_fields = reverse('litref_admin:references_publicationtypefield_changelist')

    def setUp(self):
        self.client.force_login(self.admin)

    def delete_url(self, field):
        return reverse('litref_admin:references_publicationtypefield_delete', args=[field.pk])

    def inline_data(self, *, delete=True):
        data = {
            'name': self.pt.name, 'category': self.pt.category, 'code': self.pt.code,
            'parent': self.pt.parent_id, 'is_active': 'on', '_save': 'Сохранить',
            'template-TOTAL_FORMS': 1, 'template-INITIAL_FORMS': 1,
            'template-0-id': self.template.pk, 'template-0-template_text': self.template.template_text,
        }
        fields = list(self.pt.type_fields.all())
        data['type_fields-TOTAL_FORMS'] = data['type_fields-INITIAL_FORMS'] = len(fields)
        for i, field in enumerate(fields):
            prefix = f'type_fields-{i}-'
            data[prefix + 'id'] = field.pk
            data[prefix + 'field_code'] = field.field_code
            data[prefix + 'position'] = field.position
            if field.is_active:
                data[prefix + 'is_active'] = 'on'
            if field.is_required:
                data[prefix + 'is_required'] = 'on'
            if delete and field.pk == self.field.pk:
                data[prefix + 'DELETE'] = 'on'
        return data

    def test_field_links_open_type_editor_with_labels_and_template(self):
        row_id = f'element-{self.field.pk}'
        listing = self.client.get(self.list_fields, {'publication_type__id__exact': self.pt.pk})
        self.assertContains(listing, f'href="{self.edit_type}#{row_id}"')
        types = self.client.get(reverse('litref_admin:references_publicationtype_changelist'))
        self.assertContains(types, f'href="{self.edit_type}#type_fields-group"')
        page = self.client.get(self.edit_type)
        self.assertContains(page, '<h1>Изменить тип публикации</h1>', html=True)
        self.assertContains(page, f'id="{row_id}"')
        self.assertContains(page, 'Тип ресурса')
        self.assertContains(page, 'id="type_fields-group"')
        self.assertContains(page, 'name="template-0-template_text"')
        for key in ('field_code', 'position', 'is_required', 'is_active', 'DELETE'):
            self.assertContains(page, f'name="type_fields-0-{key}"')
        add = self.client.get(reverse('litref_admin:references_publicationtype_add'))
        self.assertContains(add, '<h1>Добавить тип публикации</h1>', html=True)

    def test_change_type_field_and_template_in_one_save(self):
        data = self.inline_data(delete=False)
        data['name'] = 'Учебная библиотека'
        index = next(i for i in range(data['type_fields-TOTAL_FORMS'])
                     if data[f'type_fields-{i}-id'] == self.field.pk)
        data[f'type_fields-{index}-position'] = 20
        data[f'type_fields-{index}-is_required'] = 'on'
        data['template-0-template_text'] = self.template.template_text.replace(
            '[[. — {content_type}]]', '. — {content_type}')
        self.assertEqual(self.client.post(self.edit_type, data).status_code, 302)
        profile = profiles()[self.pt.code]
        self.assertEqual(profile.publication_type.name, data['name'])
        self.assertEqual(profile.keys[-1], 'content_type')
        self.assertIn('content_type', profile.required)
        self.assertEqual(profile.template, data['template-0-template_text'])
        self.assertFalse(profile.problem)

    def test_new_field_needs_a_matching_template(self):
        data = self.inline_data(delete=False)
        prefix = f"type_fields-{data['type_fields-TOTAL_FORMS']}-"
        data['type_fields-TOTAL_FORMS'] += 1
        data.update({prefix + 'field_code': 'note', prefix + 'position': 15, prefix + 'is_active': 'on'})
        self.assertContains(self.client.post(self.edit_type, data), 'Добавьте в шаблон {note}')
        self.assertFalse(self.pt.type_fields.filter(field_code='note').exists())
        data['template-0-template_text'] += '[[. — {note}]]'
        self.assertEqual(self.client.post(self.edit_type, data).status_code, 302)
        profile = profiles()[self.pt.code]
        self.assertIn('note', profile.keys)
        self.assertFalse(profile.problem)

    def test_referenced_field_protected_on_confirmation_and_post(self):
        url = self.delete_url(self.field)
        for response in (self.client.get(url), self.client.post(url, {'post': 'yes'})):
            self.assertContains(response, '{content_type}')
            self.assertContains(response, self.edit_type)
            self.assertNotContains(response, 'name="post"')
        self.assertTrue(self.pt.type_fields.filter(pk=self.field.pk).exists())

    def test_unused_field_with_similar_code_can_be_deleted(self):
        unused = self.pt.type_fields.create(field_code='content', is_active=False)
        response = self.client.post(self.delete_url(unused), {'post': 'yes'})
        self.assertRedirects(response, self.list_fields)
        self.assertFalse(self.pt.type_fields.filter(pk=unused.pk).exists())

    def test_delete_rechecks_template_after_confirmation_page(self):
        field = self.pt.type_fields.create(field_code='note', is_required=False)
        url = self.delete_url(field)
        self.assertContains(self.client.get(url), 'name="post"')
        self.template.template_text += '[[. — {note}]]'
        self.template.save()
        self.assertContains(self.client.post(url, {'post': 'yes'}), '{note}')
        self.assertTrue(self.pt.type_fields.filter(pk=field.pk).exists())

    def test_cannot_remove_used_code_by_changing_field_alone(self):
        url = reverse('litref_admin:references_publicationtypefield_change', args=[self.field.pk])
        data = {'field_code': self.field.field_code, 'publication_type': self.pt.pk, 'is_active': 'on',
                'position': self.field.position, 'display_order': self.field.display_order, '_save': 'Сохранить'}
        other = PublicationType.objects.get(code='BOOK_1_3')
        for change in ({'field_code': 'media'}, {'is_active': ''}, {'publication_type': other.pk}):
            with self.subTest(change=change):
                response = self.client.post(url, {**data, **change})
                self.assertContains(response, 'использует {content_type}')
                self.assertTrue(self.pt.type_fields.filter(pk=self.field.pk, field_code='content_type',
                                                           is_active=True).exists())
        response = self.client.post(url, {**data, 'position': 20})
        self.assertRedirects(response, self.list_fields)
        self.field.refresh_from_db()
        self.assertEqual(self.field.position, 20)

    def test_bulk_delete_unused_fields(self):
        ids = [self.pt.type_fields.create(field_code=key, is_active=False).pk for key in ('note', 'volume')]
        data = {'action': 'delete_selected', '_selected_action': ids}
        self.assertContains(self.client.post(self.list_fields, data), 'name="post"')
        self.assertRedirects(self.client.post(self.list_fields, {**data, 'post': 'yes'}), self.list_fields)
        self.assertFalse(self.pt.type_fields.filter(pk__in=ids).exists())

    def test_bulk_delete_blocks_entire_selection_if_one_field_is_used(self):
        other = PublicationType.objects.get(code='BOOK_1_3')
        unused = other.type_fields.create(field_code='url', is_active=False)
        used = self.pt.type_fields.get(field_code='url')
        data = {'action': 'delete_selected', '_selected_action': [used.pk, unused.pk]}
        for stage in ({}, {'post': 'yes'}):
            response = self.client.post(self.list_fields, {**data, **stage})
            self.assertContains(response, '{url}')
            self.assertContains(response, self.edit_type)
            self.assertNotContains(response, 'name="post"')
        self.assertEqual(PublicationTypeField.objects.filter(pk__in=[used.pk, unused.pk]).count(), 2)

    def test_inline_delete_with_old_template_keeps_original_data(self):
        data = self.inline_data()
        data['name'] = 'Новое название'
        response = self.client.post(self.edit_type, data)
        self.assertContains(response, 'Уберите из шаблона')
        self.assertContains(response, '{content_type}')
        self.assertTrue(self.pt.type_fields.filter(pk=self.field.pk).exists())
        self.assertEqual(PublicationType.objects.get(pk=self.pt.pk).name, self.pt.name)

    def test_inline_delete_rejects_empty_optional_group(self):
        data = self.inline_data()
        data['template-0-template_text'] = self.template.template_text.replace('{content_type}', '')
        response = self.client.post(self.edit_type, data)
        self.assertContains(response, 'В каждом условном фрагменте должно быть поле')
        self.assertTrue(self.pt.type_fields.filter(pk=self.field.pk).exists())
        self.assertEqual(PublicationType.objects.get(pk=self.pt.pk).template.template_text,
                         self.template.template_text)

    def test_inline_deactivation_requires_template_change(self):
        data = self.inline_data()
        delete_key = next(key for key in data if key.endswith('-DELETE'))
        data.pop(delete_key)
        data.pop(delete_key.removesuffix('DELETE') + 'is_active')
        self.assertContains(self.client.post(self.edit_type, data), 'Уберите из шаблона {content_type}')
        self.field.refresh_from_db()
        self.assertTrue(self.field.is_active)

    def test_inline_delete_does_not_allow_removing_template_instead(self):
        data = self.inline_data()
        data['template-0-DELETE'] = 'on'
        response = self.client.post(self.edit_type, data)
        self.assertContains(response, 'Сохраните шаблон оформления')
        self.assertTrue(self.pt.type_fields.filter(pk=self.field.pk).exists())
        self.assertEqual(PublicationType.objects.get(pk=self.pt.pk).template.pk, self.template.pk)

    def test_inline_delete_and_template_change_save_together(self):
        data = self.inline_data()
        data['template-0-template_text'] = self.template.template_text.replace('[[. — {content_type}]]', '')
        positions = dict(self.pt.type_fields.exclude(pk=self.field.pk).values_list('pk', 'position'))
        response = self.client.post(self.edit_type, data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(dict(self.pt.type_fields.values_list('pk', 'position')), positions)
        profile = profiles()[self.pt.code]
        self.assertNotIn('content_type', profile.keys)
        self.assertEqual(profile.template, data['template-0-template_text'])
        self.assertFalse(profile.problem)

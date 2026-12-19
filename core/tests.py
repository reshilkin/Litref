from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from references.models import ReferenceList
from references.services.profiles import profiles


class PageTests(TestCase):
    def test_public_rules(self):
        self.assertContains(self.client.get(reverse('core:home')), 'Войти для проверки')
        page = self.client.get(reverse('core:rules'))
        for p in profiles().values():
            self.assertContains(page, f'id="type-{p.code}"')
        self.assertContains(page, 'Обязательные поля')
        self.assertContains(page, 'Методы анализа данных')
        self.assertNotContains(page, 'Изменить правила')

    def test_list_pagination(self):
        user = User.objects.create_user('reader')
        self.client.force_login(user)
        ReferenceList.objects.bulk_create([ReferenceList(owner=user, title=f'Список {i}') for i in range(21)])
        response = self.client.get(reverse('reviews:index'))
        self.assertEqual(len(response.context['lists']), 20)
        self.assertContains(response, '?page=2')
        self.assertContains(self.client.get(reverse('reviews:index'), {'page': 2}), 'Список 0')

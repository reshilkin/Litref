"""Ограничения проверяются на сервере, включая прямые POST."""
from io import StringIO

from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import User


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user('reader')
        cls.employee = User.objects.create_user('clerk', role='employee')
        cls.specialist = User.objects.create_user('specialist', role='specialist')
        cls.admin = User.objects.create_user('director', role='superadmin')
        cls.data = {'username': 'new_user', 'role': 'superadmin',
                    'password1': 'test-Reading.73', 'password2': 'test-Reading.73'}

    def test_guest_redirected_before_role_checks(self):
        for name, args in [
            ('reviews:index', []), ('reviews:stats', []), ('reviews:item_detail', [1]),
            ('reviews:list_detail', [1]), ('reviews:list_export_txt', [1]),
            ('reviews:list_parse', [1]), ('generator:index', []), ('generator:step', [1]),
            ('generator:preview', [1]), ('references:create', []),
            ('accounts:user_list', []), ('references:profile_edit', ['E_LIBRARY']),
        ]:
            url = reverse(name, args=args)
            for method in [self.client.get, self.client.post]:
                self.assertRedirects(method(url), reverse('accounts:login') + '?next=' + url)

    def test_registration_cannot_choose_role(self):
        response = self.client.post(reverse('accounts:register'), {**self.data, 'is_superuser': 'on'})
        self.assertRedirects(response, reverse('accounts:login'))
        user = User.objects.get(username='new_user')
        self.assertTrue(user.is_student_role)
        self.assertFalse(user.is_superadministrator or user.is_staff)
        self.assertTrue(self.client.login(username=user.username, password=self.data['password1']))

    def test_roles_and_direct_requests(self):
        restricted = [
            reverse('reviews:stats'), reverse('accounts:user_create'), reverse('accounts:user_list'),
            reverse('references:profile_edit', args=['E_LIBRARY']),
        ]
        admin_only = [reverse('accounts:user_edit', args=[self.admin.pk]),
                      reverse('accounts:user_deactivate', args=[self.admin.pk])]
        for user in [self.employee, self.student, self.specialist]:
            self.client.force_login(user)
            for url in restricted + admin_only:
                if user == self.specialist and url in restricted:
                    self.assertEqual(self.client.get(url).status_code, 200)
                else:
                    self.assertEqual(self.client.get(url).status_code, 403)
                    self.assertEqual(self.client.post(url, self.data).status_code, 403)
            self.assertEqual(self.client.get(reverse('litref_admin:index')).status_code, 302)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active and self.admin.is_superadministrator)

    def test_specialist_creates_employees_only(self):
        self.client.force_login(self.specialist)
        url = reverse('accounts:user_create')
        for role in ['student', 'specialist', 'superadmin']:
            self.assertEqual(self.client.post(url, {**self.data, 'role': role}).status_code, 200)
            self.assertFalse(User.objects.filter(username='new_user').exists())
        response = self.client.post(url, {**self.data, 'role': 'employee'})
        self.assertRedirects(response, reverse('accounts:user_list'))
        self.assertTrue(User.objects.get(username='new_user').is_employee)
        listing = self.client.get(response.url)
        self.assertContains(listing, 'new_user')
        self.assertNotContains(listing, 'director')
        self.assertNotContains(listing, reverse('accounts:user_edit', args=[self.employee.pk]))

    def test_administrator_access_and_deactivation(self):
        root = User.objects.create_superuser(username='root', password='test-only')
        for user in [self.admin, root]:
            self.assertFalse(user.is_student_role)
            self.assertTrue(user.is_staff)
            self.client.force_login(user)
            for name in ['litref_admin:index', 'litref_admin:references_publicationtype_add',
                         'accounts:user_list', 'reviews:stats']:
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
            self.client.post(reverse('accounts:user_deactivate', args=[user.pk]))
            self.client.post(reverse('accounts:user_edit', args=[user.pk]),
                             {'username': user.username, 'role': 'student'})
            user.refresh_from_db()
            self.assertTrue(user.is_active and user.is_superadministrator)
        url = reverse('accounts:user_edit', args=[self.student.pk])
        self.assertRedirects(self.client.post(url, {'role': 'employee', 'username': self.student.username,
                                                    'is_active': 'on'}), reverse('accounts:user_list'))
        self.student.refresh_from_db()
        self.assertTrue(self.student.is_employee)
        self.client.post(reverse('accounts:user_deactivate', args=[self.student.pk]))
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)

    def test_demo_accounts_development_only(self):
        with self.assertRaises(CommandError):
            call_command('create_test_users', stdout=StringIO())
        with self.settings(DEBUG=True):
            for _ in range(2):
                call_command('create_test_users', stdout=StringIO())
        self.assertEqual(User.objects.filter(username='employee').count(), 1)

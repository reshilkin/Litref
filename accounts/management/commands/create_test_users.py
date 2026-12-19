from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth import get_user_model

from accounts.constants import ROLE_SPECIALIST, ROLE_EMPLOYEE, ROLE_STUDENT

User = get_user_model()

# Тестовые пользователи (суперюзер создаётся отдельно: createsuperuser)
TEST_USERS = [
    {'username': 'specialist', 'role': ROLE_SPECIALIST, 'email': 'specialist@test.local', 'first_name': 'Специалист', 'last_name': 'Тестов'},
    {'username': 'employee', 'role': ROLE_EMPLOYEE, 'email': 'employee@test.local', 'first_name': 'Сотрудник', 'last_name': 'Тестов'},
    {'username': 'student', 'role': ROLE_STUDENT, 'email': 'student@test.local', 'first_name': 'Студент', 'last_name': 'Тестов'},
]
DEFAULT_PASSWORD = 'testpass123'


class Command(BaseCommand):
    help = 'Создаёт тестовых пользователей ролей Специалист, Сотрудник, Студент (пароль: testpass123).'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true', help='Обновить пароль у существующих')

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Тестовые пользователи доступны только при DEBUG=True.')
        force = options['force']
        for original in TEST_USERS:
            data = original.copy()
            username = data['username']
            role = data.pop('role')
            if User.objects.filter(username=username).exists():
                if force:
                    u = User.objects.get(username=username)
                    u.set_password(DEFAULT_PASSWORD)
                    u.role = role
                    u.save()
                    self.stdout.write(self.style.SUCCESS(f'Обновлён: {username}'))
                else:
                    self.stdout.write(self.style.WARNING(f'Пропущен (уже есть): {username}'))
                continue
            user = User.objects.create_user(password=DEFAULT_PASSWORD, role=role, **data)
            self.stdout.write(self.style.SUCCESS(f'Создан: {username} ({user.role_display()})'))
        self.stdout.write(self.style.SUCCESS(f'Пароль для всех: {DEFAULT_PASSWORD}'))

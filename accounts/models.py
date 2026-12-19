from django.db import models
from django.contrib.auth.models import AbstractUser

from .constants import ROLE_CHOICES, ROLE_SUPERADMIN, ROLE_ORDER


class User(AbstractUser):
    """Кастомная модель пользователя с полем роли."""

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default=ROLE_CHOICES[-1][0],  # Студент по умолчанию
        verbose_name='Роль',
    )

    class Meta:
        verbose_name = 'Пользователь'
        verbose_name_plural = 'Пользователи'

    def __str__(self):
        return self.username

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = ROLE_SUPERADMIN
        self.is_staff = self.role == ROLE_SUPERADMIN
        if kwargs.get('update_fields') and {'role', 'is_superuser'} & set(kwargs['update_fields']):
            kwargs['update_fields'] = set(kwargs['update_fields']) | {'role', 'is_staff'}
        super().save(*args, **kwargs)

    def has_perm(self, perm, obj=None):
        return (self.is_active and self.is_superadministrator) or super().has_perm(perm, obj)

    def has_module_perms(self, app_label):
        return (self.is_active and self.is_superadministrator) or super().has_module_perms(app_label)

    @property
    def is_superadministrator(self):
        """СуперАдминистратор: полный доступ (superuser или роль СуперАдминистратор)."""
        return self.is_superuser or self.role == ROLE_SUPERADMIN

    @property
    def is_specialist(self):
        return self.role == 'specialist'

    @property
    def is_employee(self):
        return self.role == 'employee'

    @property
    def is_student_role(self):
        return self.role == 'student' and not self.is_superuser

    def role_display(self):
        role = ROLE_SUPERADMIN if self.is_superuser else self.role
        return dict(ROLE_CHOICES).get(role, role)

    @staticmethod
    def role_is_at_least(role_a, min_role):
        """Проверка: роль role_a не ниже min_role по иерархии."""
        return ROLE_ORDER.get(role_a, 0) >= ROLE_ORDER.get(min_role, 0)

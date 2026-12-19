from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from .constants import ROLE_SUPERADMIN, ROLE_SPECIALIST, ROLE_EMPLOYEE, ROLE_STUDENT


def _user_role(user):
    """Эффективная роль: superuser считается СуперАдминистратором."""
    if not user.is_authenticated:
        return None
    if user.is_superuser:
        return ROLE_SUPERADMIN
    return user.role


class RoleRequiredMixin(LoginRequiredMixin):
    """Доступ только для пользователей с одной из указанных ролей."""

    allowed_roles = []  # список ролей, например [ROLE_SPECIALIST, ROLE_SUPERADMIN]

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        role = _user_role(request.user)
        if role not in self.allowed_roles:
            raise PermissionDenied('Недостаточно прав для этой страницы.')
        return super().dispatch(request, *args, **kwargs)


class SuperAdminRequiredMixin(RoleRequiredMixin):
    """Только СуперАдминистратор (и superuser)."""

    allowed_roles = [ROLE_SUPERADMIN]


class SpecialistRequiredMixin(RoleRequiredMixin):
    """Специалист или СуперАдминистратор."""

    allowed_roles = [ROLE_SPECIALIST, ROLE_SUPERADMIN]


class EmployeeRequiredMixin(RoleRequiredMixin):
    """Сотрудник, Специалист или СуперАдминистратор (просмотр проверок)."""

    allowed_roles = [ROLE_EMPLOYEE, ROLE_SPECIALIST, ROLE_SUPERADMIN]


class StudentRequiredMixin(RoleRequiredMixin):
    """Любой авторизованный (в т.ч. Студент) — доступ к своим проверкам."""

    allowed_roles = [ROLE_STUDENT, ROLE_EMPLOYEE, ROLE_SPECIALIST, ROLE_SUPERADMIN]


def role_required(*roles):
    """Декоратор для function-based views: допуск только указанных ролей."""

    def decorator(view_func):
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                from django.contrib.auth.views import redirect_to_login
                return redirect_to_login(request.get_full_path())
            r = _user_role(request.user)
            if r not in roles:
                raise PermissionDenied('Недостаточно прав.')
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator

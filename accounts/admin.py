from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth import get_user_model

User = get_user_model()


class LitrefAdminSite(admin.AdminSite):
    """Ограничение доступа к админке: только СуперАдминистратор (и superuser)."""

    site_header = 'Litref — Администрирование'
    site_title = 'Litref Admin'

    def has_permission(self, request):
        if not request.user.is_authenticated:
            return False
        return request.user.is_active and request.user.is_superadministrator


litref_admin_site = LitrefAdminSite(name='litref_admin')


@admin.register(User, site=litref_admin_site)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_active', 'is_staff')
    list_filter = ('role', 'is_active', 'is_staff')
    search_fields = ('username', 'email', 'first_name', 'last_name')
    ordering = ('username',)

    fieldsets = BaseUserAdmin.fieldsets + (
        ('Роль', {'fields': ('role',)}),
    )

    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Роль', {'fields': ('role',)}),
    )


# Регистрируем стандартные модели auth в нашей админке (только для SuperAdmin)
from django.contrib.auth.models import Group

litref_admin_site.register(Group)

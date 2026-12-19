from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.shortcuts import redirect, get_object_or_404
from django.urls import reverse_lazy
from django.views.generic import ListView, CreateView, UpdateView, View

from .forms import UserCreateForm, UserEditFormFull, UserRegisterForm
from .mixins import SpecialistRequiredMixin, SuperAdminRequiredMixin
from .constants import ROLE_EMPLOYEE, ROLE_SUPERADMIN, ROLE_CHOICES

User = get_user_model()


class RegisterView(CreateView):
    """Регистрация нового пользователя. Роль по умолчанию — Студент."""

    model = User
    form_class = UserRegisterForm
    template_name = 'accounts/register.html'
    success_url = reverse_lazy('accounts:login')

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('core:home')
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, 'Регистрация прошла успешно. Войдите в систему.')
        return response


class UserListView(SpecialistRequiredMixin, ListView):
    """Управление пользователями: список. Доступ — Специалист и СуперАдминистратор."""

    model = User
    template_name = 'accounts/user_list.html'
    context_object_name = 'users'
    paginate_by = 20

    def get_queryset(self):
        qs = User.objects.all().order_by('username')
        if not self.request.user.is_superadministrator:
            qs = qs.filter(role=ROLE_EMPLOYEE, is_superuser=False)
        role = self.request.GET.get('role')
        if role:
            qs = qs.filter(role=role)
        search = self.request.GET.get('q', '').strip()
        if search:
            qs = qs.filter(
                Q(username__icontains=search) |
                Q(email__icontains=search) |
                Q(first_name__icontains=search) |
                Q(last_name__icontains=search)
            )
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['is_superadmin'] = self.request.user.is_superadministrator
        ctx['role_choices'] = ROLE_CHOICES
        return ctx


class UserCreateView(SpecialistRequiredMixin, CreateView):
    """Создание пользователя. СуперАдмин — любая роль, Специалист — только Сотрудник."""

    model = User
    form_class = UserCreateForm
    template_name = 'accounts/user_form.html'
    success_url = reverse_lazy('accounts:user_list')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if self.request.user.is_superadministrator:
            kwargs['allowed_roles'] = None  # все роли
        else:
            kwargs['allowed_roles'] = [ROLE_EMPLOYEE]
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, 'Пользователь успешно создан.')
        return super().form_valid(form)


class UserEditView(SuperAdminRequiredMixin, UpdateView):
    """Только суперадминистратор управляет существующими учётными записями."""

    model = User
    template_name = 'accounts/user_form.html'
    context_object_name = 'edit_user'

    form_class = UserEditFormFull

    def form_valid(self, form):
        if self.object.pk == self.request.user.pk and not form.cleaned_data['is_active']:
            form.add_error('is_active', 'Нельзя деактивировать себя.')
        if (self.object.pk == self.request.user.pk or self.object.is_superuser) and (
                form.cleaned_data['role'] != ROLE_SUPERADMIN):
            form.add_error('role', 'Эту роль администратора здесь изменить нельзя.')
        if form.errors:
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        messages.success(self.request, 'Изменения сохранены.')
        return reverse_lazy('accounts:user_list')


class UserDeactivateView(SuperAdminRequiredMixin, View):
    """Деактивация пользователя. Только СуперАдминистратор."""

    def post(self, request, pk):
        user = get_object_or_404(User, pk=pk)
        if user == request.user:
            messages.error(request, 'Нельзя деактивировать себя.')
            return redirect('accounts:user_list')
        user.is_active = False
        user.save(update_fields=['is_active'])
        messages.success(request, f'Пользователь {user.username} деактивирован.')
        return redirect('accounts:user_list')

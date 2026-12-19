from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from .constants import ROLE_CHOICES, ROLE_STUDENT

User = get_user_model()


class UserCreateForm(UserCreationForm):
    """Форма создания пользователя. Роль в зависимости от прав вызывающего."""

    role = forms.ChoiceField(choices=ROLE_CHOICES, label='Роль')

    class Meta:
        model = User
        fields = ('username', 'email', 'first_name', 'last_name', 'role', 'password1', 'password2')

    def __init__(self, *args, allowed_roles=None, **kwargs):
        super().__init__(*args, **kwargs)
        if allowed_roles is not None:
            self.fields['role'].choices = [(r, label) for r, label in ROLE_CHOICES if r in allowed_roles]


class UserEditFormFull(forms.ModelForm):
    """Полное редактирование (СуперАдминистратор): все поля включая роль и is_active."""

    class Meta:
        model = User
        fields = ('username', 'email', 'first_name', 'last_name', 'role', 'is_active')


class UserRegisterForm(UserCreationForm):
    """Форма самостоятельной регистрации. Роль всегда «Студент»."""

    class Meta:
        model = User
        fields = ('username', 'email', 'first_name', 'last_name', 'password1', 'password2')

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = ROLE_STUDENT
        if commit:
            user.save()
        return user

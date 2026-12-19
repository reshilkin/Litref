from django import forms

from .services.generator_steps import FIELD_LABELS
from .services.renderer import template_problem
from .utils import MAX_LINES, MAX_LINE_LENGTH, split_and_clean_lines


class ReferenceInputForm(forms.Form):
    title = forms.CharField(label='Название списка', max_length=255, required=False)
    text = forms.CharField(
        label='Список литературы', strip=False,
        help_text=f'До {MAX_LINES} строк по {MAX_LINE_LENGTH} символов. Каждый источник с новой строки.',
        widget=forms.Textarea(attrs={'rows': 10, 'placeholder': 'Вставьте текст списка литературы'}),
        error_messages={'required': 'Введите хотя бы одну запись.'},
    )

    def clean_text(self):
        value = self.cleaned_data['text']
        try:
            self.lines = split_and_clean_lines(value)
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
        if not self.lines:
            raise forms.ValidationError('Введите хотя бы одну запись.')
        return value


class ProfileForm(forms.Form):
    template = forms.CharField(label='Шаблон', max_length=4000, widget=forms.Textarea(attrs={'rows': 5}))
    required = forms.MultipleChoiceField(
        label='Обязательные поля', widget=forms.CheckboxSelectMultiple,
        error_messages={'required': 'Выберите хотя бы одно обязательное поле.'},
    )

    def __init__(self, profile, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.profile = profile
        self.fields['required'].choices = [
            (k, f'{FIELD_LABELS.get(k, k)} — {{{k}}}') for k in profile.keys
        ]
        self.initial = {'template': profile.template, 'required': list(profile.required)}

    def clean(self):
        data = super().clean()
        if 'template' in data and 'required' in data:
            problem = template_problem(data['template'], self.profile.keys, data['required'])
            if problem:
                self.add_error('template', problem)
        return data

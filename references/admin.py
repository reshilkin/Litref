from collections import defaultdict

from django import forms
from django.contrib import admin
from django.db.models import Q
from django.urls import reverse
from django.utils.html import format_html

from accounts.admin import litref_admin_site
from .models import (
    GeneratorAnswer,
    GeneratorSession,
    PublicationType,
    PublicationTypeField,
    PublicationTypeTemplate,
    PublicationExample,
    ReferenceList,
    ReferenceParsedField,
    ReferenceRaw,
    SESSION_DONE,
)
from .services.generator_steps import FIELD_LABELS
from .services.profiles import Profile
from .services.renderer import FIELD


def field_codes(keys):
    return ', '.join('{' + key + '}' for key in sorted(keys))


def template_dependencies(fields):
    """Сопоставляем коды только с шаблоном их типа, включая фрагменты в [[…]]."""
    selected = defaultdict(set)
    for field in fields:
        selected[field.publication_type_id].add(field.field_code)
    templates = PublicationTypeTemplate.objects.filter(
        publication_type_id__in=selected
    ).select_related('publication_type')
    for template in templates:
        used = selected[template.publication_type_id].intersection(FIELD.findall(template.template_text))
        if used:
            yield template.publication_type, used


def remaining_rows(formset):
    """Итоговые строки с учётом правок, удаления и записей, не переданных в форме."""
    saved = {row.pk: row for row in formset.get_queryset()}
    for form in formset.forms:
        if not form.cleaned_data:
            continue
        saved.pop(form.instance.pk, None)
        if not form.cleaned_data.get('DELETE'):
            yield form.instance
    yield from saved.values()


class FieldInlineFormSet(forms.BaseInlineFormSet):
    template_formset = None

    def clean(self):
        super().clean()
        if any(self.errors) or self.template_formset is None or not self.template_formset.is_valid():
            return
        if not self.has_changed() and not self.template_formset.has_changed():
            return

        template = next(remaining_rows(self.template_formset), None)
        active = [field for field in remaining_rows(self) if field.is_active]
        if template is None:
            if self.template_formset.get_queryset():
                raise forms.ValidationError('Сохраните шаблон оформления и уберите из него удаляемые поля.')
            if active:
                raise forms.ValidationError('Добавьте шаблон оформления для активных элементов ниже на странице.')
            return
        profile = Profile(
            self.instance, tuple(field.field_code for field in active),
            frozenset(field.field_code for field in active if field.is_required), template.template_text,
        )
        template_keys = set(FIELD.findall(profile.template))
        missing = template_keys - set(profile.keys)
        if missing:
            raise forms.ValidationError(
                f'Уберите из шаблона {field_codes(missing)} вместе с разделителями '
                'или отмените изменения в списке полей. '
                'Шаблон можно исправить ниже в этой же форме.'
            )
        unused = set(profile.keys) - template_keys
        if unused:
            raise forms.ValidationError(
                f'Добавьте в шаблон {field_codes(unused)} или отключите неиспользуемые элементы.'
            )
        if problem := profile.problem:
            raise forms.ValidationError(problem)


class FieldInline(admin.TabularInline):
    model = PublicationTypeField
    formset = FieldInlineFormSet
    fields = ('element_name', 'field_code', 'position', 'is_required', 'is_active')
    readonly_fields = ('element_name',)
    ordering = ('position', 'id')
    extra = 1

    @admin.display(description='Элемент')
    def element_name(self, obj):
        if not obj.pk:
            return 'Новый элемент'
        return format_html('<span id="element-{}">{}</span>', obj.pk,
                           FIELD_LABELS.get(obj.field_code, obj.field_code))


class TemplateInline(admin.StackedInline):
    model = PublicationTypeTemplate
    extra = 1


class PublicationTypeForm(forms.ModelForm):
    class Meta:
        model = PublicationType
        fields = '__all__'

    def clean_code(self):
        code = self.cleaned_data['code']
        if '/' in code:
            raise forms.ValidationError('Код типа не должен содержать косую черту.')
        return code

    def clean_parent(self):
        parent = self.cleaned_data['parent']
        if parent and (parent.pk == self.instance.pk or parent.parent_id or
                       (self.instance.pk and self.instance.children.exists())):
            raise forms.ValidationError('Выберите корневой раздел. Допускается два уровня.')
        return parent


@admin.register(PublicationType, site=litref_admin_site)
class PublicationTypeAdmin(admin.ModelAdmin):
    form = PublicationTypeForm
    inlines = [FieldInline, TemplateInline]
    list_display = ('name', 'code', 'category', 'parent', 'is_active', 'edit_elements')
    list_filter = ('category', 'is_active')
    search_fields = ('name', 'code')

    @admin.display(description='Элементы описания')
    def edit_elements(self, obj):
        if not obj.parent_id:
            return None
        url = reverse(f'{self.admin_site.name}:references_publicationtype_change', args=[obj.pk])
        return format_html('<a href="{}#type_fields-group">Изменить элементы</a>', url)

    def _create_formsets(self, request, obj, change):
        # Проверяем поля вместе с отправленным шаблоном до сохранения обеих форм.
        formsets, inlines = super()._create_formsets(request, obj, change)
        by_model = {formset.model: formset for formset in formsets}
        if PublicationTypeField in by_model:
            by_model[PublicationTypeField].template_formset = by_model.get(PublicationTypeTemplate)
        return formsets, inlines


class PublicationTypeFieldForm(forms.ModelForm):
    class Meta:
        model = PublicationTypeField
        fields = '__all__'

    def clean(self):
        data = super().clean()
        # Отключение, перенос и переименование тоже убирают прежний код из активных полей.
        removing = {'is_active', 'publication_type', 'field_code'}.intersection(self.changed_data)
        if self.instance.pk and self.instance.is_active and removing and any(template_dependencies([self.instance])):
            raise forms.ValidationError(
                f'Шаблон типа «{self.instance.publication_type}» использует {{{self.instance.field_code}}}. '
                'Измените поле и шаблон вместе в разделе «Типы публикаций».'
            )
        return data


@admin.register(PublicationTypeField, site=litref_admin_site)
class PublicationTypeFieldAdmin(admin.ModelAdmin):
    form = PublicationTypeFieldForm
    list_display = ('element_link', 'publication_type', 'field_code', 'position', 'is_required', 'is_active')
    list_display_links = None
    list_filter = ('publication_type', 'is_active')
    search_fields = ('field_code', 'publication_type__name')
    ordering = ('publication_type', 'position')

    @admin.display(description='Элемент', ordering='field_code')
    def element_link(self, obj):
        url = reverse(f'{self.admin_site.name}:references_publicationtype_change', args=[obj.publication_type_id])
        return format_html('<a href="{}#element-{}">{}</a>', url, obj.pk,
                           FIELD_LABELS.get(obj.field_code, obj.field_code))

    def get_deleted_objects(self, objs, request):
        # Django проверяет protected и при показе подтверждения, и при самом удалении.
        deleted, counts, permissions, protected = super().get_deleted_objects(objs, request)
        for publication_type, used in template_dependencies(objs):
            url = reverse(f'{self.admin_site.name}:references_publicationtype_change', args=[publication_type.pk])
            protected.append(format_html('<a href="{}">{}</a> — <code>{}</code>',
                                         url, publication_type, field_codes(used)))
        return deleted, counts, permissions, protected


@admin.register(PublicationExample, site=litref_admin_site)
class PublicationExampleAdmin(admin.ModelAdmin):
    list_display = ('publication_type', 'variant_title', 'display_order', 'is_active')
    list_filter = ('publication_type', 'is_active')
    search_fields = ('variant_title', 'example_text')
    ordering = ('publication_type', 'display_order')


class ResultAdmin(admin.ModelAdmin):
    """Проверенные записи и ответы меняются только через рабочие сценарии."""

    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ReferenceRaw, site=litref_admin_site)
class ReferenceRawAdmin(ResultAdmin):
    list_display = ('id', 'owner', 'raw_text_short', 'status', 'created_at')
    list_filter = ('status',)
    search_fields = ('raw_text', 'cleaned_text')

    def raw_text_short(self, obj):
        return (obj.raw_text[:60] + '…') if len(obj.raw_text) > 60 else obj.raw_text

    raw_text_short.short_description = 'Исходная строка'


@admin.register(ReferenceList, site=litref_admin_site)
class ReferenceListAdmin(ResultAdmin):
    list_display = ('id', 'title', 'owner', 'created_at')
    list_filter = ('owner',)
    search_fields = ('title', 'source_text')


@admin.register(ReferenceParsedField, site=litref_admin_site)
class ReferenceParsedFieldAdmin(ResultAdmin):
    list_display = ('reference_item', 'field_code', 'value_short', 'source')
    list_filter = ('field_code', 'source')
    search_fields = ('field_code', 'value')

    def value_short(self, obj):
        return (obj.value[:50] + '…') if len(obj.value) > 50 else obj.value

    value_short.short_description = 'Значение'


@admin.register(GeneratorSession, site=litref_admin_site)
class GeneratorSessionAdmin(ResultAdmin):
    list_display = ('id', 'owner', 'publication_type', 'status', 'current_step', 'created_at')
    list_filter = ('status', 'publication_type')
    search_fields = ('owner__username',)
    raw_id_fields = ('owner', 'publication_type')

    def get_queryset(self, request):
        return super().get_queryset(request).filter(Q(owner=request.user) | Q(status=SESSION_DONE))


@admin.register(GeneratorAnswer, site=litref_admin_site)
class GeneratorAnswerAdmin(ResultAdmin):
    list_display = ('session', 'field_code', 'value_short', 'created_at')
    list_filter = ('field_code',)
    search_fields = ('field_code', 'value')

    def get_queryset(self, request):
        return super().get_queryset(request).filter(Q(session__owner=request.user) | Q(session__status=SESSION_DONE))

    def value_short(self, obj):
        return (obj.value[:50] + '…') if len(obj.value) > 50 else obj.value

    value_short.short_description = 'Значение'


@admin.register(PublicationTypeTemplate, site=litref_admin_site)
class PublicationTypeTemplateAdmin(admin.ModelAdmin):
    list_display = ('publication_type',)
    raw_id_fields = ('publication_type',)

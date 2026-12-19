"""Общий цикл проверки и сохранения снимка. Просмотр и экспорт ничего не пересчитывают."""
from django.db import transaction
from django.utils import timezone

from references.models import (
    FIELD_SOURCE_AUTO, FIELD_SOURCE_MANUAL, PARSE_ERROR, PARSE_PARSED,
    ReferenceList, ReferenceParsedField, ReferenceRaw, STATUS_CLEANED,
)
from references.utils import clean_line
from .parser import parse_reference
from .parser_by_type import infer_type
from .profiles import ALGORITHM_VERSION, profiles
from .renderer import render_template
from .validators import check_layout, issue, validate_values

RESULT_FIELDS = [
    'publication_type', 'type_locked', 'revised_text', 'cleaned_text', 'status', 'issues',
    'formatted_text', 'parsed_at', 'parse_status', 'parse_error', 'rule_version', 'updated_at',
]


def evaluate(item, catalog, manual):
    """Изменяет несохранённый снимок и возвращает поля для пакетной записи."""
    item.cleaned_text = clean_line(item.revised_text or item.raw_text)
    text = item.cleaned_text
    generated = item.origin == 'generator' and item.type_locked and not item.revised_text
    extracted = {} if generated else parse_reference(text, cleaned=True)
    if item.type_locked:
        code = item.publication_type.code if item.publication_type_id else None
    else:
        code = infer_type(text, extracted)
    profile = catalog.get(code)
    item.formatted_text = ''
    item.issues = []
    item.rule_version = ALGORITHM_VERSION
    if not item.type_locked:
        item.publication_type = profile.publication_type if profile else None
    if profile:
        item.rule_version = profile.version
        values, errors = validate_values(profile, {**extracted, **manual})
        if not errors:
            item.formatted_text = render_template(profile.template, values)
        item.issues.extend(errors)
        if not generated and not profile.problem:
            item.issues.extend(check_layout(text, extracted, profile, item.formatted_text))
    else:
        item.issues.append(issue('type', 'publication_type', 'Нет однозначного активного типа.',
                                 'Выберите тип источника в карточке.'))
        values = extracted
    errors = [e for e in item.issues if e['severity'] == 'error']
    item.status = STATUS_CLEANED
    item.parse_status = PARSE_ERROR if errors else PARSE_PARSED
    item.parse_error = ' '.join(e['message'] for e in errors) or None
    item.parsed_at = item.updated_at = timezone.now()
    # Поля другого типа остаются в ручном слое и возвращаются при обратном переключении.
    return [ReferenceParsedField(
        reference_item=item, field_code=key, value=value,
        source=FIELD_SOURCE_MANUAL if key in manual else FIELD_SOURCE_AUTO,
    ) for key, value in {**manual, **values}.items() if value or key in manual]


def manual_fields(item):
    return {f.field_code: f.value for f in item.parsed_fields.all()
            if f.source == FIELD_SOURCE_MANUAL and f.field_code not in ('access_date_error', 'authors_count')}


@transaction.atomic
def run_parse_for_item(item, *, overrides=None, reset=False, catalog=None):
    manual = {} if reset else manual_fields(item)
    fields = evaluate(item, profiles() if catalog is None else catalog, {**manual, **(overrides or {})})
    item.save(update_fields=RESULT_FIELDS)
    ReferenceParsedField.objects.filter(reference_item=item).delete()
    ReferenceParsedField.objects.bulk_create(fields, batch_size=150)
    if item.reference_list_id:
        ReferenceList.objects.filter(pk=item.reference_list_id).update(updated_at=item.updated_at)
    item._prefetched_objects_cache = {}


@transaction.atomic
def run_parse_for_list(reference_list):
    catalog = profiles()
    items = list(reference_list.items.select_for_update().select_related('publication_type')
                 .prefetch_related('parsed_fields').order_by('pk'))
    fields = []
    for item in items:
        fields.extend(evaluate(item, catalog, manual_fields(item)))
    ReferenceParsedField.objects.filter(reference_item__reference_list=reference_list).delete()
    ReferenceRaw.objects.bulk_update(items, RESULT_FIELDS, batch_size=50)
    ReferenceParsedField.objects.bulk_create(fields, batch_size=150)
    reference_list.save(update_fields=['updated_at'])
    ok = sum(item.ready for item in items)
    return ok, len(items) - ok

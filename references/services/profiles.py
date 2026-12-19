"""Снимок активных настроек на время одной операции."""
from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256
import json

from django.db.models import Prefetch

from references.models import PublicationType, PublicationTypeField
from .generator_steps import FORMAT_LABELS
from .renderer import render_template, template_problem

ALGORITHM_VERSION = 'litref-5'


@dataclass(frozen=True)
class Profile:
    publication_type: PublicationType
    keys: tuple
    required: frozenset
    template: str

    @property
    def code(self):
        return self.publication_type.code

    @property
    def version(self):
        payload = [ALGORITHM_VERSION, self.code, self.keys, sorted(self.required), self.template]
        return sha256(json.dumps(payload).encode()).hexdigest()[:16]

    @property
    def problem(self):
        if not self.required:
            return 'Укажите хотя бы одно обязательное поле.'
        return template_problem(self.template, self.keys, self.required)

    @cached_property
    def display_format(self):
        """Показываем все поля с теми же разделителями, что в готовой записи."""
        if self.problem:
            return ''
        labels = {key: FORMAT_LABELS.get(key, key) + ('*' if key in self.required else '')
                  for key in self.keys}
        return render_template(self.template, labels)


def profiles():
    fields = PublicationTypeField.objects.filter(is_active=True).order_by('position', 'id')
    rows = (PublicationType.objects.filter(is_active=True, parent__is_active=True)
            .select_related('template', 'parent').order_by('parent_id', 'id')
            .prefetch_related(Prefetch('type_fields', queryset=fields, to_attr='active_fields')))
    return {pt.code: Profile(
        pt,
        tuple(f.field_code for f in pt.active_fields),
        frozenset(f.field_code for f in pt.active_fields if f.is_required),
        pt.template.template_text if hasattr(pt, 'template') else '',
    ) for pt in rows}

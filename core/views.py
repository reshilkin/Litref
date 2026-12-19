from collections import defaultdict

from django.shortcuts import render

from references.models import PublicationExample, ReferenceRaw
from references.services.generator_steps import FIELD_LABELS
from references.services.profiles import profiles
from references.services.run_parse import evaluate


def home(request):
    return render(request, 'core/home.html')


def rules(request):
    catalog = profiles()
    examples = defaultdict(list)
    by_id = {p.publication_type.pk: p for p in catalog.values()}
    rows = PublicationExample.objects.filter(is_active=True, publication_type_id__in=by_id)
    for example in rows.order_by('display_order', 'pk'):
        pt = by_id[example.publication_type_id].publication_type
        example_item = ReferenceRaw(raw_text=example.example_text, publication_type=pt, type_locked=True)
        evaluate(example_item, catalog, {})
        examples[pt.pk].append({
            'source': example, 'result': example_item.formatted_text,
            'missing': [e['label'] for e in example_item.issues if e['severity'] == 'error'],
        })
    sections = defaultdict(list)
    for p in catalog.values():
        sections[p.publication_type.parent].append({
            'profile': p,
            'examples': examples[p.publication_type.pk],
            'required': [FIELD_LABELS.get(k, k) for k in p.keys if k in p.required],
            'optional': [FIELD_LABELS.get(k, k) for k in p.keys if k not in p.required],
        })
    return render(request, 'core/rules.html', {'sections': sections.items()})

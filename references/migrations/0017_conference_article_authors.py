from django.db import migrations
from django.db.models import F

from references.default_profiles import CONFERENCE_ARTICLE, LEGACY_CONFERENCE_TEMPLATE


def add_authors(apps, schema_editor):
    """Расширяем только штатный шаблон, сохраняя правки специалиста."""
    alias = schema_editor.connection.alias
    templates = apps.get_model('references', 'PublicationTypeTemplate').objects.using(alias)
    template = templates.filter(publication_type__code='CONFERENCE_ARTICLE').first()
    if not template or template.template_text not in (LEGACY_CONFERENCE_TEMPLATE, CONFERENCE_ARTICLE):
        return
    fields = apps.get_model('references', 'PublicationTypeField').objects.using(alias).filter(
        publication_type_id=template.publication_type_id)
    if not fields.filter(field_code='authors_full').exists():
        # Вставляем авторов после заглавия, сохраняя взаимный порядок остальных полей.
        title = fields.filter(field_code='title').first()
        if not title:
            return
        fields.filter(position__gt=title.position).update(position=F('position') + 1)
        fields.filter(display_order__gt=title.display_order).update(display_order=F('display_order') + 1)
        fields.create(publication_type_id=template.publication_type_id, field_code='authors_full',
                      is_required=False, position=title.position + 1, display_order=title.display_order + 1)
    if template.template_text == LEGACY_CONFERENCE_TEMPLATE:
        templates.filter(pk=template.pk).update(template_text=CONFERENCE_ARTICLE)


class Migration(migrations.Migration):
    dependencies = [('references', '0016_admin_catalog_labels')]
    operations = [migrations.RunPython(add_authors, migrations.RunPython.noop)]

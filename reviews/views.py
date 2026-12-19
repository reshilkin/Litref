from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.generic import ListView, View

from accounts.mixins import SpecialistRequiredMixin, StudentRequiredMixin
from references.models import (
    FIELD_SOURCE_MANUAL, PARSE_PARSED, SESSION_DONE, GeneratorSession, ReferenceList, ReferenceRaw,
)
from references.services.generator_steps import field_info
from references.services.profiles import profiles
from references.services.run_parse import run_parse_for_item, run_parse_for_list
from references.utils import MAX_LINE_LENGTH


def visible_lists(user):
    qs = ReferenceList.objects.select_related('owner')
    return qs.filter(owner=user) if user.is_student_role else qs


def visible_items(user):
    qs = ReferenceRaw.objects.select_related('publication_type', 'reference_list')
    if user.is_student_role:
        qs = qs.filter(Q(reference_list__owner=user) | Q(reference_list=None), owner=user)
    return qs


def needs_format_hint(item):
    return item.publication_type_id is not None and any(
        issue['severity'] == 'error' for issue in item.issues
    )


def report(user, pk):
    items = list(visible_items(user).filter(reference_list_id=pk)
                 .select_related('reference_list__owner').defer('reference_list__source_text').order_by('pk'))
    # Для непустого списка владелец и сам список уже загружены вместе с записями.
    reference_list = items[0].reference_list if items else get_object_or_404(visible_lists(user), pk=pk)
    ready = sum(item.ready for item in items)
    warnings = sum(bool(item.issues) for item in items if item.ready)
    text = ''
    if items and ready == len(items):
        text = '\r\n\r\n'.join(item.formatted_text for item in items)
    return dict(reference_list=reference_list, items=items, ready=ready, warnings=warnings,
                blocked=len(items) - ready, result=text)


class ReviewIndexView(StudentRequiredMixin, ListView):
    template_name = 'reviews/index.html'
    context_object_name = 'lists'
    paginate_by = 20

    def get_queryset(self):
        return (visible_lists(self.request.user).annotate(total=Count('items'))
                .order_by('-updated_at', '-pk'))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['archive'] = visible_items(self.request.user).filter(reference_list=None)
        return context


class ReviewListDetailView(StudentRequiredMixin, View):
    def get(self, request, pk):
        context = report(request.user, pk)
        needing_hint = [item for item in context['items'] if needs_format_hint(item)]
        if needing_hint:
            catalog = profiles()
            for item in needing_hint:
                item.format_profile = catalog.get(item.publication_type.code)
        return render(request, 'reviews/list_detail.html', context)


class ReviewListExportTxtView(StudentRequiredMixin, View):
    def get(self, request, pk):
        result = report(request.user, pk)['result']
        if not result:
            return HttpResponse('Сначала проверьте весь список и устраните ошибки.',
                                status=409, content_type='text/plain; charset=utf-8')
        response = HttpResponse(result, content_type='text/plain; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="litref-{pk}.txt"'
        return response


class ReviewListParseView(StudentRequiredMixin, View):
    def post(self, request, pk):
        reference_list = get_object_or_404(visible_lists(request.user), pk=pk)
        ready, blocked = run_parse_for_list(reference_list)
        messages.success(request, f'Готово к выгрузке {ready}. Требуется уточнить {blocked}.')
        return redirect('reviews:list_detail', pk=pk)


class ReviewItemDetailView(StudentRequiredMixin, View):
    def get(self, request, pk):
        qs = visible_items(request.user)
        item = get_object_or_404(qs, pk=pk)
        catalog = profiles()
        profile = catalog.get(item.publication_type.code) if item.publication_type else None
        saved = {f.field_code: f for f in item.parsed_fields.all()}
        fields = []
        if profile:
            for key in profile.keys:
                old = saved.get(key)
                fields.append(dict(field_info(profile, key, old.value if old else ''),
                                   manual=old is not None and old.source == FIELD_SOURCE_MANUAL))
        adjacent = qs.filter(reference_list=item.reference_list_id) if item.reference_list_id else qs.none()
        return render(request, 'reviews/item_detail.html', {
            'item': item, 'profiles': catalog.values(), 'fields': fields,
            'format_profile': profile if needs_format_hint(item) else None,
            'extracted': saved.values() if not fields else [],
            'changed_rules': bool(item.rule_version and profile and profile.version != item.rule_version),
            'previous': adjacent.filter(pk__lt=pk).order_by('-pk').first(),
            'next': adjacent.filter(pk__gt=pk).order_by('pk').first(),
        })

    @transaction.atomic
    def post(self, request, pk):
        item = get_object_or_404(visible_items(request.user).select_for_update(), pk=pk)
        catalog = profiles()
        action = request.POST.get('action')
        overrides = {}
        if action == 'type':
            code = request.POST.get('publication_type')
            if code != 'auto' and code not in catalog:
                return HttpResponseBadRequest('Выберите доступный тип.')
            item.type_locked = code != 'auto'
            item.publication_type = catalog[code].publication_type if item.type_locked else None
        elif action == 'fields':
            profile = catalog.get(item.publication_type.code) if item.publication_type else None
            if not profile:
                return HttpResponseBadRequest('Сначала выберите тип.')
            old = dict(item.parsed_fields.values_list('field_code', 'value'))
            for name in request.POST:
                if not name.startswith('field_'):
                    continue
                key = name.removeprefix('field_')
                value = request.POST[name].strip()
                if key not in profile.keys or len(value) > MAX_LINE_LENGTH:
                    return HttpResponseBadRequest('Недопустимое поле или значение.')
                if value != old.get(key, ''):
                    overrides[key] = value
        elif action == 'revise' and item.origin != 'generator':
            revised = request.POST.get('text', '').strip()
            if not revised or len(revised.splitlines()) != 1 or len(revised) > MAX_LINE_LENGTH:
                return HttpResponseBadRequest('Введите одну строку длиной до 3000 символов.')
            item.revised_text = revised if revised != item.raw_text.strip() else ''
            item.type_locked = False
        elif action != 'check':
            return HttpResponseBadRequest('Неизвестное действие.')
        run_parse_for_item(item, overrides=overrides, reset=action == 'revise', catalog=catalog)
        messages.success(request, 'Результат проверки обновлён.')
        return redirect('reviews:item_detail', pk=pk)


class ReviewStatsView(SpecialistRequiredMixin, View):
    def get(self, request):
        checked = ~Q(rule_version='')
        ready = checked & Q(parse_status=PARSE_PARSED) & ~Q(formatted_text='')
        counts = ReferenceRaw.objects.aggregate(
            imported=Count('id', filter=Q(origin='list')),
            generated=Count('id', filter=Q(origin='generator')),
            legacy=Count('id', filter=Q(origin='legacy')),
            pending=Count('id', filter=~checked),
            ready=Count('id', filter=ready),
            blocked=Count('id', filter=checked & ~ready),
        )
        sessions = GeneratorSession.objects.aggregate(
            total=Count('id'), done=Count('id', filter=Q(status=SESSION_DONE)))
        return render(request, 'reviews/stats.html', {
            'counts': counts, 'sessions': sessions, 'lists': ReferenceList.objects.count(),
            'users': get_user_model().objects.count(),
        })

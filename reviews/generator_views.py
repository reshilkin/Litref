"""Генератор использует те же проверки и шаблоны, что и ввод списка."""
from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.generic import View

from accounts.mixins import StudentRequiredMixin
from references.models import (
    GeneratorAnswer, GeneratorSession, ReferenceList, ReferenceRaw, SESSION_DONE, SESSION_DRAFT,
)
from references.services.generator_steps import field_info
from references.services.profiles import profiles
from references.services.renderer import render_template
from references.services.run_parse import run_parse_for_item
from references.services.validators import validate_field, validate_values


class GeneratorIndexView(StudentRequiredMixin, View):
    def get(self, request):
        available = [p for p in profiles().values() if not p.problem]
        drafts = GeneratorSession.objects.filter(
            owner=request.user, status=SESSION_DRAFT,
            publication_type_id__in=[p.publication_type.pk for p in available],
        ).select_related('publication_type')
        return render(request, 'generator/index.html', {'profiles': available, 'drafts': drafts})

    def post(self, request):
        selected = request.POST.get('publication_type_id')
        profile = next((p for p in profiles().values() if str(p.publication_type.pk) == selected), None)
        if not profile or profile.problem:
            return HttpResponseBadRequest('Выберите доступный тип публикации.')
        session = GeneratorSession.objects.create(owner=request.user, publication_type=profile.publication_type)
        return redirect('generator:step', session.pk)


def draft(request, session_id):
    qs = GeneratorSession.objects.select_related('publication_type')
    if request.method == 'POST':
        qs = qs.select_for_update()
    session = get_object_or_404(qs, pk=session_id, owner=request.user, status=SESSION_DRAFT)
    profile = profiles().get(session.publication_type.code)
    if not profile or profile.problem:
        raise Http404('Тип публикации временно недоступен.')
    return session, profile


def move(session, index):
    session.current_step = max(index, 0)
    session.save(update_fields=['current_step', 'updated_at'])
    return redirect('generator:step', session.pk)


class GeneratorStepView(StudentRequiredMixin, View):
    def get(self, request, session_id):
        session, profile = draft(request, session_id)
        if session.current_step >= len(profile.keys):
            return redirect('generator:preview', session.pk)
        key = profile.keys[session.current_step]
        old = session.answers.filter(field_code=key).first()
        return self.show(request, session, profile, old.value if old else '')

    def show(self, request, session, profile, value, error=''):
        key = profile.keys[session.current_step]
        return render(request, 'generator/step.html', {
            'session': session, 'field': field_info(profile, key, value), 'total': len(profile.keys),
            'error': error, 'step': session.current_step + 1,
        })

    @transaction.atomic
    def post(self, request, session_id):
        session, profile = draft(request, session_id)
        index = session.current_step
        if request.POST.get('action') == 'back':
            return move(session, min(index, len(profile.keys)) - 1)
        if index >= len(profile.keys):
            return redirect('generator:preview', session.pk)
        key = profile.keys[index]
        if request.POST.get('key', key) != key:
            messages.error(request, 'Шаг уже изменился. Проверьте текущее поле.')
            return redirect('generator:step', session.pk)
        value, error = validate_field(profile, key, request.POST.get('value', ''))
        if error:
            return self.show(request, session, profile, value, error)
        GeneratorAnswer.objects.update_or_create(
            session=session, field_code=key, defaults={'value': value})
        response = move(session, index + 1)
        if index + 1 == len(profile.keys):
            return redirect('generator:preview', session.pk)
        return response


class GeneratorPreviewView(StudentRequiredMixin, View):
    def get(self, request, session_id):
        return self.preview(request, session_id, save=False)

    @transaction.atomic
    def post(self, request, session_id):
        return self.preview(request, session_id, save=True)

    def preview(self, request, session_id, save):
        session, profile = draft(request, session_id)
        if session.current_step < len(profile.keys):
            return redirect('generator:step', session.pk)
        answers = dict(session.answers.values_list('field_code', 'value'))
        values, errors = validate_values(profile, answers)
        if save and request.POST.get('action') == 'back':
            key = errors[0]['field'] if errors else profile.keys[-1]
            return move(session, profile.keys.index(key))
        text = '' if errors else render_template(profile.template, values)
        if save and text and request.POST.get('version') == profile.version:
            reference_list = ReferenceList.objects.create(
                owner=request.user, title=f'Генератор · {text[:90]}', source_text=text)
            item = ReferenceRaw.objects.create(
                owner=request.user, reference_list=reference_list, origin='generator', raw_text=text,
                publication_type=profile.publication_type, type_locked=True)
            run_parse_for_item(item, overrides=values, catalog={profile.code: profile})
            session.status = SESSION_DONE
            session.save(update_fields=['status', 'updated_at'])
            return redirect('reviews:list_detail', reference_list.pk)
        if save and text:
            messages.error(request, 'Проверьте актуальный вариант перед сохранением.')
        return render(request, 'generator/preview.html', {
            'session': session, 'profile': profile, 'text': text, 'errors': errors,
        })

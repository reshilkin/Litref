from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.generic import FormView, View

from accounts.mixins import SpecialistRequiredMixin, StudentRequiredMixin
from .forms import ProfileForm, ReferenceInputForm
from .models import PublicationTypeTemplate, ReferenceList, ReferenceRaw
from .services.profiles import profiles
from .services.run_parse import run_parse_for_list


class ReferenceCreateView(StudentRequiredMixin, FormView):
    form_class = ReferenceInputForm
    template_name = 'references/reference_create.html'

    @transaction.atomic
    def form_valid(self, form):
        user = self.request.user
        reference_list = ReferenceList.objects.create(
            owner=user, source_text=form.cleaned_data['text'],
            title=form.cleaned_data['title'] or timezone.localtime().strftime('Список от %d.%m.%Y %H:%M'),
        )
        ReferenceRaw.objects.bulk_create([
            ReferenceRaw(owner=user, raw_text=raw, cleaned_text=cleaned, reference_list=reference_list)
            for raw, cleaned in form.lines
        ], batch_size=50)
        run_parse_for_list(reference_list)
        return redirect('reviews:list_detail', pk=reference_list.pk)


class ProfileEditView(SpecialistRequiredMixin, View):
    def get_profile(self, code):
        profile = profiles().get(code)
        if not profile:
            raise Http404
        return profile

    def get(self, request, code):
        return self.show(request, ProfileForm(self.get_profile(code)))

    @transaction.atomic
    def post(self, request, code):
        profile = self.get_profile(code)
        form = ProfileForm(profile, request.POST)
        if not form.is_valid():
            return self.show(request, form)
        pt = profile.publication_type
        PublicationTypeTemplate.objects.update_or_create(
            publication_type=pt, defaults={'template_text': form.cleaned_data['template']})
        fields = pt.type_fields.filter(is_active=True)
        fields.update(is_required=False)
        fields.filter(field_code__in=form.cleaned_data['required']).update(is_required=True)
        messages.success(request, 'Правила сохранены. Для обновления старых результатов повторите проверку.')
        return redirect('core:rules')

    def show(self, request, form):
        return render(request, 'references/profile_edit.html', {'form': form, 'profile': form.profile})

from django.urls import path

from . import generator_views

app_name = 'generator'

urlpatterns = [
    path('', generator_views.GeneratorIndexView.as_view(), name='index'),
    path('<int:session_id>/step/', generator_views.GeneratorStepView.as_view(), name='step'),
    path('<int:session_id>/preview/', generator_views.GeneratorPreviewView.as_view(), name='preview'),
]

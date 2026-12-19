from django.urls import path

from . import views

app_name = 'references'

urlpatterns = [
    path('create/', views.ReferenceCreateView.as_view(), name='create'),
    path('profiles/<str:code>/', views.ProfileEditView.as_view(), name='profile_edit'),
]

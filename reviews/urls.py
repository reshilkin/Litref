from django.urls import path

from . import views

app_name = 'reviews'

urlpatterns = [
    path('', views.ReviewIndexView.as_view(), name='index'),
    path('<int:pk>/', views.ReviewListDetailView.as_view(), name='list_detail'),
    path('<int:pk>/export.txt', views.ReviewListExportTxtView.as_view(), name='list_export_txt'),
    path('<int:pk>/parse/', views.ReviewListParseView.as_view(), name='list_parse'),
    path('item/<int:pk>/', views.ReviewItemDetailView.as_view(), name='item_detail'),
    path('stats/', views.ReviewStatsView.as_view(), name='stats'),
]

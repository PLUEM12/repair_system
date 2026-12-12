# repairapp/urls.py
from django.urls import path, include
from django.contrib.auth import views as auth_views
from django.conf import settings
from . import views



urlpatterns = [
    # Dashboard + CRUD
    path('', views.index, name='index'),
    path('create/', views.create_request, name='create_request'),
    path('edit/<int:pk>/', views.edit_request, name='edit_request'),
    path('delete/<int:pk>/', views.delete_request, name='delete_request'),

    # Update status + Export
    path('update-status/<int:pk>/', views.update_status, name='update_status'),
    path('export/csv/', views.export_repairs_csv, name='export_repairs_csv'),
    path('reports/repairs.pdf', views.export_pdf, name='repairs_pdf'),

    # History
    path('history/<int:pk>/', views.request_history, name='request_history'),

    # Auth (custom + django)
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('register/', views.register_view, name='register'),
    path('accounts/', include('django.contrib.auth.urls')),

    # Rooms API (dropdown)
    path('api/rooms/buildings/', views.api_buildings, name='api_buildings'),
    path('api/rooms/floors/', views.api_floors, name='api_floors'),
    path('api/rooms/list/', views.api_rooms, name='api_rooms'),



]

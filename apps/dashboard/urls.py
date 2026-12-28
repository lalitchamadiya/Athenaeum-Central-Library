from django.urls import path
from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home_view, name="home"),
    path("dashboard/", views.index_view, name="index"),
    path("reports/", views.reports_view, name="reports"),
    path("audit/", views.audit_log_view, name="audit_log"),
    path("settings/", views.settings_view, name="settings"),
]

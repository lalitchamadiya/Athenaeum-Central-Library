from django.contrib import admin
from .models import AuditLog, LibrarySetting


@admin.register(LibrarySetting)
class LibrarySettingAdmin(admin.ModelAdmin):
    list_display = ("library_name", "email", "fine_per_day", "grace_period_days", "updated_at")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "entity_type", "entity_id")
    list_filter = ("action", "entity_type")
    search_fields = ("details", "actor__username", "entity_id")
    readonly_fields = ("created_at", "actor", "action", "entity_type", "entity_id", "details")

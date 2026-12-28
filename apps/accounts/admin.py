from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.html import format_html
from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("member_id", "username", "display_name", "email", "role", "membership_tier", "status_badge", "membership_expiry")
    list_filter = ("role", "membership_tier", "membership_status", "is_active")
    search_fields = ("username", "member_id", "first_name", "last_name", "email", "phone")
    ordering = ("-date_joined",)
    readonly_fields = ("member_id", "created_at", "updated_at")

    fieldsets = BaseUserAdmin.fieldsets + (
        ("Library Membership", {
            "fields": (
                "role", "member_id", "membership_tier", "membership_status",
                "membership_expiry", "phone", "department", "address",
                "date_of_birth", "avatar", "bio", "created_at", "updated_at",
            )
        }),
    )

    @admin.display(description="Status")
    def status_badge(self, obj):
        st = obj.effective_status
        color = {"ACTIVE": "#166534", "SUSPENDED": "#991B1B", "EXPIRED": "#92400E"}.get(st, "#374151")
        bg = {"ACTIVE": "#DCFCE7", "SUSPENDED": "#FEE2E2", "EXPIRED": "#FEF3C7"}.get(st, "#F3F4F6")
        return format_html(
            '<span style="background:{};color:{};padding:2px 8px;border-radius:12px;font-weight:600;font-size:11px;">{}</span>',
            bg, color, st.title(),
        )

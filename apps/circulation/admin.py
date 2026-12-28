from django.contrib import admin
from .models import Fine, Loan, Notification, Reservation


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ("id", "copy", "member", "issued_at", "due_date", "returned_at", "status", "renewals_count")
    list_filter = ("status", "due_date")
    search_fields = ("copy__accession_number", "copy__book__title", "member__username", "member__member_id")


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("id", "book", "member", "status", "created_at", "expires_at")
    list_filter = ("status",)
    search_fields = ("book__title", "member__username", "member__member_id")


@admin.register(Fine)
class FineAdmin(admin.ModelAdmin):
    list_display = ("id", "receipt_number", "member", "reason", "amount", "amount_paid", "status", "created_at")
    list_filter = ("status", "reason", "payment_method")
    search_fields = ("member__username", "member__member_id", "receipt_number")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "level", "is_read", "created_at")
    list_filter = ("level", "is_read")

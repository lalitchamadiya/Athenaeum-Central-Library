from django.conf import settings
from django.db import models


class LibrarySetting(models.Model):
    library_name = models.CharField(max_length=120, default="Athenaeum Central Library")
    tagline = models.CharField(max_length=200, default="Modern Knowledge & Circulation Management")
    email = models.EmailField(default="desk@athenaeumlms.org")
    phone = models.CharField(max_length=40, default="+1 (555) 234-5678")
    address = models.TextField(default="420 Scholar Avenue, Academic District")
    opening_hours = models.CharField(max_length=150, default="Mon–Sat: 8:00 AM – 8:00 PM | Sun: 10:00 AM – 5:00 PM")
    currency_symbol = models.CharField(max_length=5, default="$")
    fine_per_day = models.DecimalField(max_digits=6, decimal_places=2, default=1.00)
    grace_period_days = models.PositiveSmallIntegerField(default=0)
    max_unpaid_fine_block = models.DecimalField(max_digits=8, decimal_places=2, default=25.00)
    reservation_expiry_days = models.PositiveSmallIntegerField(default=3)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Library Settings"
        verbose_name_plural = "Library Settings"

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return self.library_name


class AuditLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs"
    )
    action = models.CharField(max_length=60, db_index=True)
    entity_type = models.CharField(max_length=60, blank=True)
    entity_id = models.CharField(max_length=40, blank=True)
    details = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Audit Log"
        verbose_name_plural = "Audit Logs"

    def __str__(self):
        actor_name = self.actor.display_name if self.actor else "System"
        return f"[{self.created_at:%Y-%m-%d %H:%M}] {actor_name}: {self.action}"

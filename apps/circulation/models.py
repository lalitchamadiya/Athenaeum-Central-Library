from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone
from apps.catalog.models import Book, BookCopy


class Loan(models.Model):
    class Status(models.TextChoices):
        ISSUED = "ISSUED", "Issued"
        RETURNED = "RETURNED", "Returned"
        OVERDUE = "OVERDUE", "Overdue"
        LOST = "LOST", "Lost"

    copy = models.ForeignKey(BookCopy, on_delete=models.PROTECT, related_name="loans")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="loans")
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="loans_issued"
    )
    returned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="loans_returned"
    )
    issued_at = models.DateTimeField(default=timezone.now, db_index=True)
    due_date = models.DateField(db_index=True)
    returned_at = models.DateTimeField(null=True, blank=True)
    renewals_count = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ISSUED, db_index=True)
    condition_out = models.CharField(max_length=20, choices=BookCopy.Condition.choices, default=BookCopy.Condition.GOOD)
    condition_in = models.CharField(max_length=20, choices=BookCopy.Condition.choices, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-issued_at"]

    @property
    def is_overdue(self):
        if self.status == self.Status.RETURNED:
            return False
        return self.due_date < timezone.localdate()

    @property
    def days_overdue(self):
        ref = timezone.localtime(self.returned_at).date() if self.returned_at else timezone.localdate()
        delta = (ref - self.due_date).days
        return max(delta, 0)

    @property
    def days_remaining(self):
        return (self.due_date - timezone.localdate()).days

    @property
    def can_renew(self):
        if self.status != self.Status.ISSUED or self.is_overdue:
            return False
        if self.renewals_count >= self.member.max_renewals:
            return False
        if self.copy.book.reservations.filter(status__in=[Reservation.Status.PENDING, Reservation.Status.READY]).exists():
            return False
        return True

    def __str__(self):
        return f"Loan #{self.pk}: {self.copy.accession_number} → {self.member.display_name}"


class Reservation(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending in Queue"
        READY = "READY", "Ready for Pickup"
        FULFILLED = "FULFILLED", "Fulfilled"
        CANCELLED = "CANCELLED", "Cancelled"
        EXPIRED = "EXPIRED", "Expired"

    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="reservations")
    copy = models.ForeignKey(BookCopy, on_delete=models.SET_NULL, null=True, blank=True, related_name="reservations")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reservations")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["created_at"]

    @property
    def queue_position(self):
        if self.status != self.Status.PENDING:
            return None
        return (
            Reservation.objects.filter(
                book=self.book,
                status=self.Status.PENDING,
                created_at__lt=self.created_at,
            ).count()
            + 1
        )

    def __str__(self):
        return f"Hold: {self.book.title} for {self.member.display_name} ({self.get_status_display()})"


class Fine(models.Model):
    class Reason(models.TextChoices):
        OVERDUE = "OVERDUE", "Overdue Return"
        DAMAGED = "DAMAGED", "Book Damage"
        LOST = "LOST", "Lost Book"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PAID = "PAID", "Paid"
        WAIVED = "WAIVED", "Waived"

    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash"
        CARD = "CARD", "Card"
        ONLINE = "ONLINE", "Online / UPI"
        WAIVED = "WAIVED", "Waived"

    loan = models.ForeignKey(Loan, on_delete=models.SET_NULL, null=True, blank=True, related_name="fines")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="fines")
    reason = models.CharField(max_length=20, choices=Reason.choices, default=Reason.OVERDUE)
    description = models.CharField(max_length=255, blank=True)
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.UNPAID, db_index=True)
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices, blank=True)
    receipt_number = models.CharField(max_length=32, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="fines_handled"
    )

    class Meta:
        ordering = ["-created_at"]

    @property
    def balance(self):
        if self.status != self.Status.UNPAID:
            return Decimal("0.00")
        return max(self.amount - self.amount_paid, Decimal("0.00"))

    def __str__(self):
        return f"Fine #{self.pk} ({self.get_reason_display()}) - {self.member.display_name}: {self.amount}"


class Notification(models.Model):
    class Level(models.TextChoices):
        INFO = "INFO", "Info"
        SUCCESS = "SUCCESS", "Success"
        WARNING = "WARNING", "Warning"
        DANGER = "DANGER", "Urgent"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=140)
    message = models.TextField()
    level = models.CharField(max_length=15, choices=Level.choices, default=Level.INFO)
    link = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.user.username})"

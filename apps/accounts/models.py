from datetime import date, timedelta
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


def default_membership_expiry():
    return timezone.localdate() + timedelta(days=365)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrator"
        LIBRARIAN = "LIBRARIAN", "Librarian"
        MEMBER = "MEMBER", "Member"

    class MembershipTier(models.TextChoices):
        STANDARD = "STANDARD", "Standard"
        STUDENT = "STUDENT", "Student"
        FACULTY = "FACULTY", "Faculty"
        PREMIUM = "PREMIUM", "Premium"

    class MembershipStatus(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        SUSPENDED = "SUSPENDED", "Suspended"
        EXPIRED = "EXPIRED", "Expired"

    TIER_LIMITS = {
        MembershipTier.STANDARD: {"max_loans": 4, "loan_days": 14, "max_renewals": 2},
        MembershipTier.STUDENT: {"max_loans": 6, "loan_days": 21, "max_renewals": 2},
        MembershipTier.FACULTY: {"max_loans": 12, "loan_days": 30, "max_renewals": 3},
        MembershipTier.PREMIUM: {"max_loans": 10, "loan_days": 30, "max_renewals": 3},
    }

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    member_id = models.CharField(max_length=24, unique=True, blank=True, db_index=True)
    membership_tier = models.CharField(
        max_length=20, choices=MembershipTier.choices, default=MembershipTier.STANDARD
    )
    membership_status = models.CharField(
        max_length=20, choices=MembershipStatus.choices, default=MembershipStatus.ACTIVE
    )
    membership_expiry = models.DateField(default=default_membership_expiry)
    phone = models.CharField(max_length=25, blank=True)
    department = models.CharField(max_length=100, blank=True)
    address = models.TextField(blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    avatar = models.ImageField(upload_to="avatars/", null=True, blank=True)
    bio = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date_joined"]
        verbose_name = "User"
        verbose_name_plural = "Users"

    def save(self, *args, **kwargs):
        if self.is_superuser and self.role == self.Role.MEMBER:
            self.role = self.Role.ADMIN
        if not self.member_id:
            year = timezone.localdate().year
            prefix = f"LIB-{year}-"
            last = (
                User.objects.filter(member_id__startswith=prefix)
                .order_by("-member_id")
                .values_list("member_id", flat=True)
                .first()
            )
            if last:
                try:
                    num = int(last.split("-")[-1]) + 1
                except ValueError:
                    num = User.objects.count() + 1
            else:
                num = 1
            candidate = f"{prefix}{num:04d}"
            while User.objects.filter(member_id=candidate).exists():
                num += 1
                candidate = f"{prefix}{num:04d}"
            self.member_id = candidate
        super().save(*args, **kwargs)

    @property
    def display_name(self):
        full = self.get_full_name().strip()
        return full or self.username

    @property
    def is_admin(self):
        return self.is_superuser or self.role == self.Role.ADMIN

    @property
    def is_librarian(self):
        return self.role == self.Role.LIBRARIAN

    @property
    def is_library_staff(self):
        return self.is_superuser or self.is_staff or self.role in {self.Role.ADMIN, self.Role.LIBRARIAN}

    @property
    def is_membership_valid(self):
        return (
            self.is_active
            and self.membership_status == self.MembershipStatus.ACTIVE
            and self.membership_expiry >= timezone.localdate()
        )

    @property
    def effective_status(self):
        if not self.is_active or self.membership_status == self.MembershipStatus.SUSPENDED:
            return self.MembershipStatus.SUSPENDED
        if self.membership_expiry < timezone.localdate():
            return self.MembershipStatus.EXPIRED
        return self.MembershipStatus.ACTIVE

    @property
    def max_loans(self):
        return self.TIER_LIMITS.get(self.membership_tier, self.TIER_LIMITS[self.MembershipTier.STANDARD])["max_loans"]

    @property
    def loan_days(self):
        return self.TIER_LIMITS.get(self.membership_tier, self.TIER_LIMITS[self.MembershipTier.STANDARD])["loan_days"]

    @property
    def max_renewals(self):
        return self.TIER_LIMITS.get(self.membership_tier, self.TIER_LIMITS[self.MembershipTier.STANDARD])["max_renewals"]

    @property
    def initials(self):
        parts = self.display_name.split()
        if len(parts) >= 2:
            return (parts[0][0] + parts[-1][0]).upper()
        return self.display_name[:2].upper()

    def get_active_loans_count(self):
        return self.loans.filter(status__in=["ISSUED", "OVERDUE"]).count()

    def get_unpaid_fines_total(self):
        from django.db.models import Sum
        total = self.fines.filter(status="UNPAID").aggregate(total=Sum("amount"))["total"] or 0
        paid = self.fines.filter(status="UNPAID").aggregate(paid=Sum("amount_paid"))["paid"] or 0
        return max(total - paid, 0)

    def __str__(self):
        return f"{self.display_name} ({self.member_id})"

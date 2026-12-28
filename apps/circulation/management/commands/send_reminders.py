from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.catalog.models import BookCopy
from apps.circulation.models import Loan, Notification, Reservation
from apps.circulation.services import notify
from apps.dashboard.models import LibrarySetting


class Command(BaseCommand):
    help = "Sync overdue loan statuses, expire stale reservations, and send due-soon reminders."

    def handle(self, *args, **options):
        today = timezone.localdate()
        soon = today + timedelta(days=2)
        settings_obj = LibrarySetting.get_solo()

        # 1. Mark newly overdue loans and notify members
        newly_overdue = Loan.objects.select_related("copy__book", "member").filter(
            status=Loan.Status.ISSUED, due_date__lt=today
        )
        overdue_count = 0
        for loan in newly_overdue:
            loan.status = Loan.Status.OVERDUE
            loan.save(update_fields=["status"])
            notify(
                loan.member,
                "Loan Overdue",
                f"'{loan.copy.book.title}' was due on {loan.due_date:%b %d, %Y}. "
                f"Please return it promptly to minimize late fees.",
                Notification.Level.DANGER,
                "/circulation/loans/",
            )
            overdue_count += 1

        # 2. Due-soon reminders
        due_soon = Loan.objects.select_related("copy__book", "member").filter(
            status=Loan.Status.ISSUED, due_date=soon
        )
        reminder_count = 0
        for loan in due_soon:
            already = Notification.objects.filter(
                user=loan.member,
                title="Due Soon Reminder",
                message__icontains=loan.copy.accession_number,
                created_at__date=today,
            ).exists()
            if not already:
                notify(
                    loan.member,
                    "Due Soon Reminder",
                    f"'{loan.copy.book.title}' ({loan.copy.accession_number}) is due on {loan.due_date:%b %d, %Y}.",
                    Notification.Level.WARNING,
                    "/circulation/loans/",
                )
                reminder_count += 1

        # 3. Expire ready reservations past expiry date
        expired_res = Reservation.objects.select_related("book", "copy", "member").filter(
            status=Reservation.Status.READY, expires_at__lt=today
        )
        expired_count = 0
        for res in expired_res:
            res.status = Reservation.Status.EXPIRED
            res.save(update_fields=["status"])
            if res.copy and res.copy.status == BookCopy.Status.RESERVED:
                next_res = (
                    Reservation.objects.filter(book=res.book, status=Reservation.Status.PENDING)
                    .order_by("created_at")
                    .first()
                )
                if next_res:
                    next_res.status = Reservation.Status.READY
                    next_res.copy = res.copy
                    next_res.ready_at = timezone.now()
                    next_res.expires_at = today + timedelta(days=settings_obj.reservation_expiry_days)
                    next_res.save()
                    notify(
                        next_res.member,
                        "Reservation Ready for Pickup!",
                        f"'{res.book.title}' is ready for pickup until {next_res.expires_at:%b %d, %Y}.",
                        Notification.Level.SUCCESS,
                        "/circulation/reservations/",
                    )
                else:
                    res.copy.status = BookCopy.Status.AVAILABLE
                    res.copy.save(update_fields=["status"])
            expired_count += 1

        self.stdout.write(self.style.SUCCESS(
            f"Done. Overdue updated: {overdue_count} | Reminders sent: {reminder_count} | Holds expired: {expired_count}"
        ))

from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import BookCopy
from apps.dashboard.models import LibrarySetting
from apps.dashboard.utils import log_audit
from .models import Fine, Loan, Notification, Reservation


class CirculationError(Exception):
    """Raised when a circulation rule blocks an action."""


def notify(user, title: str, message: str, level: str = Notification.Level.INFO, link: str = ""):
    return Notification.objects.create(
        user=user, title=title, message=message, level=level, link=link
    )


@transaction.atomic
def issue_loan(*, copy: BookCopy, member, actor, due_date=None, notes: str = "") -> Loan:
    settings_obj = LibrarySetting.get_solo()
    copy = BookCopy.objects.select_for_update().select_related("book").get(pk=copy.pk)

    if not member.is_membership_valid:
        raise CirculationError(
            f"Cannot issue: {member.display_name}'s membership is {member.effective_status.title()}."
        )

    active_count = member.get_active_loans_count()
    if active_count >= member.max_loans:
        raise CirculationError(
            f"Borrowing limit reached ({active_count}/{member.max_loans} active loans for {member.get_membership_tier_display()} tier)."
        )

    unpaid_total = member.get_unpaid_fines_total()
    if unpaid_total > settings_obj.max_unpaid_fine_block:
        raise CirculationError(
            f"Member has {settings_obj.currency_symbol}{unpaid_total:.2f} in unpaid fines "
            f"(limit: {settings_obj.currency_symbol}{settings_obj.max_unpaid_fine_block:.2f})."
        )

    # Check if copy is available or reserved specifically for this member
    matching_reservation = Reservation.objects.select_for_update().filter(
        book=copy.book,
        member=member,
        status=Reservation.Status.READY,
    ).first()

    if copy.status == BookCopy.Status.RESERVED:
        if matching_reservation and (matching_reservation.copy_id == copy.pk or matching_reservation.copy_id is None):
            pass
        else:
            raise CirculationError(f"Copy {copy.accession_number} is reserved for another member.")
    elif copy.status != BookCopy.Status.AVAILABLE:
        raise CirculationError(f"Copy {copy.accession_number} is currently {copy.get_status_display()}.")

    if due_date is None:
        due_date = timezone.localdate() + timedelta(days=member.loan_days)

    if due_date < timezone.localdate():
        raise CirculationError("Due date cannot be in the past.")

    loan = Loan.objects.create(
        copy=copy,
        member=member,
        issued_by=actor,
        due_date=due_date,
        status=Loan.Status.ISSUED,
        condition_out=copy.condition,
        notes=notes,
    )

    copy.status = BookCopy.Status.LOANED
    copy.save(update_fields=["status"])

    if matching_reservation:
        matching_reservation.status = Reservation.Status.FULFILLED
        matching_reservation.copy = copy
        matching_reservation.save(update_fields=["status", "copy"])

    notify(
        member,
        "Book Issued",
        f"'{copy.book.title}' ({copy.accession_number}) has been issued to you. Due on {due_date:%b %d, %Y}.",
        Notification.Level.SUCCESS,
        reverse("circulation:loan_list"),
    )
    log_audit(
        actor, "LOAN_ISSUED", "Loan", loan.pk,
        f"Issued {copy.accession_number} ('{copy.book.title}') to {member.member_id}, due {due_date}"
    )
    return loan


@transaction.atomic
def return_loan(*, loan: Loan, actor, condition_in: str = "", mark_lost: bool = False, notes: str = ""):
    settings_obj = LibrarySetting.get_solo()
    loan = Loan.objects.select_for_update().select_related("copy__book", "member").get(pk=loan.pk)

    if loan.status == Loan.Status.RETURNED:
        raise CirculationError("This loan has already been returned.")

    now = timezone.now()
    loan.returned_at = now
    loan.returned_to = actor
    if notes:
        loan.notes = f"{loan.notes}\nReturn note: {notes}".strip()

    copy = BookCopy.objects.select_for_update().get(pk=loan.copy_id)
    fines_created = []

    if mark_lost:
        loan.status = Loan.Status.LOST
        loan.condition_in = BookCopy.Condition.LOST
        copy.status = BookCopy.Status.LOST
        copy.condition = BookCopy.Condition.LOST
        copy.save(update_fields=["status", "condition"])
        replacement_amount = max(copy.price or Decimal("25.00"), Decimal("10.00"))
        fine = Fine.objects.create(
            loan=loan,
            member=loan.member,
            reason=Fine.Reason.LOST,
            description=f"Lost copy replacement: {copy.book.title} ({copy.accession_number})",
            amount=replacement_amount,
            handled_by=actor,
        )
        fines_created.append(fine)
        notify(
            loan.member,
            "Lost Book Fee Assessed",
            f"Copy {copy.accession_number} was marked lost. Replacement fee: {settings_obj.currency_symbol}{replacement_amount:.2f}.",
            Notification.Level.DANGER,
            reverse("circulation:fine_list"),
        )
        log_audit(actor, "LOAN_MARKED_LOST", "Loan", loan.pk, f"{copy.accession_number} marked lost, fine {replacement_amount}")
    else:
        loan.status = Loan.Status.RETURNED
        loan.condition_in = condition_in or copy.condition
        copy.condition = loan.condition_in

        # Calculate overdue fine using local date consistently
        today = timezone.localdate()
        days_late = (today - loan.due_date).days
        chargeable_days = max(days_late - settings_obj.grace_period_days, 0)
        if chargeable_days > 0 and settings_obj.fine_per_day > 0:
            fine_amount = Decimal(chargeable_days) * settings_obj.fine_per_day
            existing_overdue_fine = Fine.objects.filter(loan=loan, reason=Fine.Reason.OVERDUE).first()
            if existing_overdue_fine:
                if existing_overdue_fine.status == Fine.Status.UNPAID:
                    existing_overdue_fine.amount = fine_amount
                    existing_overdue_fine.description = (
                        f"Overdue by {days_late} day(s): {copy.book.title} ({copy.accession_number})"
                    )
                    existing_overdue_fine.save(update_fields=["amount", "description"])
                    fines_created.append(existing_overdue_fine)
            else:
                fine = Fine.objects.create(
                    loan=loan,
                    member=loan.member,
                    reason=Fine.Reason.OVERDUE,
                    description=f"Overdue by {days_late} day(s): {copy.book.title} ({copy.accession_number})",
                    amount=fine_amount,
                    handled_by=actor,
                )
                fines_created.append(fine)
                notify(
                    loan.member,
                    "Overdue Fine Assessed",
                    f"'{copy.book.title}' was returned {days_late} day(s) late. Fine: {settings_obj.currency_symbol}{fine_amount:.2f}.",
                    Notification.Level.WARNING,
                    reverse("circulation:fine_list"),
                )

        # Assign to next reservation in queue if copy is usable
        if loan.condition_in == BookCopy.Condition.DAMAGED:
            copy.status = BookCopy.Status.MAINTENANCE
        else:
            next_res = (
                Reservation.objects.select_for_update()
                .filter(book=copy.book, status=Reservation.Status.PENDING)
                .order_by("created_at")
                .first()
            )
            if next_res:
                copy.status = BookCopy.Status.RESERVED
                next_res.status = Reservation.Status.READY
                next_res.copy = copy
                next_res.ready_at = now
                next_res.expires_at = today + timedelta(days=settings_obj.reservation_expiry_days)
                next_res.save(update_fields=["status", "copy", "ready_at", "expires_at"])
                notify(
                    next_res.member,
                    "Reservation Ready for Pickup!",
                    f"Your hold on '{copy.book.title}' is ready (Copy {copy.accession_number}). "
                    f"Please pick up by {next_res.expires_at:%b %d, %Y}.",
                    Notification.Level.SUCCESS,
                    reverse("circulation:reservation_list"),
                )
            else:
                copy.status = BookCopy.Status.AVAILABLE

        copy.save(update_fields=["status", "condition"])
        notify(
            loan.member,
            "Book Returned",
            f"Thank you for returning '{copy.book.title}' ({copy.accession_number}).",
            Notification.Level.INFO,
            reverse("circulation:loan_list"),
        )
        log_audit(actor, "LOAN_RETURNED", "Loan", loan.pk, f"Returned {copy.accession_number} from {loan.member.member_id}")

    loan.save(update_fields=["returned_at", "returned_to", "status", "condition_in", "notes"])
    return loan, fines_created


@transaction.atomic
def renew_loan(*, loan: Loan, actor) -> Loan:
    loan = Loan.objects.select_for_update().select_related("copy__book", "member").get(pk=loan.pk)
    if loan.status != Loan.Status.ISSUED or loan.is_overdue:
        raise CirculationError("Overdue or closed loans cannot be renewed. Please return the book first.")
    if loan.renewals_count >= loan.member.max_renewals:
        raise CirculationError(f"Maximum renewals ({loan.member.max_renewals}) reached for this loan.")
    if loan.copy.book.reservations.filter(status__in=[Reservation.Status.PENDING, Reservation.Status.READY]).exists():
        raise CirculationError("Cannot renew: another member has reserved this title.")

    extension = min(loan.member.loan_days, 14)
    loan.due_date = max(loan.due_date, timezone.localdate()) + timedelta(days=extension)
    loan.renewals_count += 1
    loan.save(update_fields=["due_date", "renewals_count"])

    notify(
        loan.member,
        "Loan Renewed",
        f"'{loan.copy.book.title}' has been renewed until {loan.due_date:%b %d, %Y}.",
        Notification.Level.SUCCESS,
        reverse("circulation:loan_list"),
    )
    log_audit(actor, "LOAN_RENEWED", "Loan", loan.pk, f"Renewed to {loan.due_date} (#{loan.renewals_count})")
    return loan


@transaction.atomic
def place_reservation(*, book, member) -> Reservation:
    if not member.is_membership_valid:
        raise CirculationError("Your membership must be active to place reservations.")
    existing = Reservation.objects.filter(
        book=book, member=member, status__in=[Reservation.Status.PENDING, Reservation.Status.READY]
    ).exists()
    if existing:
        raise CirculationError("You already have an active reservation for this book.")
    if member.loans.filter(copy__book=book, status__in=[Loan.Status.ISSUED, Loan.Status.OVERDUE]).exists():
        raise CirculationError("You currently have a copy of this book on loan.")

    res = Reservation.objects.create(book=book, member=member, status=Reservation.Status.PENDING)
    notify(
        member,
        "Reservation Placed",
        f"You are #{res.queue_position} in the hold queue for '{book.title}'. We'll notify you when it's ready.",
        Notification.Level.INFO,
        reverse("circulation:reservation_list"),
    )
    log_audit(member, "RESERVATION_PLACED", "Reservation", res.pk, f"Reserved '{book.title}'")
    return res


@transaction.atomic
def record_fine_payment(*, fine: Fine, amount: Decimal, method: str, actor) -> Fine:
    fine = Fine.objects.select_for_update().select_related("member").get(pk=fine.pk)
    if fine.status != Fine.Status.UNPAID:
        raise CirculationError("This fine is already settled.")
    if amount <= 0:
        raise CirculationError("Payment amount must be greater than zero.")
    remaining = fine.balance
    pay = min(amount, remaining)
    fine.amount_paid += pay
    fine.payment_method = method
    fine.handled_by = actor
    if not fine.receipt_number:
        fine.receipt_number = f"RCP-{timezone.localdate():%Y%m}-{fine.pk:05d}"
    if fine.amount_paid >= fine.amount:
        fine.status = Fine.Status.PAID
        fine.paid_at = timezone.now()
    fine.save()

    settings_obj = LibrarySetting.get_solo()
    notify(
        fine.member,
        "Payment Received",
        f"Payment of {settings_obj.currency_symbol}{pay:.2f} recorded for Fine #{fine.pk} (Receipt {fine.receipt_number}).",
        Notification.Level.SUCCESS,
        reverse("circulation:fine_list"),
    )
    log_audit(actor, "FINE_PAID", "Fine", fine.pk, f"Paid {pay} via {method}, receipt {fine.receipt_number}")
    return fine

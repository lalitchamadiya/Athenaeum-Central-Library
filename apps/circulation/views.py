from io import BytesIO
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.accounts.decorators import staff_required
from apps.catalog.models import Book, BookCopy
from apps.dashboard.models import LibrarySetting
from apps.dashboard.utils import log_audit
from .forms import FinePaymentForm, IssueLoanForm, ManualFineForm, ReturnLoanForm
from .models import Fine, Loan, Notification, Reservation
from .services import (
    CirculationError,
    issue_loan,
    notify,
    place_reservation,
    record_fine_payment,
    renew_loan,
    return_loan,
)


@login_required
def loan_list_view(request):
    if request.user.is_library_staff:
        qs = Loan.objects.select_related("copy__book", "member", "issued_by")
    else:
        qs = Loan.objects.select_related("copy__book", "member", "issued_by").filter(member=request.user)

    status = request.GET.get("status", "").strip()
    q = request.GET.get("q", "").strip()
    if status == "ACTIVE":
        qs = qs.filter(status__in=[Loan.Status.ISSUED, Loan.Status.OVERDUE])
    elif status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(
            Q(copy__book__title__icontains=q)
            | Q(copy__accession_number__icontains=q)
            | Q(member__first_name__icontains=q)
            | Q(member__last_name__icontains=q)
            | Q(member__member_id__icontains=q)
        )

    # Keep overdue status display fresh in query results
    paginator = Paginator(qs.order_by("-issued_at"), 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    counts = {
        "active": qs.model.objects.filter(status__in=[Loan.Status.ISSUED, Loan.Status.OVERDUE]).count()
        if request.user.is_library_staff else request.user.loans.filter(status__in=[Loan.Status.ISSUED, Loan.Status.OVERDUE]).count(),
        "overdue": qs.model.objects.filter(status__in=[Loan.Status.ISSUED, Loan.Status.OVERDUE], due_date__lt=timezone.localdate()).count()
        if request.user.is_library_staff else request.user.loans.filter(status__in=[Loan.Status.ISSUED, Loan.Status.OVERDUE], due_date__lt=timezone.localdate()).count(),
    }

    return render(request, "circulation/loan_list.html", {
        "page_obj": page_obj,
        "status": status,
        "q": q,
        "counts": counts,
    })


@staff_required
def loan_issue_view(request):
    initial = {}
    copy_id = request.GET.get("copy")
    book_id = request.GET.get("book")
    member_id = request.GET.get("member")
    if copy_id:
        initial["copy"] = copy_id
    elif book_id:
        avail = BookCopy.objects.filter(book_id=book_id, status=BookCopy.Status.AVAILABLE).first()
        if avail:
            initial["copy"] = avail.pk
    if member_id:
        initial["member"] = member_id

    form = IssueLoanForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            loan = issue_loan(
                copy=form.cleaned_data["copy"],
                member=form.cleaned_data["member"],
                actor=request.user,
                due_date=form.cleaned_data.get("due_date"),
                notes=form.cleaned_data.get("notes", ""),
            )
            messages.success(
                request,
                f"Issued '{loan.copy.book.title}' ({loan.copy.accession_number}) to {loan.member.display_name}. Due {loan.due_date:%b %d, %Y}.",
            )
            return redirect("circulation:loan_list")
        except CirculationError as exc:
            messages.error(request, str(exc))

    return render(request, "circulation/issue_form.html", {"form": form})


@staff_required
def loan_return_view(request, pk):
    loan = get_object_or_404(Loan.objects.select_related("copy__book", "member"), pk=pk)
    if loan.status == Loan.Status.RETURNED:
        messages.info(request, "This loan has already been returned.")
        return redirect("circulation:loan_list")

    settings_obj = LibrarySetting.get_solo()
    days_late = max((timezone.localdate() - loan.due_date).days, 0)
    chargeable = max(days_late - settings_obj.grace_period_days, 0)
    est_fine = chargeable * settings_obj.fine_per_day

    form = ReturnLoanForm(request.POST or None, initial={"condition_in": loan.copy.condition})
    if request.method == "POST" and form.is_valid():
        try:
            loan, fines = return_loan(
                loan=loan,
                actor=request.user,
                condition_in=form.cleaned_data["condition_in"],
                mark_lost=form.cleaned_data["mark_lost"],
                notes=form.cleaned_data.get("notes", ""),
            )
            if fines:
                messages.warning(
                    request,
                    f"Book processed. Fine recorded: {settings_obj.currency_symbol}{fines[0].amount:.2f}.",
                )
            else:
                messages.success(request, f"'{loan.copy.book.title}' returned successfully.")
            return redirect("circulation:loan_list")
        except CirculationError as exc:
            messages.error(request, str(exc))

    return render(request, "circulation/return_confirm.html", {
        "loan": loan,
        "form": form,
        "days_late": days_late,
        "est_fine": est_fine,
    })


@login_required
@require_POST
def loan_renew_view(request, pk):
    loan = get_object_or_404(Loan.objects.select_related("copy__book", "member"), pk=pk)
    if not request.user.is_library_staff and loan.member != request.user:
        raise PermissionDenied("You can only renew your own loans.")
    try:
        renew_loan(loan=loan, actor=request.user)
        messages.success(request, f"Loan renewed until {loan.due_date:%b %d, %Y}.")
    except CirculationError as exc:
        messages.error(request, str(exc))
    return redirect("circulation:loan_list")


@login_required
def reservation_list_view(request):
    if request.user.is_library_staff:
        qs = Reservation.objects.select_related("book", "member", "copy")
    else:
        qs = Reservation.objects.select_related("book", "member", "copy").filter(member=request.user)

    status = request.GET.get("status", "").strip()
    if status:
        qs = qs.filter(status=status)

    paginator = Paginator(qs.order_by("-created_at"), 15)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(request, "circulation/reservation_list.html", {
        "page_obj": page_obj,
        "status": status,
        "statuses": Reservation.Status.choices,
    })


@login_required
@require_POST
def reservation_create_view(request, slug):
    book = get_object_or_404(Book, slug=slug)
    try:
        res = place_reservation(book=book, member=request.user)
        messages.success(request, f"Hold placed for '{book.title}' (Queue position #{res.queue_position}).")
    except CirculationError as exc:
        messages.error(request, str(exc))
    return redirect("catalog:book_detail", slug=book.slug)


@login_required
@require_POST
def reservation_cancel_view(request, pk):
    res = get_object_or_404(Reservation.objects.select_related("book", "copy"), pk=pk)
    if not request.user.is_library_staff and res.member != request.user:
        raise PermissionDenied("You can only cancel your own reservations.")
    if res.status in {Reservation.Status.PENDING, Reservation.Status.READY}:
        res.status = Reservation.Status.CANCELLED
        res.save(update_fields=["status"])
        if res.copy and res.copy.status == BookCopy.Status.RESERVED:
            # Hand copy to next pending reservation or make available
            next_res = (
                Reservation.objects.filter(book=res.book, status=Reservation.Status.PENDING)
                .order_by("created_at")
                .first()
            )
            if next_res:
                settings_obj = LibrarySetting.get_solo()
                from datetime import timedelta
                next_res.status = Reservation.Status.READY
                next_res.copy = res.copy
                next_res.ready_at = timezone.now()
                next_res.expires_at = timezone.localdate() + timedelta(days=settings_obj.reservation_expiry_days)
                next_res.save()
                notify(next_res.member, "Reservation Ready!", f"'{res.book.title}' is now ready for pickup.", Notification.Level.SUCCESS)
            else:
                res.copy.status = BookCopy.Status.AVAILABLE
                res.copy.save(update_fields=["status"])
        log_audit(request.user, "RESERVATION_CANCELLED", "Reservation", res.pk, f"Cancelled hold for '{res.book.title}'")
        messages.info(request, f"Reservation for '{res.book.title}' cancelled.")
    return redirect("circulation:reservation_list")


@login_required
def fine_list_view(request):
    if request.user.is_library_staff:
        base_qs = Fine.objects.select_related("member", "loan__copy__book", "handled_by")
    else:
        base_qs = Fine.objects.select_related("member", "loan__copy__book", "handled_by").filter(member=request.user)

    status = request.GET.get("status", "").strip()
    qs = base_qs.filter(status=status) if status else base_qs

    totals = base_qs.aggregate(
        total_unpaid=Sum("amount", filter=Q(status=Fine.Status.UNPAID)),
        partial_paid=Sum("amount_paid", filter=Q(status=Fine.Status.UNPAID)),
        total_collected=Sum("amount_paid", filter=Q(status=Fine.Status.PAID)),
    )
    outstanding = (totals["total_unpaid"] or 0) - (totals["partial_paid"] or 0)

    paginator = Paginator(qs.order_by("-created_at"), 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    manual_form = ManualFineForm() if request.user.is_library_staff else None
    return render(request, "circulation/fine_list.html", {
        "page_obj": page_obj,
        "status": status,
        "outstanding": max(outstanding, 0),
        "collected": totals["total_collected"] or 0,
        "manual_form": manual_form,
    })


@staff_required
@require_POST
def fine_create_view(request):
    form = ManualFineForm(request.POST)
    if form.is_valid():
        fine = form.save(commit=False)
        fine.handled_by = request.user
        fine.save()
        log_audit(request.user, "FINE_CREATED", "Fine", fine.pk, f"{fine.get_reason_display()}: {fine.amount} for {fine.member.member_id}")
        messages.success(request, f"Fine of {fine.amount} assessed to {fine.member.display_name}.")
    else:
        messages.error(request, "Could not create fine. Please check the form fields.")
    return redirect("circulation:fine_list")


@staff_required
def fine_pay_view(request, pk):
    fine = get_object_or_404(Fine.objects.select_related("member", "loan__copy__book"), pk=pk)
    if fine.status != Fine.Status.UNPAID:
        messages.info(request, "This fine is already settled.")
        return redirect("circulation:fine_list")

    form = FinePaymentForm(request.POST or None, initial={"amount": fine.balance})
    if request.method == "POST" and form.is_valid():
        try:
            fine = record_fine_payment(
                fine=fine,
                amount=form.cleaned_data["amount"],
                method=form.cleaned_data["payment_method"],
                actor=request.user,
            )
            messages.success(request, f"Payment recorded. Receipt: {fine.receipt_number}.")
            return redirect("circulation:fine_list")
        except CirculationError as exc:
            messages.error(request, str(exc))

    return render(request, "circulation/fine_pay.html", {"fine": fine, "form": form})


@staff_required
@require_POST
def fine_waive_view(request, pk):
    fine = get_object_or_404(Fine.objects.select_related("member"), pk=pk)
    if fine.status == Fine.Status.UNPAID:
        fine.status = Fine.Status.WAIVED
        fine.payment_method = Fine.PaymentMethod.WAIVED
        fine.paid_at = timezone.now()
        fine.handled_by = request.user
        fine.save(update_fields=["status", "payment_method", "paid_at", "handled_by"])
        notify(fine.member, "Fine Waived", f"Fine #{fine.pk} ({fine.description}) has been waived.", Notification.Level.INFO)
        log_audit(request.user, "FINE_WAIVED", "Fine", fine.pk, f"Waived {fine.amount} for {fine.member.member_id}")
        messages.success(request, f"Fine #{fine.pk} has been waived.")
    return redirect("circulation:fine_list")


@login_required
def fine_receipt_pdf_view(request, pk):
    fine = get_object_or_404(Fine.objects.select_related("member", "loan__copy__book", "handled_by"), pk=pk)
    if not request.user.is_library_staff and fine.member != request.user:
        raise PermissionDenied("You cannot view another member's receipt.")

    settings_obj = LibrarySetting.get_solo()
    sym = settings_obj.currency_symbol

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=48, leftMargin=48, topMargin=48, bottomMargin=48)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("TitleBrand", parent=styles["Heading1"], textColor=colors.HexColor("#1B4332"), fontSize=20)
    sub_style = ParagraphStyle("Sub", parent=styles["Normal"], textColor=colors.HexColor("#64748B"), fontSize=10)

    elements = [
        Paragraph(settings_obj.library_name, title_style),
        Paragraph(f"{settings_obj.address} • {settings_obj.phone} • {settings_obj.email}", sub_style),
        Spacer(1, 18),
        Paragraph("<b>OFFICIAL FINE RECEIPT</b>", styles["Heading2"]),
        Spacer(1, 10),
    ]

    info_rows = [
        ["Receipt Number", fine.receipt_number or f"PENDING-{fine.pk}"],
        ["Date Issued", fine.created_at.strftime("%B %d, %Y %I:%M %p")],
        ["Member Name", fine.member.display_name],
        ["Library ID", fine.member.member_id],
        ["Reason", fine.get_reason_display()],
        ["Description", fine.description or "—"],
        ["Status", fine.get_status_display()],
        ["Payment Method", fine.get_payment_method_display() if fine.payment_method else "—"],
        ["Total Fine", f"{sym}{fine.amount:.2f}"],
        ["Amount Paid", f"{sym}{fine.amount_paid:.2f}"],
        ["Balance Due", f"{sym}{fine.balance:.2f}"],
        ["Handled By", fine.handled_by.display_name if fine.handled_by else "System"],
    ]
    tbl = Table(info_rows, colWidths=[2.2 * inch, 4.3 * inch])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EDF5F0")),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#1B4332")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
        ("PADDING", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    elements.append(tbl)
    elements.append(Spacer(1, 24))
    elements.append(Paragraph("Thank you for supporting your library. Please retain this receipt for your records.", sub_style))

    doc.build(elements)
    pdf = buffer.getvalue()
    buffer.close()
    filename = f"receipt_{fine.receipt_number or fine.pk}.pdf"
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    return response


@login_required
def notification_list_view(request):
    items = request.user.notifications.order_by("-created_at")[:60]
    return render(request, "circulation/notifications.html", {"notifications": items})


@login_required
@require_POST
def notification_mark_all_read_view(request):
    request.user.notifications.filter(is_read=False).update(is_read=True)
    messages.success(request, "All notifications marked as read.")
    return redirect("circulation:notifications")


@login_required
@require_POST
def notification_mark_read_view(request, pk):
    notif = get_object_or_404(Notification, pk=pk, user=request.user)
    notif.is_read = True
    notif.save(update_fields=["is_read"])
    if notif.link and notif.link.startswith("/"):
        return redirect(notif.link)
    return redirect("circulation:notifications")

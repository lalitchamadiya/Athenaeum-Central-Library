import json
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.accounts.decorators import admin_required, staff_required
from apps.accounts.models import User
from apps.catalog.models import Author, Book, BookCopy, Category, Wishlist
from apps.circulation.models import Fine, Loan, Reservation
from .exports import export_csv, export_pdf, export_xlsx
from .forms import LibrarySettingForm
from .models import AuditLog, LibrarySetting
from .utils import log_audit


def home_view(request):
    featured_books = (
        Book.objects.filter(is_featured=True)
        .select_related("category")
        .prefetch_related("authors", "copies")[:6]
    )
    if not featured_books:
        featured_books = Book.objects.select_related("category").prefetch_related("authors", "copies")[:6]

    new_arrivals = Book.objects.select_related("category").prefetch_related("authors", "copies").order_by("-created_at")[:8]
    categories = Category.objects.annotate(book_count=Count("books")).order_by("-book_count")[:8]

    stats = {
        "books": Book.objects.count(),
        "copies": BookCopy.objects.exclude(status=BookCopy.Status.LOST).count(),
        "authors": Author.objects.count(),
        "members": User.objects.filter(role=User.Role.MEMBER).count(),
    }
    return render(request, "dashboard/home.html", {
        "featured_books": featured_books,
        "new_arrivals": new_arrivals,
        "categories": categories,
        "stats": stats,
    })


@login_required
def index_view(request):
    if request.user.is_library_staff:
        return staff_dashboard_view(request)
    return member_dashboard_view(request)


@staff_required
def staff_dashboard_view(request):
    today = timezone.localdate()

    # Keep live counts accurate
    total_titles = Book.objects.count()
    total_copies = BookCopy.objects.exclude(status=BookCopy.Status.LOST).count()
    available_copies = BookCopy.objects.filter(status=BookCopy.Status.AVAILABLE).count()
    active_loans = Loan.objects.filter(status__in=[Loan.Status.ISSUED, Loan.Status.OVERDUE]).count()
    overdue_loans_qs = Loan.objects.select_related("copy__book", "member").filter(
        status__in=[Loan.Status.ISSUED, Loan.Status.OVERDUE], due_date__lt=today
    ).order_by("due_date")
    overdue_count = overdue_loans_qs.count()
    total_members = User.objects.filter(role=User.Role.MEMBER).count()
    pending_holds = Reservation.objects.filter(status__in=[Reservation.Status.PENDING, Reservation.Status.READY]).count()

    fine_agg = Fine.objects.filter(status=Fine.Status.UNPAID).aggregate(
        total=Sum("amount"), paid=Sum("amount_paid")
    )
    unpaid_fines = max((fine_agg["total"] or 0) - (fine_agg["paid"] or 0), 0)

    # 14-day circulation trend
    days = [today - timedelta(days=i) for i in range(13, -1, -1)]
    labels = [d.strftime("%b %d") for d in days]
    issued_data = [Loan.objects.filter(issued_at__date=d).count() for d in days]
    returned_data = [Loan.objects.filter(returned_at__date=d).count() for d in days]

    # Category distribution
    cat_qs = Category.objects.annotate(cnt=Count("books")).filter(cnt__gt=0).order_by("-cnt")[:7]
    cat_labels = [c.name for c in cat_qs]
    cat_counts = [c.cnt for c in cat_qs]
    cat_colors = [c.color for c in cat_qs]

    # Copy status breakdown
    status_counts = {
        "Available": available_copies,
        "Loaned": BookCopy.objects.filter(status=BookCopy.Status.LOANED).count(),
        "Reserved": BookCopy.objects.filter(status=BookCopy.Status.RESERVED).count(),
        "Maintenance": BookCopy.objects.filter(status=BookCopy.Status.MAINTENANCE).count(),
    }

    recent_loans = Loan.objects.select_related("copy__book", "member").order_by("-issued_at")[:6]
    recent_audit = AuditLog.objects.select_related("actor").order_by("-created_at")[:6]

    return render(request, "dashboard/staff_dashboard.html", {
        "total_titles": total_titles,
        "total_copies": total_copies,
        "available_copies": available_copies,
        "active_loans": active_loans,
        "overdue_count": overdue_count,
        "total_members": total_members,
        "pending_holds": pending_holds,
        "unpaid_fines": unpaid_fines,
        "overdue_loans": overdue_loans_qs[:6],
        "recent_loans": recent_loans,
        "recent_audit": recent_audit,
        "chart_labels_json": json.dumps(labels),
        "chart_issued_json": json.dumps(issued_data),
        "chart_returned_json": json.dumps(returned_data),
        "cat_labels_json": json.dumps(cat_labels),
        "cat_counts_json": json.dumps(cat_counts),
        "cat_colors_json": json.dumps(cat_colors),
        "status_labels_json": json.dumps(list(status_counts.keys())),
        "status_values_json": json.dumps(list(status_counts.values())),
    })


@login_required
def member_dashboard_view(request):
    user = request.user
    active_loans = user.loans.select_related("copy__book").filter(
        status__in=[Loan.Status.ISSUED, Loan.Status.OVERDUE]
    ).order_by("due_date")
    reservations = user.reservations.select_related("book", "copy").filter(
        status__in=[Reservation.Status.PENDING, Reservation.Status.READY]
    ).order_by("-status", "created_at")
    recent_history = user.loans.select_related("copy__book").filter(
        status=Loan.Status.RETURNED
    ).order_by("-returned_at")[:5]
    wishlist = Wishlist.objects.filter(user=user).select_related("book").prefetch_related("book__authors")[:4]
    notifications = user.notifications.order_by("-created_at")[:5]

    # Simple recommendations based on previously borrowed or wishlisted categories
    preferred_cats = set(
        user.loans.values_list("copy__book__category_id", flat=True)
    ) | set(
        user.wishlist_items.values_list("book__category_id", flat=True)
    )
    borrowed_book_ids = user.loans.values_list("copy__book_id", flat=True)
    recs = Book.objects.exclude(id__in=borrowed_book_ids).select_related("category").prefetch_related("authors", "copies")
    if preferred_cats:
        recs = recs.filter(category_id__in=[c for c in preferred_cats if c])
    recommended = recs[:4]
    if not recommended:
        recommended = Book.objects.exclude(id__in=borrowed_book_ids).select_related("category").prefetch_related("authors", "copies")[:4]

    return render(request, "dashboard/member_dashboard.html", {
        "active_loans": active_loans,
        "reservations": reservations,
        "recent_history": recent_history,
        "wishlist": wishlist,
        "notifications": notifications,
        "recommended": recommended,
        "unpaid_fines": user.get_unpaid_fines_total(),
        "total_borrowed": user.loans.count(),
    })


def _build_report_data(report_type: str, start_date: str, end_date: str):
    settings_obj = LibrarySetting.get_solo()
    sym = settings_obj.currency_symbol
    if report_type == "overdue_fines":
        qs = Fine.objects.select_related("member", "loan__copy__book").order_by("-created_at")
        if start_date:
            qs = qs.filter(created_at__date__gte=start_date)
        if end_date:
            qs = qs.filter(created_at__date__lte=end_date)
        headers = ["Fine ID", "Receipt", "Member ID", "Member", "Reason", "Amount", "Paid", "Balance", "Status", "Date"]
        rows = [
            [
                f.pk, f.receipt_number or "—", f.member.member_id, f.member.display_name,
                f.get_reason_display(), f"{sym}{f.amount:.2f}", f"{sym}{f.amount_paid:.2f}",
                f"{sym}{f.balance:.2f}", f.get_status_display(), f.created_at.strftime("%Y-%m-%d"),
            ]
            for f in qs
        ]
        title = "Fines & Payments Report"
    elif report_type == "inventory":
        qs = BookCopy.objects.select_related("book__category", "shelf").order_by("book__title", "accession_number")
        headers = ["Accession #", "Title", "ISBN", "Category", "Shelf", "Status", "Condition", "Price"]
        rows = [
            [
                c.accession_number, c.book.title, c.book.isbn,
                c.book.category.name if c.book.category else "—",
                c.shelf.code if c.shelf else "—",
                c.get_status_display(), c.get_condition_display(), f"{sym}{c.price:.2f}",
            ]
            for c in qs
        ]
        title = "Catalog Inventory Report"
    elif report_type == "members":
        qs = User.objects.annotate(
            active_loans=Count("loans", filter=Q(loans__status__in=[Loan.Status.ISSUED, Loan.Status.OVERDUE])),
            total_loans=Count("loans"),
        ).order_by("member_id")
        headers = ["Member ID", "Name", "Username", "Email", "Role", "Tier", "Status", "Expiry", "Active Loans", "Total Loans"]
        rows = [
            [
                u.member_id, u.display_name, u.username, u.email, u.get_role_display(),
                u.get_membership_tier_display(), u.effective_status.title(),
                u.membership_expiry.strftime("%Y-%m-%d"), u.active_loans, u.total_loans,
            ]
            for u in qs
        ]
        title = "Members Directory Report"
    else:
        qs = Loan.objects.select_related("copy__book", "member").order_by("-issued_at")
        if start_date:
            qs = qs.filter(issued_at__date__gte=start_date)
        if end_date:
            qs = qs.filter(issued_at__date__lte=end_date)
        headers = ["Loan ID", "Accession #", "Book Title", "Member ID", "Member", "Issued", "Due Date", "Returned", "Status"]
        rows = [
            [
                l.pk, l.copy.accession_number, l.copy.book.title, l.member.member_id, l.member.display_name,
                l.issued_at.strftime("%Y-%m-%d"), l.due_date.strftime("%Y-%m-%d"),
                l.returned_at.strftime("%Y-%m-%d") if l.returned_at else "—",
                "Overdue" if (l.status == Loan.Status.ISSUED and l.is_overdue) else l.get_status_display(),
            ]
            for l in qs
        ]
        title = "Circulation & Loans Report"
    return title, headers, rows


@staff_required
def reports_view(request):
    report_type = request.GET.get("type", "circulation")
    start_date = request.GET.get("start", "")
    end_date = request.GET.get("end", "")
    fmt = request.GET.get("export", "").lower()

    title, headers, rows = _build_report_data(report_type, start_date, end_date)
    filename = f"athenaeum_{report_type}_{timezone.localdate():%Y%m%d}"
    subtitle = f"Generated on {timezone.localtime():%B %d, %Y %I:%M %p} • {len(rows)} records"

    if fmt == "csv":
        return export_csv(filename, headers, rows)
    if fmt == "xlsx":
        return export_xlsx(filename, title, headers, rows)
    if fmt == "pdf":
        return export_pdf(filename, title, subtitle, headers, rows)

    return render(request, "dashboard/reports.html", {
        "report_type": report_type,
        "start_date": start_date,
        "end_date": end_date,
        "title": title,
        "headers": headers,
        "rows": rows[:100],
        "total_rows": len(rows),
    })


@admin_required
def audit_log_view(request):
    qs = AuditLog.objects.select_related("actor")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(action__icontains=q) | Q(details__icontains=q) | Q(actor__username__icontains=q))
    paginator = Paginator(qs.order_by("-created_at"), 25)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(request, "dashboard/audit_log.html", {"page_obj": page_obj, "q": q})


@admin_required
def settings_view(request):
    settings_obj = LibrarySetting.get_solo()
    form = LibrarySettingForm(request.POST or None, instance=settings_obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        log_audit(request.user, "SETTINGS_UPDATED", "LibrarySetting", settings_obj.pk, "Updated library policy & configuration")
        messages.success(request, "Library settings saved successfully.")
        return redirect("dashboard:settings")
    return render(request, "dashboard/settings.html", {"form": form})


def error_403(request, exception=None):
    return render(request, "403.html", status=403)


def error_404(request, exception=None):
    return render(request, "404.html", status=404)


def error_500(request):
    return render(request, "500.html", status=500)

from datetime import timedelta
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.dashboard.utils import log_audit
from .decorators import staff_required
from .forms import (
    LoginForm,
    MemberRegistrationForm,
    ProfileForm,
    StaffMemberForm,
    StyledPasswordChangeForm,
)
from .models import User
from .utils import generate_qr_data_uri


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard:index")
    form = LoginForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        login(request, user)
        messages.success(request, f"Welcome back, {user.display_name}.")
        next_url = request.GET.get("next")
        if next_url and next_url.startswith("/"):
            return redirect(next_url)
        return redirect("dashboard:index")
    return render(request, "accounts/login.html", {"form": form})


def register_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard:index")
    form = MemberRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        log_audit(user, "MEMBER_REGISTERED", "User", user.pk, f"Self-registered as {user.member_id}")
        login(request, user)
        messages.success(request, f"Account created! Your Library ID is {user.member_id}.")
        return redirect("dashboard:index")
    return render(request, "accounts/register.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("dashboard:home")


@login_required
def profile_view(request):
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your profile has been updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {
        "form": form,
        "active_loans_count": request.user.get_active_loans_count(),
        "unpaid_fines": request.user.get_unpaid_fines_total(),
    })


@login_required
def password_change_view(request):
    form = StyledPasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "Your password has been changed successfully.")
        return redirect("accounts:profile")
    return render(request, "accounts/password_change.html", {"form": form})


@login_required
def member_card_view(request, pk=None):
    if pk is None or pk == request.user.pk:
        member = request.user
    elif request.user.is_library_staff:
        member = get_object_or_404(User, pk=pk)
    else:
        raise PermissionDenied("You can only view your own library card.")

    qr_payload = f"ATHENAEUM-MEMBER:{member.member_id}|{member.username}"
    qr_uri = generate_qr_data_uri(qr_payload, box_size=7, border=2)
    return render(request, "accounts/member_card.html", {
        "member": member,
        "qr_uri": qr_uri,
    })


@staff_required
def member_list_view(request):
    qs = User.objects.annotate(
        active_loans=Count("loans", filter=Q(loans__status__in=["ISSUED", "OVERDUE"])),
        total_loans=Count("loans"),
    )
    q = request.GET.get("q", "").strip()
    role = request.GET.get("role", "").strip()
    tier = request.GET.get("tier", "").strip()
    status = request.GET.get("status", "").strip()

    if q:
        qs = qs.filter(
            Q(username__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(email__icontains=q)
            | Q(member_id__icontains=q)
            | Q(phone__icontains=q)
        )
    if role:
        qs = qs.filter(role=role)
    if tier:
        qs = qs.filter(membership_tier=tier)
    if status == "ACTIVE":
        qs = qs.filter(is_active=True, membership_status="ACTIVE", membership_expiry__gte=timezone.localdate())
    elif status == "EXPIRED":
        qs = qs.filter(membership_expiry__lt=timezone.localdate())
    elif status == "SUSPENDED":
        qs = qs.filter(Q(is_active=False) | Q(membership_status="SUSPENDED"))

    paginator = Paginator(qs.order_by("-date_joined"), 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(request, "accounts/member_list.html", {
        "page_obj": page_obj,
        "q": q,
        "role": role,
        "tier": tier,
        "status": status,
        "roles": User.Role.choices,
        "tiers": User.MembershipTier.choices,
    })


@staff_required
def member_detail_view(request, pk):
    member = get_object_or_404(User, pk=pk)
    loans = member.loans.select_related("copy__book").order_by("-issued_at")[:20]
    reservations = member.reservations.select_related("book").order_by("-created_at")[:10]
    fines = member.fines.select_related("loan__copy__book").order_by("-created_at")[:15]
    return render(request, "accounts/member_detail.html", {
        "member": member,
        "loans": loans,
        "reservations": reservations,
        "fines": fines,
        "unpaid_fines": member.get_unpaid_fines_total(),
    })


@staff_required
def member_create_view(request):
    form = StaffMemberForm(request.POST or None, request.FILES or None, actor=request.user)
    if request.method == "POST" and form.is_valid():
        member = form.save()
        log_audit(request.user, "MEMBER_CREATED", "User", member.pk, f"Created {member.member_id} ({member.role})")
        messages.success(request, f"Member {member.display_name} ({member.member_id}) created.")
        return redirect("accounts:member_detail", pk=member.pk)
    return render(request, "accounts/member_form.html", {"form": form, "is_edit": False})


@staff_required
def member_edit_view(request, pk):
    member = get_object_or_404(User, pk=pk)
    if member.is_admin and not request.user.is_admin:
        raise PermissionDenied("Only administrators can edit administrator accounts.")
    form = StaffMemberForm(request.POST or None, request.FILES or None, instance=member, actor=request.user)
    if request.method == "POST" and form.is_valid():
        member = form.save()
        log_audit(request.user, "MEMBER_UPDATED", "User", member.pk, f"Updated {member.member_id}")
        messages.success(request, f"Member {member.display_name} updated.")
        return redirect("accounts:member_detail", pk=member.pk)
    return render(request, "accounts/member_form.html", {"form": form, "is_edit": True, "member": member})


@staff_required
@require_POST
def member_toggle_status_view(request, pk):
    member = get_object_or_404(User, pk=pk)
    if member == request.user:
        messages.error(request, "You cannot suspend your own account.")
        return redirect("accounts:member_detail", pk=pk)
    if member.is_admin and not request.user.is_admin:
        raise PermissionDenied("Only administrators can suspend administrator accounts.")

    if member.membership_status == User.MembershipStatus.ACTIVE:
        member.membership_status = User.MembershipStatus.SUSPENDED
        action = "MEMBER_SUSPENDED"
        messages.warning(request, f"{member.display_name}'s membership has been suspended.")
    else:
        member.membership_status = User.MembershipStatus.ACTIVE
        if member.membership_expiry < timezone.localdate():
            member.membership_expiry = timezone.localdate() + timedelta(days=365)
        action = "MEMBER_ACTIVATED"
        messages.success(request, f"{member.display_name}'s membership has been activated.")
    member.save(update_fields=["membership_status", "membership_expiry", "updated_at"])
    log_audit(request.user, action, "User", member.pk, f"{member.member_id} status changed to {member.membership_status}")
    return redirect("accounts:member_detail", pk=pk)


@staff_required
@require_POST
def member_renew_membership_view(request, pk):
    member = get_object_or_404(User, pk=pk)
    base = max(member.membership_expiry, timezone.localdate())
    member.membership_expiry = base + timedelta(days=365)
    member.membership_status = User.MembershipStatus.ACTIVE
    member.save(update_fields=["membership_expiry", "membership_status", "updated_at"])
    log_audit(request.user, "MEMBERSHIP_RENEWED", "User", member.pk, f"Extended to {member.membership_expiry}")
    messages.success(request, f"Membership extended to {member.membership_expiry:%b %d, %Y}.")
    return redirect("accounts:member_detail", pk=pk)

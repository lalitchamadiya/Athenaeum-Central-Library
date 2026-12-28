from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.decorators import staff_required
from apps.accounts.utils import generate_qr_data_uri
from apps.dashboard.utils import log_audit
from .forms import (
    AuthorForm,
    BookCopyForm,
    BookForm,
    BookReviewForm,
    CategoryForm,
    PublisherForm,
    ShelfLocationForm,
)
from .models import Author, Book, BookCopy, BookReview, Category, Publisher, ShelfLocation, Wishlist


def book_list_view(request):
    qs = (
        Book.objects.select_related("category", "publisher")
        .prefetch_related("authors")
        .annotate(
            total_copies=Count("copies", filter=~Q(copies__status=BookCopy.Status.LOST), distinct=True),
            avail_copies=Count("copies", filter=Q(copies__status=BookCopy.Status.AVAILABLE), distinct=True),
            avg_rating=Avg("reviews__rating"),
            borrow_count=Count("copies__loans", distinct=True),
        )
    )

    q = request.GET.get("q", "").strip()
    cat = request.GET.get("category", "").strip()
    lang = request.GET.get("language", "").strip()
    availability = request.GET.get("availability", "").strip()
    sort = request.GET.get("sort", "newest").strip()

    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(subtitle__icontains=q)
            | Q(isbn__icontains=q)
            | Q(authors__name__icontains=q)
            | Q(publisher__name__icontains=q)
            | Q(call_number__icontains=q)
            | Q(tags__icontains=q)
        ).distinct()
    if cat:
        qs = qs.filter(category__slug=cat)
    if lang:
        qs = qs.filter(language__iexact=lang)
    if availability == "available":
        qs = qs.filter(avail_copies__gt=0)
    elif availability == "unavailable":
        qs = qs.filter(avail_copies=0)

    sort_map = {
        "newest": "-created_at",
        "title": "title",
        "year": "-publication_year",
        "popular": "-borrow_count",
        "rating": "-avg_rating",
    }
    qs = qs.order_by(sort_map.get(sort, "-created_at"))

    paginator = Paginator(qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    wishlist_ids = set()
    if request.user.is_authenticated:
        wishlist_ids = set(
            Wishlist.objects.filter(user=request.user).values_list("book_id", flat=True)
        )

    languages = (
        Book.objects.exclude(language="")
        .values_list("language", flat=True)
        .distinct()
        .order_by("language")
    )

    return render(request, "catalog/book_list.html", {
        "page_obj": page_obj,
        "categories": Category.objects.annotate(book_count=Count("books")),
        "languages": languages,
        "wishlist_ids": wishlist_ids,
        "q": q,
        "selected_category": cat,
        "selected_language": lang,
        "selected_availability": availability,
        "selected_sort": sort,
    })


def book_detail_view(request, slug):
    book = get_object_or_404(
        Book.objects.select_related("category", "publisher").prefetch_related("authors", "copies__shelf", "reviews__user"),
        slug=slug,
    )
    reviews = book.reviews.select_related("user")
    copies = book.copies.select_related("shelf")

    user_review = None
    in_wishlist = False
    user_reservation = None
    user_active_loan = None
    if request.user.is_authenticated:
        user_review = reviews.filter(user=request.user).first()
        in_wishlist = Wishlist.objects.filter(user=request.user, book=book).exists()
        user_reservation = request.user.reservations.filter(book=book, status__in=["PENDING", "READY"]).first()
        user_active_loan = request.user.loans.filter(copy__book=book, status__in=["ISSUED", "OVERDUE"]).first()

    review_form = BookReviewForm(instance=user_review)
    related_books = (
        Book.objects.filter(category=book.category)
        .exclude(pk=book.pk)
        .prefetch_related("authors")[:4]
    )
    pending_reservations_count = book.reservations.filter(status__in=["PENDING", "READY"]).count()
    qr_uri = generate_qr_data_uri(f"ATHENAEUM-BOOK:{book.isbn}|{book.title[:40]}", box_size=5, border=2)

    return render(request, "catalog/book_detail.html", {
        "book": book,
        "copies": copies,
        "reviews": reviews,
        "review_form": review_form,
        "user_review": user_review,
        "in_wishlist": in_wishlist,
        "user_reservation": user_reservation,
        "user_active_loan": user_active_loan,
        "pending_reservations_count": pending_reservations_count,
        "related_books": related_books,
        "qr_uri": qr_uri,
    })


@staff_required
def book_create_view(request):
    form = BookForm(request.POST or None, request.FILES or None, is_edit=False)
    if request.method == "POST" and form.is_valid():
        book = form.save()
        count = form.cleaned_data.get("initial_copies") or 0
        shelf = form.cleaned_data.get("initial_shelf")
        for _ in range(count):
            BookCopy.objects.create(book=book, shelf=shelf, status=BookCopy.Status.AVAILABLE, condition=BookCopy.Condition.NEW)
        log_audit(request.user, "BOOK_CREATED", "Book", book.pk, f"Added '{book.title}' with {count} copy/copies")
        messages.success(request, f"'{book.title}' added to the catalog with {count} physical cop{'y' if count == 1 else 'ies'}.")
        return redirect("catalog:book_detail", slug=book.slug)
    return render(request, "catalog/book_form.html", {"form": form, "is_edit": False})


@staff_required
def book_edit_view(request, slug):
    book = get_object_or_404(Book, slug=slug)
    form = BookForm(request.POST or None, request.FILES or None, instance=book, is_edit=True)
    if request.method == "POST" and form.is_valid():
        book = form.save()
        log_audit(request.user, "BOOK_UPDATED", "Book", book.pk, f"Updated '{book.title}'")
        messages.success(request, f"'{book.title}' has been updated.")
        return redirect("catalog:book_detail", slug=book.slug)
    return render(request, "catalog/book_form.html", {"form": form, "is_edit": True, "book": book})


@staff_required
@require_POST
def book_delete_view(request, slug):
    book = get_object_or_404(Book, slug=slug)
    if book.copies.filter(status=BookCopy.Status.LOANED).exists():
        messages.error(request, "Cannot delete a book with currently loaned copies.")
        return redirect("catalog:book_detail", slug=book.slug)
    title = book.title
    book_id = book.pk
    book.delete()
    log_audit(request.user, "BOOK_DELETED", "Book", book_id, f"Deleted '{title}'")
    messages.success(request, f"'{title}' was removed from the catalog.")
    return redirect("catalog:book_list")


@staff_required
def copy_manage_view(request, slug):
    book = get_object_or_404(Book, slug=slug)
    form = BookCopyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        copy = form.save(commit=False)
        copy.book = book
        copy.save()
        log_audit(request.user, "COPY_ADDED", "BookCopy", copy.pk, f"Added copy {copy.accession_number} for '{book.title}'")
        messages.success(request, f"Copy {copy.accession_number} added.")
        return redirect("catalog:copy_manage", slug=book.slug)
    copies = book.copies.select_related("shelf").order_by("accession_number")
    return render(request, "catalog/copy_manage.html", {"book": book, "copies": copies, "form": form})


@staff_required
@require_POST
def copy_delete_view(request, pk):
    copy = get_object_or_404(BookCopy, pk=pk)
    book = copy.book
    if copy.status == BookCopy.Status.LOANED:
        messages.error(request, "Cannot delete a copy that is currently loaned out.")
    else:
        acc = copy.accession_number
        copy.delete()
        log_audit(request.user, "COPY_DELETED", "BookCopy", pk, f"Removed copy {acc}")
        messages.success(request, f"Copy {acc} deleted.")
    return redirect("catalog:copy_manage", slug=book.slug)


@login_required
@require_POST
def review_submit_view(request, slug):
    book = get_object_or_404(Book, slug=slug)
    existing = BookReview.objects.filter(book=book, user=request.user).first()
    form = BookReviewForm(request.POST, instance=existing)
    if form.is_valid():
        review = form.save(commit=False)
        review.book = book
        review.user = request.user
        review.save()
        messages.success(request, "Your review has been saved.")
    else:
        messages.error(request, "Could not save review. Please check your rating.")
    return redirect("catalog:book_detail", slug=book.slug)


@login_required
@require_POST
def wishlist_toggle_view(request, slug):
    book = get_object_or_404(Book, slug=slug)
    item, created = Wishlist.objects.get_or_create(user=request.user, book=book)
    if created:
        messages.success(request, f"Added '{book.title}' to your reading list.")
    else:
        item.delete()
        messages.info(request, f"Removed '{book.title}' from your reading list.")
    next_url = request.POST.get("next")
    if next_url and next_url.startswith("/"):
        return redirect(next_url)
    return redirect("catalog:book_detail", slug=book.slug)


@login_required
def wishlist_view(request):
    items = (
        Wishlist.objects.filter(user=request.user)
        .select_related("book__category")
        .prefetch_related("book__authors", "book__copies")
    )
    return render(request, "catalog/wishlist.html", {"items": items})


@staff_required
def taxonomy_manage_view(request):
    tab = request.GET.get("tab", "categories")
    cat_form = CategoryForm(prefix="cat")
    author_form = AuthorForm(prefix="author")
    pub_form = PublisherForm(prefix="pub")
    shelf_form = ShelfLocationForm(prefix="shelf")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add_category":
            cat_form = CategoryForm(request.POST, prefix="cat")
            if cat_form.is_valid():
                obj = cat_form.save()
                messages.success(request, f"Category '{obj.name}' created.")
                return redirect(f"{request.path}?tab=categories")
            tab = "categories"
        elif action == "add_author":
            author_form = AuthorForm(request.POST, prefix="author")
            if author_form.is_valid():
                obj = author_form.save()
                messages.success(request, f"Author '{obj.name}' added.")
                return redirect(f"{request.path}?tab=authors")
            tab = "authors"
        elif action == "add_publisher":
            pub_form = PublisherForm(request.POST, prefix="pub")
            if pub_form.is_valid():
                obj = pub_form.save()
                messages.success(request, f"Publisher '{obj.name}' added.")
                return redirect(f"{request.path}?tab=publishers")
            tab = "publishers"
        elif action == "add_shelf":
            shelf_form = ShelfLocationForm(request.POST, prefix="shelf")
            if shelf_form.is_valid():
                obj = shelf_form.save()
                messages.success(request, f"Shelf '{obj.code}' created.")
                return redirect(f"{request.path}?tab=shelves")
            tab = "shelves"
        elif action == "delete_item":
            model_type = request.POST.get("model_type")
            item_id = request.POST.get("item_id")
            model_map = {
                "category": (Category, "categories"),
                "author": (Author, "authors"),
                "publisher": (Publisher, "publishers"),
                "shelf": (ShelfLocation, "shelves"),
            }
            if model_type in model_map:
                model_cls, redirect_tab = model_map[model_type]
                obj = get_object_or_404(model_cls, pk=item_id)
                name = str(obj)
                obj.delete()
                messages.success(request, f"Deleted '{name}'.")
                return redirect(f"{request.path}?tab={redirect_tab}")

    return render(request, "catalog/taxonomy_manage.html", {
        "tab": tab,
        "categories": Category.objects.annotate(book_count=Count("books")),
        "authors": Author.objects.annotate(book_count=Count("books")),
        "publishers": Publisher.objects.annotate(book_count=Count("books")),
        "shelves": ShelfLocation.objects.annotate(copy_count=Count("copies")),
        "cat_form": cat_form,
        "author_form": author_form,
        "pub_form": pub_form,
        "shelf_form": shelf_form,
    })

from django.contrib import admin
from .models import Author, Book, BookCopy, BookReview, Category, Publisher, ShelfLocation, Wishlist


class BookCopyInline(admin.TabularInline):
    model = BookCopy
    extra = 1
    fields = ("accession_number", "shelf", "status", "condition", "price")


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title", "isbn", "category", "publication_year", "total_copies_count", "available_copies_count", "is_featured")
    list_filter = ("category", "language", "is_featured", "publication_year")
    search_fields = ("title", "isbn", "call_number", "authors__name", "tags")
    prepopulated_fields = {"slug": ("title",)}
    filter_horizontal = ("authors",)
    inlines = [BookCopyInline]


@admin.register(BookCopy)
class BookCopyAdmin(admin.ModelAdmin):
    list_display = ("accession_number", "book", "shelf", "status", "condition", "acquisition_date")
    list_filter = ("status", "condition", "shelf")
    search_fields = ("accession_number", "book__title", "book__isbn")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "color", "icon")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Author)
class AuthorAdmin(admin.ModelAdmin):
    list_display = ("name", "nationality", "birth_year")
    search_fields = ("name", "nationality")


@admin.register(Publisher)
class PublisherAdmin(admin.ModelAdmin):
    list_display = ("name", "country", "website")
    search_fields = ("name",)


@admin.register(ShelfLocation)
class ShelfLocationAdmin(admin.ModelAdmin):
    list_display = ("code", "floor", "aisle", "section")
    search_fields = ("code", "section")


@admin.register(BookReview)
class BookReviewAdmin(admin.ModelAdmin):
    list_display = ("book", "user", "rating", "created_at")
    list_filter = ("rating",)


@admin.register(Wishlist)
class WishlistAdmin(admin.ModelAdmin):
    list_display = ("user", "book", "created_at")

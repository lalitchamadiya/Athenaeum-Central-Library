from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True)
    color = models.CharField(max_length=7, default="#1B4332", help_text="Hex accent color")
    icon = models.CharField(max_length=50, default="bi-book", help_text="Bootstrap Icons class")

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)
            slug = base
            i = 1
            while Category.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{i}"
                i += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Author(models.Model):
    name = models.CharField(max_length=150)
    nationality = models.CharField(max_length=80, blank=True)
    birth_year = models.PositiveIntegerField(null=True, blank=True)
    biography = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Publisher(models.Model):
    name = models.CharField(max_length=150, unique=True)
    country = models.CharField(max_length=80, blank=True)
    website = models.URLField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ShelfLocation(models.Model):
    code = models.CharField(max_length=30, unique=True, help_text="e.g. F1-A02-S3")
    floor = models.CharField(max_length=40, default="Ground Floor")
    aisle = models.CharField(max_length=40)
    section = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["code"]
        verbose_name = "Shelf Location"
        verbose_name_plural = "Shelf Locations"

    def __str__(self):
        return f"{self.code} ({self.section or self.aisle})"


class Book(models.Model):
    title = models.CharField(max_length=255, db_index=True)
    subtitle = models.CharField(max_length=255, blank=True)
    slug = models.SlugField(max_length=280, unique=True, blank=True)
    isbn = models.CharField(max_length=20, unique=True, verbose_name="ISBN-13")
    authors = models.ManyToManyField(Author, related_name="books")
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, related_name="books")
    publisher = models.ForeignKey(Publisher, on_delete=models.SET_NULL, null=True, blank=True, related_name="books")
    edition = models.CharField(max_length=50, blank=True, default="1st")
    language = models.CharField(max_length=50, default="English")
    publication_year = models.PositiveIntegerField(
        validators=[MinValueValidator(1000), MaxValueValidator(2100)], null=True, blank=True
    )
    pages = models.PositiveIntegerField(null=True, blank=True)
    call_number = models.CharField(max_length=60, blank=True, db_index=True)
    tags = models.CharField(max_length=255, blank=True, help_text="Comma-separated keywords")
    description = models.TextField(blank=True)
    cover_image = models.ImageField(upload_to="covers/", null=True, blank=True)
    is_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:250] or "book"
            slug = base
            i = 1
            while Book.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{i}"
                i += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def authors_display(self):
        return ", ".join(a.name for a in self.authors.all()) or "Unknown Author"

    @property
    def total_copies_count(self):
        return self.copies.exclude(status=BookCopy.Status.LOST).count()

    @property
    def available_copies_count(self):
        return self.copies.filter(status=BookCopy.Status.AVAILABLE).count()

    @property
    def is_available(self):
        return self.copies.filter(status=BookCopy.Status.AVAILABLE).exists()

    @property
    def average_rating(self):
        val = self.reviews.aggregate(avg=Avg("rating"))["avg"]
        return round(val, 1) if val else 0.0

    @property
    def tag_list(self):
        return [t.strip() for t in self.tags.split(",") if t.strip()]

    def __str__(self):
        return f"{self.title} ({self.isbn})"


class BookCopy(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        LOANED = "LOANED", "Loaned"
        RESERVED = "RESERVED", "Reserved"
        MAINTENANCE = "MAINTENANCE", "Maintenance"
        LOST = "LOST", "Lost"

    class Condition(models.TextChoices):
        NEW = "NEW", "New"
        GOOD = "GOOD", "Good"
        FAIR = "FAIR", "Fair"
        DAMAGED = "DAMAGED", "Damaged"
        LOST = "LOST", "Lost"

    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="copies")
    accession_number = models.CharField(max_length=40, unique=True, db_index=True, blank=True)
    shelf = models.ForeignKey(ShelfLocation, on_delete=models.SET_NULL, null=True, blank=True, related_name="copies")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.AVAILABLE, db_index=True)
    condition = models.CharField(max_length=20, choices=Condition.choices, default=Condition.GOOD)
    acquisition_date = models.DateField(auto_now_add=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = "Book Copy"
        verbose_name_plural = "Book Copies"
        ordering = ["accession_number"]

    def save(self, *args, **kwargs):
        if not self.accession_number:
            prefix = f"ATH-{self.book_id or 0:04d}-"
            existing = (
                BookCopy.objects.filter(accession_number__startswith=prefix)
                .order_by("-accession_number")
                .values_list("accession_number", flat=True)
                .first()
            )
            num = 1
            if existing:
                try:
                    num = int(existing.split("-")[-1]) + 1
                except ValueError:
                    num = BookCopy.objects.filter(book=self.book).count() + 1
            candidate = f"{prefix}{num:02d}"
            while BookCopy.objects.filter(accession_number=candidate).exists():
                num += 1
                candidate = f"{prefix}{num:02d}"
            self.accession_number = candidate
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.accession_number} — {self.book.title} ({self.get_status_display()})"


class BookReview(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="book_reviews")
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("book", "user")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user.display_name} rated {self.book.title} {self.rating}/5"


class Wishlist(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wishlist_items")
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="wishlisted_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "book")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user.username} -> {self.book.title}"

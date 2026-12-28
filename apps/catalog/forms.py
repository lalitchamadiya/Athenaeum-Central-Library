from django import forms
from apps.accounts.forms import StyledFormMixin
from .models import Author, Book, BookCopy, BookReview, Category, Publisher, ShelfLocation


class BookForm(StyledFormMixin, forms.ModelForm):
    initial_copies = forms.IntegerField(
        min_value=0, max_value=50, initial=1, required=False,
        help_text="Number of physical copies to create automatically.",
    )
    initial_shelf = forms.ModelChoiceField(
        queryset=ShelfLocation.objects.all(), required=False,
        help_text="Default shelf for newly created copies.",
    )

    class Meta:
        model = Book
        fields = (
            "title", "subtitle", "isbn", "authors", "category", "publisher",
            "edition", "language", "publication_year", "pages", "call_number",
            "tags", "description", "cover_image", "is_featured",
        )
        widgets = {
            "authors": forms.SelectMultiple(attrs={"size": 5}),
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, is_edit=False, **kwargs):
        super().__init__(*args, **kwargs)
        if is_edit:
            self.fields.pop("initial_copies", None)
            self.fields.pop("initial_shelf", None)
        self._apply_bootstrap()


class BookCopyForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = BookCopy
        fields = ("accession_number", "shelf", "status", "condition", "price", "notes")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["accession_number"].required = False
        self.fields["accession_number"].help_text = "Leave blank to auto-generate."
        self._apply_bootstrap()


class BookReviewForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = BookReview
        fields = ("rating", "comment")
        widgets = {
            "rating": forms.Select(choices=[(i, f"{i} Star{'s' if i > 1 else ''}") for i in range(5, 0, -1)]),
            "comment": forms.Textarea(attrs={"rows": 3, "placeholder": "Share your thoughts on this book..."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class CategoryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name", "description", "color", "icon")
        widgets = {"color": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class AuthorForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Author
        fields = ("name", "nationality", "birth_year", "biography")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class PublisherForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Publisher
        fields = ("name", "country", "website")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class ShelfLocationForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ShelfLocation
        fields = ("code", "floor", "aisle", "section")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()

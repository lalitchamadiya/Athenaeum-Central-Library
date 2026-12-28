from django import forms
from apps.accounts.forms import StyledFormMixin
from .models import LibrarySetting


class LibrarySettingForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = LibrarySetting
        fields = (
            "library_name", "tagline", "email", "phone", "address", "opening_hours",
            "currency_symbol", "fine_per_day", "grace_period_days",
            "max_unpaid_fine_block", "reservation_expiry_days",
        )
        widgets = {"address": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()

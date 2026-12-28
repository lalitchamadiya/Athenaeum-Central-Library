from datetime import timedelta
from decimal import Decimal
from django import forms
from django.utils import timezone
from apps.accounts.forms import StyledFormMixin
from apps.accounts.models import User
from apps.catalog.models import BookCopy
from .models import Fine


class IssueLoanForm(StyledFormMixin, forms.Form):
    member = forms.ModelChoiceField(
        queryset=User.objects.filter(is_active=True).order_by("first_name", "username"),
        label="Member",
    )
    copy = forms.ModelChoiceField(
        queryset=BookCopy.objects.select_related("book", "shelf").filter(
            status__in=[BookCopy.Status.AVAILABLE, BookCopy.Status.RESERVED]
        ).order_by("book__title", "accession_number"),
        label="Book Copy",
    )
    due_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}),
        required=False,
        help_text="Leave blank to calculate automatically from the member's tier.",
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Optional checkout notes..."}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["due_date"].initial = timezone.localdate() + timedelta(days=14)
        self._apply_bootstrap()


class ReturnLoanForm(StyledFormMixin, forms.Form):
    condition_in = forms.ChoiceField(choices=BookCopy.Condition.choices, label="Condition on Return")
    mark_lost = forms.BooleanField(required=False, label="Mark copy as lost (assess replacement fee)")
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class FinePaymentForm(StyledFormMixin, forms.Form):
    amount = forms.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0.01"))
    payment_method = forms.ChoiceField(
        choices=[
            (Fine.PaymentMethod.CASH, "Cash"),
            (Fine.PaymentMethod.CARD, "Card"),
            (Fine.PaymentMethod.ONLINE, "Online / UPI"),
        ]
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class ManualFineForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Fine
        fields = ("member", "reason", "description", "amount")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["member"].queryset = User.objects.filter(is_active=True).order_by("first_name", "username")
        self._apply_bootstrap()

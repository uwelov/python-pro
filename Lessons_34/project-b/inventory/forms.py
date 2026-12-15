from django import forms
from django.utils.translation import gettext_lazy as _

from .models import StockItem


class StockItemForm(forms.ModelForm):
    """Item metadata only: quantities change through receipts / reservations."""

    class Meta:
        model = StockItem
        fields = ["book_id", "title", "location", "reorder_level"]
        widgets = {name: forms.TextInput(attrs={"class": "form-control"}) for name in ("title", "location")} | {
            "book_id": forms.NumberInput(attrs={"class": "form-control"}),
            "reorder_level": forms.NumberInput(attrs={"class": "form-control"}),
        }


class ReceiveStockForm(forms.Form):
    quantity = forms.IntegerField(
        label=_("Quantity"), min_value=1, max_value=100_000, widget=forms.NumberInput(attrs={"class": "form-control"})
    )
    note = forms.CharField(
        label=_("Note"), required=False, max_length=255, widget=forms.TextInput(attrs={"class": "form-control"})
    )

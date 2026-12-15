"""Bootstrap web UI for warehouse staff. Class-based views with a shared inheritance chain::

    WarehouseAccessMixin (login + permission + common context)
        |- DashboardView(TemplateView)
        |- StockListView(ListView)  <- StockQuerysetMixin
        |- StockDetailView(DetailView)
        |- StockCreateView / StockUpdateView(StockFormMixin, Create/UpdateView)
        |- ReceiveStockView(FormView)
        `- ReservationListView(ListView)
"""

from __future__ import annotations

import logging

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.generic import CreateView, DetailView, FormView, ListView, TemplateView, UpdateView

from . import analytics, services
from .forms import ReceiveStockForm, StockItemForm
from .models import Reservation, StockItem

logger = logging.getLogger(__name__)


class WarehouseAccessMixin(LoginRequiredMixin, PermissionRequiredMixin):
    """Anonymous -> login page; authenticated without permission -> 403."""

    raise_exception = False
    permission_required = "inventory.view_stockitem"
    section = ""

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            from django.core.exceptions import PermissionDenied

            raise PermissionDenied
        return super().handle_no_permission()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["section"] = self.section
        return context


class DashboardView(WarehouseAccessMixin, TemplateView):
    template_name = "inventory/dashboard.html"
    section = "dashboard"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["summary"] = analytics.get_summary()
        return context


class StockQuerysetMixin:
    model = StockItem

    def get_queryset(self):
        queryset = StockItem.objects.all()
        query = self.request.GET.get("q", "").strip()
        if query:
            filters = Q(title__icontains=query) | Q(location__icontains=query)
            if query.isdigit():
                filters |= Q(book_id=int(query))
            queryset = queryset.filter(filters)
        if self.request.GET.get("low"):
            queryset = queryset.filter(quantity_on_hand__lte=F("quantity_reserved") + F("reorder_level"))
        return queryset


class StockListView(WarehouseAccessMixin, StockQuerysetMixin, ListView):
    template_name = "inventory/stock_list.html"
    paginate_by = 20
    section = "stock"


class StockDetailView(WarehouseAccessMixin, DetailView):
    model = StockItem
    template_name = "inventory/stock_detail.html"
    section = "stock"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["movements"] = self.object.movements.select_related("created_by")[:50]
        return context


class StockFormMixin:
    model = StockItem
    form_class = StockItemForm
    template_name = "inventory/stock_form.html"
    section = "stock"

    def form_valid(self, form):
        response = super().form_valid(form)
        logger.info("Stock item %s saved by %s", self.object.pk, self.request.user)
        messages.success(self.request, _("Stock item saved."))
        return response


class StockCreateView(WarehouseAccessMixin, StockFormMixin, CreateView):
    permission_required = "inventory.add_stockitem"


class StockUpdateView(WarehouseAccessMixin, StockFormMixin, UpdateView):
    permission_required = "inventory.change_stockitem"


class ReceiveStockView(WarehouseAccessMixin, FormView):
    form_class = ReceiveStockForm
    template_name = "inventory/receive_form.html"
    permission_required = "inventory.receive_stock"
    section = "stock"

    def dispatch(self, request, *args, **kwargs):
        self.item = get_object_or_404(StockItem, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["item"] = self.item
        return context

    def form_valid(self, form):
        services.receive_stock(self.item, form.cleaned_data["quantity"], user=self.request.user, note=form.cleaned_data["note"])
        messages.success(self.request, _("Stock received."))
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("inventory:stock-detail", kwargs={"pk": self.item.pk})


class ReservationListView(WarehouseAccessMixin, ListView):
    model = Reservation
    template_name = "inventory/reservation_list.html"
    permission_required = "inventory.view_reservation"
    paginate_by = 25
    section = "reservations"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = Reservation.Status.choices
        return context

    def get_queryset(self):
        queryset = Reservation.objects.prefetch_related("lines__stock_item")
        status = self.request.GET.get("status")
        if status in Reservation.Status.values:
            queryset = queryset.filter(status=status)
        return queryset

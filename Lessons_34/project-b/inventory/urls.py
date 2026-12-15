from django.urls import path

from . import views

app_name = "inventory"
urlpatterns = [
    path("", views.DashboardView.as_view(), name="dashboard"),
    path("stock/", views.StockListView.as_view(), name="stock-list"),
    path("stock/new/", views.StockCreateView.as_view(), name="stock-create"),
    path("stock/<int:pk>/", views.StockDetailView.as_view(), name="stock-detail"),
    path("stock/<int:pk>/edit/", views.StockUpdateView.as_view(), name="stock-update"),
    path("stock/<int:pk>/receive/", views.ReceiveStockView.as_view(), name="stock-receive"),
    path("reservations/", views.ReservationListView.as_view(), name="reservation-list"),
]

from django.urls import path

from . import views

app_name = "accounts"
urlpatterns = [
    path("login/", views.WarehouseLoginView.as_view(), name="login"),
    path("logout/", views.WarehouseLogoutView.as_view(), name="logout"),
]

"""URLconf REST API. Підключається під `/api/` (namespace `api`).

    /api/auth/token/{,refresh/,verify/,blacklist/}   JWT
    /api/v1/{books,categories,orders,cart}/          ресурси (роутер)
    /api/schema/, /api/docs/, /api/redoc/            OpenAPI-схема та документація
"""

from __future__ import annotations

from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny
from rest_framework.routers import APIRootView, DefaultRouter

from . import views

app_name = "api"

class PublicAPIRootView(APIRootView):
    """Корінь API (перелік ресурсів) — публічний, як і сам каталог."""

    permission_classes = [AllowAny]


class PublicRouter(DefaultRouter):
    APIRootView = PublicAPIRootView


router = PublicRouter()
router.register("books", views.BookViewSet, basename="book")
router.register("categories", views.CategoryViewSet, basename="category")
router.register("orders", views.OrderViewSet, basename="order")
router.register("cart", views.CartViewSet, basename="cart")

urlpatterns = [
    path("auth/token/", views.TokenObtainView.as_view(), name="token_obtain_pair"),
    path("auth/token/refresh/", views.TokenRefreshThrottledView.as_view(), name="token_refresh"),
    path("auth/token/verify/", views.TokenVerifyThrottledView.as_view(), name="token_verify"),
    path("auth/token/blacklist/", views.TokenBlacklistThrottledView.as_view(), name="token_blacklist"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api:schema"), name="docs"),
    path("redoc/", SpectacularRedocView.as_view(url_name="api:schema"), name="redoc"),
    path("v1/", include(router.urls)),
]

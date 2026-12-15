"""REST API routes, mounted under ``/api/``.

    /api/auth/token/{,refresh/,verify/,blacklist/}
    /api/v1/{stock,reservations}/   /api/v1/analytics/summary/
    /api/schema/  /api/docs/  /api/redoc/
"""

from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from . import views

app_name = "api"

router = DefaultRouter()
router.register("stock", views.StockItemViewSet, basename="stock")
router.register("reservations", views.ReservationViewSet, basename="reservation")

urlpatterns = [
    path("auth/token/", views.TokenObtainView.as_view(), name="token_obtain_pair"),
    path("auth/token/refresh/", views.TokenRefreshView_.as_view(), name="token_refresh"),
    path("auth/token/verify/", views.TokenVerifyView_.as_view(), name="token_verify"),
    path("auth/token/blacklist/", views.TokenBlacklistView_.as_view(), name="token_blacklist"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api:schema"), name="docs"),
    path("redoc/", SpectacularRedocView.as_view(url_name="api:schema"), name="redoc"),
    path("v1/analytics/summary/", views.AnalyticsSummaryView.as_view(), name="analytics-summary"),
    path("v1/", include(router.urls)),
]

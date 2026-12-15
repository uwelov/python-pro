"""ViewSets REST API: книги, категорії, замовлення, кошик (+ JWT-в'юхи з throttling)."""

from __future__ import annotations

import logging

import stripe
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.db.models import Count, Prefetch
from django.urls import reverse
from django.utils.translation import gettext as _
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.permissions import (
    AllowAny, DjangoModelPermissionsOrAnonReadOnly, IsAdminUser, IsAuthenticated,
)
from rest_framework.response import Response
from rest_framework_simplejwt.views import (
    TokenBlacklistView, TokenObtainPairView, TokenRefreshView, TokenVerifyView,
)

from catalog.models import Book, Category
from orders.warehouse import WarehouseClient, WarehouseError
from orders import payments, services
from orders.models import CartItem, Order

from .filters import BookFilter, OrderFilter
from .permissions import IsAdminOrReadOnly, IsOwnerOrReadOnly
from .serializers import (
    BookAvailabilitySerializer, BookSerializer, CartItemSerializer, CartSummarySerializer, CategoryDetailSerializer,
    CategorySerializer, DetailSerializer, OrderPaymentSerializer, OrderSerializer,
)

logger = logging.getLogger(__name__)


# ----------------------------------------------------------------- Винятки

class OrderRejected(APIException):
    """400: замовлення не можна оформити/змінити (порожній кошик, нестача на складі, неправильний стан)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "order_rejected"


class PaymentUnavailable(APIException):
    """503: платіжна система (Stripe) недоступна або не налаштована."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "payment_unavailable"


class Conflict(APIException):
    """409: дія суперечить поточному стану ресурсу."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"


# ------------------------------------------------------------------ Каталог

@extend_schema_view(
    list=extend_schema(tags=["books"], summary="Список книг (фільтри, пошук, сортування, 20 на сторінку)"),
    retrieve=extend_schema(tags=["books"], summary="Книга за id"),
    create=extend_schema(tags=["books"], summary="Створити книгу (адміністратор або користувач з правом add_book)"),
    update=extend_schema(tags=["books"], summary="Замінити книгу (власник запису або адміністратор)"),
    partial_update=extend_schema(tags=["books"], summary="Змінити поля книги (власник запису або адміністратор)"),
    destroy=extend_schema(tags=["books"], summary="Видалити книгу (власник запису або адміністратор)"),
)
class BookViewSet(viewsets.ModelViewSet):
    """Книги. Читання — всім; запис — `IsAdminUser` АБО (модельні права **і** `IsOwnerOrReadOnly`).

    Тобто адміністратор (`is_staff`) змінює будь-яку книгу, а «бібліотекар» (група з правами
    `add/change/delete_book`) — лише ті, які створив сам (`created_by`).
    """

    queryset = Book.objects.select_related("category", "created_by")
    serializer_class = BookSerializer
    permission_classes = [IsAdminUser | (DjangoModelPermissionsOrAnonReadOnly & IsOwnerOrReadOnly)]
    filterset_class = BookFilter
    search_fields = ["title", "author", "description"]
    ordering_fields = ["price", "title", "created_at", "stock"]
    ordering = ["title", "pk"]
    owner_field = "created_by"

    def perform_create(self, serializer: BookSerializer) -> None:
        """Записує автора запису — на ньому тримається `IsOwnerOrReadOnly`."""
        serializer.save(created_by=self.request.user)

    @extend_schema(
        tags=["books"], summary="Наявність книги (склад ProjectB, із запасним локальним значенням)",
        responses=BookAvailabilitySerializer,
    )
    @action(detail=True, methods=["get"], permission_classes=[AllowAny], pagination_class=None)
    def availability(self, request, pk=None):
        """Наявність із складського сервісу (кеш 30 с). Якщо склад недоступний або книги в ньому немає —
        повертаємо локальний `Book.stock` з `source="local"`: каталог не «падає» разом зі складом."""
        book = self.get_object()
        if settings.WAREHOUSE_ENABLED:
            key = f"warehouse:availability:{book.pk}"
            row = cache.get(key)
            if row is None:
                try:
                    row = WarehouseClient().availability([book.pk]).get(book.pk)
                except WarehouseError as exc:
                    logger.warning("Склад недоступний для книги #%s (%s) — віддаю локальний залишок", book.pk, exc)
                    row = None
                else:
                    if row is not None:
                        cache.set(key, row, timeout=settings.WAREHOUSE_AVAILABILITY_CACHE_TTL)
            if row is not None:
                data = {"book_id": book.pk, "available": row["available"], "in_stock": row["available"] > 0, "source": "warehouse"}
                return Response(BookAvailabilitySerializer(data).data)
        data = {"book_id": book.pk, "available": book.stock, "in_stock": book.in_stock, "source": "local"}
        return Response(BookAvailabilitySerializer(data).data)


@extend_schema_view(
    list=extend_schema(tags=["categories"], summary="Список категорій з кількістю книг"),
    retrieve=extend_schema(tags=["categories"], summary="Категорія за slug з вкладеними книгами (перші 20)"),
    create=extend_schema(tags=["categories"], summary="Створити категорію (лише адміністратор)"),
    update=extend_schema(tags=["categories"], summary="Замінити категорію (лише адміністратор)"),
    partial_update=extend_schema(tags=["categories"], summary="Змінити категорію (лише адміністратор)"),
    destroy=extend_schema(
        tags=["categories"], summary="Видалити порожню категорію (лише адміністратор)",
        responses={204: None, 409: OpenApiResponse(DetailSerializer, description="У категорії є книги")},
    ),
)
class CategoryViewSet(viewsets.ModelViewSet):
    """Категорії (за slug). Читання — всім, запис — лише персонал (`IsAdminOrReadOnly`)."""

    lookup_field = "slug"
    permission_classes = [IsAdminOrReadOnly]
    search_fields = ["name"]
    ordering_fields = ["name", "book_count"]
    ordering = ["name"]

    def get_queryset(self):
        """Категорії з `book_count`; для retrieve — ще й перші 20 книг одним додатковим запитом."""
        queryset = Category.objects.annotate(book_count=Count("books"))
        if self.action == "retrieve":
            # Зрізаний Prefetch ([:20]) у Django працює лише з to_attr (інакше TypeError, який DRF
            # у get_object() мовчки перетворює на 404). Серіалізатор читає `prefetched_books`.
            queryset = queryset.prefetch_related(
                Prefetch("books", queryset=Book.objects.order_by("title", "pk")[:20], to_attr="prefetched_books")
            )
        return queryset

    def get_serializer_class(self):
        """Деталі категорії — з вкладеними книгами, у списку — без."""
        return CategoryDetailSerializer if self.action == "retrieve" else CategorySerializer

    def perform_destroy(self, instance: Category) -> None:
        """Не дозволяє видалити категорію з книгами (каскад мовчки знищив би весь каталог розділу)."""
        if instance.books.exists():
            raise Conflict(_("Категорія містить книги — спершу перенесіть або видаліть їх."))
        instance.delete()


# ------------------------------------------------------------------- Кошик

@extend_schema_view(
    list=extend_schema(tags=["cart"], summary="Позиції мого кошика"),
    retrieve=extend_schema(tags=["cart"], summary="Позиція кошика"),
    create=extend_schema(
        tags=["cart"], summary="Додати книгу в кошик (повторне додавання збільшує кількість)",
        responses={201: CartItemSerializer, 200: CartItemSerializer},
    ),
    partial_update=extend_schema(tags=["cart"], summary="Змінити кількість у позиції"),
    destroy=extend_schema(tags=["cart"], summary="Прибрати позицію з кошика"),
)
class CartViewSet(viewsets.ModelViewSet):
    """Кошик поточного користувача (зберігається в БД; окремий від сесійного кошика сайту)."""

    serializer_class = CartItemSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    pagination_class = None  # кошик невеликий — віддаємо повністю

    def get_queryset(self):
        """Лише позиції поточного користувача (чужі дають 404)."""
        if getattr(self, "swagger_fake_view", False):
            return CartItem.objects.none()
        return CartItem.objects.filter(user=self.request.user).select_related("book")

    def perform_create(self, serializer: CartItemSerializer) -> None:
        """Прив'язує позицію до користувача з токена."""
        serializer.save(user=self.request.user)

    def create(self, request, *args, **kwargs):
        """201 — нова позиція; 200 — збільшено кількість наявної."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        code = status.HTTP_201_CREATED if serializer.created else status.HTTP_200_OK
        return Response(self.get_serializer(serializer.instance).data, status=code)

    @extend_schema(tags=["cart"], summary="Підсумок кошика", responses=CartSummarySerializer)
    @action(detail=False, methods=["get"])
    def summary(self, request):
        """Кількість позицій, примірників і загальна сума кошика."""
        items = list(self.get_queryset())
        data = {
            "distinct_items": len(items),
            "total_quantity": sum(i.quantity for i in items),
            "total_price": sum((i.get_total() for i in items), 0),
        }
        return Response(CartSummarySerializer(data).data)

    @extend_schema(tags=["cart"], summary="Очистити кошик", request=None, responses={204: None})
    @action(detail=False, methods=["delete"])
    def clear(self, request):
        """Видаляє всі позиції кошика."""
        self.get_queryset().delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# -------------------------------------------------------------- Замовлення

@extend_schema_view(
    list=extend_schema(tags=["orders"], summary="Мої замовлення (адміністратор бачить усі)"),
    retrieve=extend_schema(tags=["orders"], summary="Замовлення з позиціями"),
    create=extend_schema(
        tags=["orders"], summary="Оформити замовлення з поточного кошика",
        description="Атомарно резервує книги на складі, створює замовлення й очищає кошик. "
                    "Лист клієнту надсилається після коміту. Оплата — окремо: `POST /orders/{id}/pay/`.",
        responses={201: OrderSerializer, 400: OpenApiResponse(DetailSerializer, description="Порожній кошик або нестача на складі")},
    ),
)
class OrderViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Замовлення. `IsAuthenticated` + `IsOwnerOrReadOnly`: змінювати (cancel/pay) може лише власник.

    Звичайний користувач бачить лише свої замовлення, персонал — усі (але тільки для читання).
    """

    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated, IsOwnerOrReadOnly]
    filterset_class = OrderFilter
    ordering_fields = ["created_at", "status"]
    ordering = ["-created_at"]
    search_fields = []
    owner_field = "user"

    def get_throttles(self):
        """Дії, що змінюють стан, підпадають під окремий (суворіший) ліміт `orders`."""
        self.throttle_scope = "orders" if self.action in {"create", "pay", "cancel"} else None
        return super().get_throttles()

    def get_queryset(self):
        """Власні замовлення користувача; для персоналу — всі."""
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()
        queryset = Order.objects.prefetch_related("items__book")
        return queryset if self.request.user.is_staff else queryset.filter(user=self.request.user)

    def create(self, request, *args, **kwargs):
        """Створює замовлення з кошика користувача в одній транзакції.

        Raises:
            OrderRejected: кошик порожній або на складі бракує книг (транзакція відкочена повністю).
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        lines = [(i.book_id, i.quantity) for i in CartItem.objects.filter(user=request.user)]
        try:
            with transaction.atomic():
                order = services.create_order(user=request.user, lines=lines, **serializer.validated_data)
                CartItem.objects.filter(user=request.user).delete()
        except services.OrderError as exc:
            raise OrderRejected(str(exc)) from exc
        return Response(self.get_serializer(self.get_queryset().get(pk=order.pk)).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        tags=["orders"], summary="Скасувати неоплачене замовлення", request=None,
        responses={200: OrderSerializer, 400: OpenApiResponse(DetailSerializer, description="Замовлення вже не можна скасувати")},
    )
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """Скасовує замовлення й повертає книги на склад (лише власник)."""
        order = self.get_object()
        if not services.cancel_order(order.pk):
            raise OrderRejected(_("Це замовлення вже не можна скасувати."))
        return Response(self.get_serializer(self.get_queryset().get(pk=order.pk)).data)

    @extend_schema(
        tags=["orders"], summary="Почати оплату: створити Stripe Checkout Session", request=None,
        responses={
            200: OrderPaymentSerializer,
            400: OpenApiResponse(DetailSerializer, description="Замовлення не очікує оплати"),
            503: OpenApiResponse(DetailSerializer, description="Платіжна система недоступна"),
        },
    )
    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        """Повертає `checkout_url` — на нього клієнт перенаправляє користувача для оплати.

        Підтвердження оплати приходить вебхуком Stripe (`/stripe/webhook/`).
        """
        order = self.get_object()
        if not order.is_pending:
            raise OrderRejected(_("Це замовлення не очікує оплати."))

        success_url = request.build_absolute_uri(
            reverse("orders:order-success", kwargs={"pk": order.pk})
        ) + "?session_id={CHECKOUT_SESSION_ID}"
        try:
            session = payments.create_checkout_session(
                order, success_url=success_url, cancel_url=request.build_absolute_uri(order.get_absolute_url())
            )
        except (stripe.StripeError, ImproperlyConfigured) as exc:
            logger.exception("API: не вдалося створити Stripe Checkout Session для #%s", order.pk)
            raise PaymentUnavailable(_("Платіжна система тимчасово недоступна. Спробуйте пізніше.")) from exc

        Order.objects.filter(pk=order.pk).update(stripe_session_id=session.id)
        return Response({"checkout_url": session.url, "session_id": session.id})


# --------------------------------------------------------------------- JWT

class _AuthThrottleMixin:
    """Усі JWT-ендпоінти — під суворим лімітом `auth` (захист від перебору паролів)."""

    throttle_scope = "auth"


@extend_schema(tags=["auth"], summary="Отримати пару токенів (access + refresh) за логіном і паролем")
class TokenObtainView(_AuthThrottleMixin, TokenObtainPairView):
    """POST `{"username", "password"}` -> `{"access", "refresh"}`."""


@extend_schema(tags=["auth"], summary="Оновити access-токен за refresh-токеном (refresh ротується)")
class TokenRefreshThrottledView(_AuthThrottleMixin, TokenRefreshView):
    """POST `{"refresh"}` -> нові `{"access", "refresh"}`; старий refresh потрапляє в чорний список."""


@extend_schema(tags=["auth"], summary="Перевірити токен (200 — дійсний, 401 — ні)")
class TokenVerifyThrottledView(_AuthThrottleMixin, TokenVerifyView):
    """POST `{"token"}` -> `{}`, якщо токен дійсний."""


@extend_schema(tags=["auth"], summary="Вийти: занести refresh-токен у чорний список")
class TokenBlacklistThrottledView(_AuthThrottleMixin, TokenBlacklistView):
    """POST `{"refresh"}` -> `{}`; після цього refresh більше не приймається."""

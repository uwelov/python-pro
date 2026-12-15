"""Серіалізатори REST API (з вкладеними серіалізаторами)."""

from __future__ import annotations

from django.utils.translation import gettext as _
from rest_framework import serializers

from catalog.models import Book, Category
from orders.models import CartItem, Order, OrderItem


# ------------------------------------------------------------------ Каталог

class CategoryBriefSerializer(serializers.ModelSerializer):
    """Коротко про категорію — вкладається в книгу."""

    class Meta:
        model = Category
        fields = ["id", "name", "slug"]


class BookBriefSerializer(serializers.ModelSerializer):
    """Коротко про книгу — вкладається в позиції кошика/замовлення та в категорію."""

    class Meta:
        model = Book
        fields = ["id", "title", "author", "price"]


class BookSerializer(serializers.ModelSerializer):
    """Книга. Читання — з вкладеною категорією (`category`), запис — через `category_id`."""

    category = CategoryBriefSerializer(read_only=True)
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(), source="category", write_only=True,
        help_text="id категорії (для створення та зміни)",
    )
    in_stock = serializers.BooleanField(read_only=True)
    created_by = serializers.StringRelatedField(read_only=True)

    class Meta:
        model = Book
        fields = [
            "id", "title", "author", "price", "description", "stock", "in_stock",
            "category", "category_id", "created_by", "created_at",
        ]
        read_only_fields = ["created_at"]


class CategorySerializer(serializers.ModelSerializer):
    """Категорія з кількістю книг (`book_count` — анотація QuerySet)."""

    book_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "book_count"]


class CategoryDetailSerializer(CategorySerializer):
    """Категорія з вкладеними книгами (перші 20; повний список — `/books/?category=<slug>`)."""

    books = BookBriefSerializer(many=True, read_only=True, source="prefetched_books")

    class Meta(CategorySerializer.Meta):
        fields = CategorySerializer.Meta.fields + ["books"]


# ------------------------------------------------------------------- Кошик

class CartItemSerializer(serializers.ModelSerializer):
    """Позиція кошика. Додавання: `{"book_id": 1, "quantity": 2}` (повторне додавання збільшує кількість)."""

    book = BookBriefSerializer(read_only=True)
    book_id = serializers.PrimaryKeyRelatedField(
        queryset=Book.objects.all(), source="book", write_only=True, required=True,
    )
    line_total = serializers.DecimalField(
        max_digits=12, decimal_places=2, source="get_total", read_only=True
    )

    class Meta:
        model = CartItem
        fields = ["id", "book", "book_id", "quantity", "line_total"]

    def validate(self, attrs):
        """Не дозволяє покласти в кошик більше, ніж є на складі (з урахуванням уже доданого)."""
        request = self.context["request"]
        if self.instance is not None:                       # PATCH: задається нова кількість
            book, total = self.instance.book, attrs.get("quantity", self.instance.quantity)
        else:                                               # POST: додається до наявного
            book = attrs["book"]
            existing = CartItem.objects.filter(user=request.user, book=book).values_list("quantity", flat=True).first() or 0
            total = existing + attrs.get("quantity", 1)

        if book.stock == 0:
            raise serializers.ValidationError({"book_id": _("«%(title)s» немає в наявності.") % {"title": book.title}})
        if total > book.stock:
            raise serializers.ValidationError(
                {"quantity": _("Доступно лише %(stock)d шт. «%(title)s».") % {"stock": book.stock, "title": book.title}}
            )
        return attrs

    def create(self, validated_data):
        """Створює позицію або збільшує кількість наявної (`self.created` вказує, що саме сталось)."""
        user, book = validated_data["user"], validated_data["book"]
        item, self.created = CartItem.objects.get_or_create(
            user=user, book=book, defaults={"quantity": validated_data.get("quantity", 1)}
        )
        if not self.created:
            item.quantity += validated_data.get("quantity", 1)
            item.save(update_fields=["quantity", "updated_at"])
        return item

    def update(self, instance, validated_data):
        """Змінює лише кількість; книгу в наявній позиції змінити не можна."""
        validated_data.pop("book", None)
        return super().update(instance, validated_data)


class CartSummarySerializer(serializers.Serializer):
    """Підсумок кошика."""

    distinct_items = serializers.IntegerField(help_text="Кількість різних книг")
    total_quantity = serializers.IntegerField(help_text="Загальна кількість примірників")
    total_price = serializers.DecimalField(max_digits=12, decimal_places=2)


# --------------------------------------------------------------- Замовлення

class OrderItemSerializer(serializers.ModelSerializer):
    """Позиція замовлення зі знімком назви/ціни та (якщо книга ще існує) вкладеною книгою."""

    book = BookBriefSerializer(read_only=True, allow_null=True)
    line_total = serializers.DecimalField(max_digits=12, decimal_places=2, source="get_cost", read_only=True)

    class Meta:
        model = OrderItem
        fields = ["id", "book", "book_title", "price", "quantity", "line_total"]


class OrderSerializer(serializers.ModelSerializer):
    """Замовлення з вкладеними позиціями. Створення — лише контактні дані, склад береться з кошика."""

    items = OrderItemSerializer(many=True, read_only=True)
    total_cost = serializers.DecimalField(max_digits=12, decimal_places=2, source="get_total_cost", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Order
        fields = [
            "id", "status", "status_display", "full_name", "email", "phone",
            "items", "total_cost", "created_at", "paid_at", "warehouse_status",
        ]
        read_only_fields = ["status", "created_at", "paid_at", "warehouse_status"]


class OrderPaymentSerializer(serializers.Serializer):
    """Відповідь на `POST /orders/{id}/pay/`: куди перенаправити клієнта для оплати."""

    checkout_url = serializers.URLField(help_text="Сторінка оплати Stripe Checkout")
    session_id = serializers.CharField()


class DetailSerializer(serializers.Serializer):
    """Типова відповідь з повідомленням (для документації помилок)."""

    detail = serializers.CharField()



class BookAvailabilitySerializer(serializers.Serializer):
    """Відповідь `GET /books/{id}/availability/`."""

    book_id = serializers.IntegerField()
    available = serializers.IntegerField(help_text="Скільки одиниць можна замовити просто зараз")
    in_stock = serializers.BooleanField()
    source = serializers.ChoiceField(
        choices=["warehouse", "local"],
        help_text="`warehouse` — актуальні дані складського сервісу; `local` — запасний варіант (локальний Book.stock)",
    )

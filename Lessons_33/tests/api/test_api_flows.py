"""Наскрізні API-сценарії: JWT -> каталог -> кошик -> замовлення -> оплата -> вебхук."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from catalog.models import Book
from orders.models import CartItem, Order
from tests.factories import BookFactory, CategoryFactory

pytestmark = pytest.mark.django_db

CONTACT = {"full_name": "Іван Тест", "email": "ivan@example.com"}


def login(user):
    """Справжній вхід: POST /api/auth/token/ -> клієнт із Bearer-токеном."""
    anon = APIClient()
    tokens = anon.post(reverse("api:token_obtain_pair"), {"username": user.username, "password": "pw12345!"}).data
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    client.tokens = tokens
    return client


def test_full_purchase_journey(api, user, book, book2, mock_stripe, post_webhook, django_capture_on_commit_callbacks):
    # 1. гість переглядає каталог без токена
    assert api.get(reverse("api:book-list")).data["count"] == 2

    # 2. вхід і наповнення кошика
    client = login(user)
    client.post(reverse("api:cart-list"), {"book_id": book.pk, "quantity": 2})
    client.post(reverse("api:cart-list"), {"book_id": book2.pk, "quantity": 1})
    summary = client.get(reverse("api:cart-summary")).data
    assert summary["total_quantity"] == 3 and Decimal(summary["total_price"]) == Decimal("1050.50")

    # 3. оформлення (кошик -> замовлення)
    with django_capture_on_commit_callbacks(execute=True):
        order = client.post(reverse("api:order-list"), CONTACT, format="json").data
    assert order["status"] == "pending" and client.get(reverse("api:cart-list")).data == []

    # 4. оплата: отримуємо посилання на Stripe Checkout
    pay = client.post(reverse("api:order-pay", args=[order["id"]])).data
    assert pay["checkout_url"].startswith("https://checkout.stripe.com/")

    # 5. Stripe підтверджує оплату вебхуком (з Django-клієнтом, без JWT — підпис замість токена)
    assert post_webhook("checkout.session.completed", order["id"], amount_total=105050, currency="uah").status_code == 200

    # 6. клієнт бачить оплачене замовлення
    final = client.get(reverse("api:order-detail", args=[order["id"]])).data
    assert final["status"] == "paid" and final["paid_at"] and final["status_display"] == "Оплачено"
    book.refresh_from_db()
    assert book.stock == 3


def test_expired_access_token_can_be_renewed_with_refresh(user):
    client = login(user)
    expired = AccessToken(client.tokens["access"])
    expired.set_exp(lifetime=-timedelta(minutes=1))
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {expired}")
    rejected = client.get(reverse("api:cart-list"))
    assert rejected.status_code == 401 and rejected.data["code"] == "token_not_valid"

    fresh = APIClient().post(reverse("api:token_refresh"), {"refresh": client.tokens["refresh"]}).data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {fresh['access']}")
    assert client.get(reverse("api:cart-list")).status_code == 200


def test_logout_makes_refresh_token_useless(user):
    client = login(user)
    assert client.post(reverse("api:token_blacklist"), {"refresh": client.tokens["refresh"]}).status_code == 200
    assert APIClient().post(reverse("api:token_refresh"), {"refresh": client.tokens["refresh"]}).status_code == 401


def test_librarian_manages_own_catalog_via_api(librarian, librarian2, staff, category):
    client = login(librarian)
    created = client.post(reverse("api:book-list"), {"title": "Нова", "author": "А", "price": "10.00", "stock": 3, "category_id": category.pk}).data
    url = reverse("api:book-detail", args=[created["id"]])
    assert client.patch(url, {"price": "12.50"}).data["price"] == "12.50"
    assert login(librarian2).patch(url, {"price": "1.00"}).status_code == 403     # чужа книга
    assert login(staff).patch(url, {"price": "11.00"}).status_code == 200           # адмін може все
    assert client.delete(url).status_code == 204 and not Book.objects.exists()


def test_cancelling_an_order_frees_stock_and_cart_works_again(user, book):
    client = login(user)
    client.post(reverse("api:cart-list"), {"book_id": book.pk, "quantity": 5})
    order_id = client.post(reverse("api:order-list"), CONTACT, format="json").data["id"]
    assert BookFactory._meta.model.objects.get(pk=book.pk).stock == 0
    assert client.post(reverse("api:cart-list"), {"book_id": book.pk}).status_code == 400   # розпродано
    client.post(reverse("api:order-cancel", args=[order_id]))
    assert client.post(reverse("api:cart-list"), {"book_id": book.pk, "quantity": 5}).status_code == 201


def test_two_buyers_competing_for_the_last_copy(api_as, user, other_user, category):
    last = BookFactory(category=category, stock=1)
    CartItem.objects.create(user=user, book=last, quantity=1)
    CartItem.objects.create(user=other_user, book=last, quantity=1)
    first = api_as(user).post(reverse("api:order-list"), CONTACT, format="json")
    second = api_as(other_user).post(reverse("api:order-list"), CONTACT, format="json")
    assert (first.status_code, second.status_code) == (201, 400)
    last.refresh_from_db()
    assert last.stock == 0 and Order.objects.count() == 1


def test_validation_errors_are_localised(api_as, user, book2):
    client = api_as(user)
    en = client.post(reverse("api:cart-list"), {"book_id": book2.pk, "quantity": 9}, HTTP_ACCEPT_LANGUAGE="en")
    uk = client.post(reverse("api:cart-list"), {"book_id": book2.pk, "quantity": 9})
    assert "Only 2 pcs" in str(en.data["quantity"]) and "Доступно лише 2" in str(uk.data["quantity"])


def test_paginated_catalog_can_be_walked_via_next_links(api):
    CategoryFactory(), BookFactory.create_batch(45)
    seen, url = [], reverse("api:book-list")
    while url:
        page = api.get(url).data
        seen += [b["id"] for b in page["results"]]
        url = page["next"]
    assert len(seen) == 45 == len(set(seen))  # жодних дублікатів/пропусків між сторінками

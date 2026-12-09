"""Orders API: створення з кошика (atomic), вкладені позиції, cancel/pay (Stripe замокано), права, фільтри."""

from decimal import Decimal

import pytest
import stripe
from django.core import mail
from django.urls import reverse

from orders.models import CartItem, Order
from tests.factories import BookFactory, OrderFactory

pytestmark = pytest.mark.django_db

LIST = "api:order-list"
CONTACT = {"full_name": "Іван Тест", "email": "ivan@example.com", "phone": "+380501112233"}


def fill_cart(user, *pairs):
    for book, quantity in pairs:
        CartItem.objects.create(user=user, book=book, quantity=quantity)


def place(client, **extra):
    return client.post(reverse(LIST), {**CONTACT, **extra}, format="json")


# ------------------------------------------------------------------ створення

def test_orders_require_authentication(api):
    assert api.get(reverse(LIST)).status_code == 401
    assert api.post(reverse(LIST), CONTACT).status_code == 401


def test_create_order_from_cart(api_as, user, book, book2, django_capture_on_commit_callbacks):
    fill_cart(user, (book, 2), (book2, 1))
    with django_capture_on_commit_callbacks(execute=True):
        response = place(api_as(user))

    assert response.status_code == 201
    data = response.data
    assert data["status"] == "pending" and Decimal(data["total_cost"]) == Decimal("1050.50")
    assert {i["book_title"]: i["quantity"] for i in data["items"]} == {"Дюна": 2, "Кобзар": 1}
    assert data["items"][0]["book"]["id"] and data["items"][0]["line_total"]
    book.refresh_from_db(), book2.refresh_from_db()
    assert (book.stock, book2.stock) == (3, 1)                  # книги зарезервовано
    assert not CartItem.objects.filter(user=user).exists()      # кошик очищено
    assert Order.objects.get().user == user


def test_order_email_is_sent_after_commit(api_as, user, book, django_capture_on_commit_callbacks):
    fill_cart(user, (book, 1))
    with django_capture_on_commit_callbacks(execute=True):
        place(api_as(user))
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [CONTACT["email"]]


def test_empty_cart_is_rejected(api_as, user):
    response = place(api_as(user))
    assert response.status_code == 400 and "порожній" in response.data["detail"]
    assert Order.objects.count() == 0


def test_insufficient_stock_rolls_back_everything(api_as, user, book, book2, django_capture_on_commit_callbacks):
    fill_cart(user, (book, 1), (book2, 2))
    BookFactory._meta.model.objects.filter(pk=book2.pk).update(stock=1)  # хтось купив раніше
    with django_capture_on_commit_callbacks(execute=True):
        response = place(api_as(user))
    assert response.status_code == 400 and "Кобзар" in response.data["detail"]
    book.refresh_from_db()
    assert book.stock == 5 and Order.objects.count() == 0       # перша позиція НЕ списана
    assert CartItem.objects.filter(user=user).count() == 2      # кошик цілий
    assert mail.outbox == []


@pytest.mark.parametrize("override", [{"full_name": ""}, {"email": "not-an-email"}])
def test_contact_validation(api_as, user, book, override):
    fill_cart(user, (book, 1))
    assert place(api_as(user), **override).status_code == 400
    assert CartItem.objects.filter(user=user).exists() and Order.objects.count() == 0


def test_error_message_follows_accept_language(api_as, user):
    response = api_as(user).post(reverse(LIST), CONTACT, format="json", HTTP_ACCEPT_LANGUAGE="en")
    assert response.data["detail"] == "The cart is empty."


# --------------------------------------------------------- читання / фільтри

def test_user_sees_only_own_orders(api_as, user, other_user, book):
    mine, theirs = OrderFactory(user=user, items=[(book, 1)]), OrderFactory(user=other_user, items=[(book, 1)])
    ids = [o["id"] for o in api_as(user).get(reverse(LIST)).data["results"]]
    assert ids == [mine.pk]
    assert api_as(user).get(reverse("api:order-detail", args=[theirs.pk])).status_code == 404


def test_order_detail_has_nested_items(api_as, user, book):
    order = OrderFactory(user=user, items=[(book, 2)])
    data = api_as(user).get(reverse("api:order-detail", args=[order.pk])).data
    assert data["status_display"] == "Очікує оплати" and data["items"][0]["book"]["title"] == "Дюна"
    assert data["items"][0]["line_total"] == "900.00" and "stripe_session_id" not in data


def test_staff_sees_all_orders(api_as, staff, user, other_user, book):
    OrderFactory(user=user), OrderFactory(user=other_user)
    assert api_as(staff).get(reverse(LIST)).data["count"] == 2


def test_filter_by_status_and_ordering(api_as, user):
    OrderFactory(user=user, status="paid"), OrderFactory(user=user), OrderFactory(user=user)
    client = api_as(user)
    assert client.get(reverse(LIST), {"status": "paid"}).data["count"] == 1
    assert client.get(reverse(LIST), {"status": "pending"}).data["count"] == 2
    assert client.get(reverse(LIST), {"status": "bogus"}).status_code == 400
    ids = [o["id"] for o in client.get(reverse(LIST), {"ordering": "-created_at"}).data["results"]]
    assert ids == sorted(ids, reverse=True)


def test_filter_by_date(api_as, user):
    OrderFactory(user=user)
    client = api_as(user)
    assert client.get(reverse(LIST), {"created_after": "2999-01-01"}).data["count"] == 0
    assert client.get(reverse(LIST), {"created_before": "2999-01-01"}).data["count"] == 1


def test_orders_are_paginated(api_as, user):
    OrderFactory.create_batch(21, user=user)
    data = api_as(user).get(reverse(LIST)).data
    assert data["count"] == 21 and len(data["results"]) == 20


def test_orders_cannot_be_edited_or_deleted_via_api(api_as, user):
    order = OrderFactory(user=user)
    url = reverse("api:order-detail", args=[order.pk])
    assert api_as(user).patch(url, {"status": "paid"}).status_code == 405
    assert api_as(user).delete(url).status_code == 405


# -------------------------------------------------------------------- cancel

def test_owner_cancels_pending_order_and_stock_returns(api_as, user, book):
    fill_cart(user, (book, 3))
    order_id = place(api_as(user)).data["id"]
    response = api_as(user).post(reverse("api:order-cancel", args=[order_id]))
    book.refresh_from_db()
    assert response.status_code == 200 and response.data["status"] == "cancelled" and book.stock == 5


def test_cannot_cancel_paid_order(api_as, user, book):
    order = OrderFactory(user=user, items=[(book, 1)], status="paid")
    assert api_as(user).post(reverse("api:order-cancel", args=[order.pk])).status_code == 400


def test_staff_can_read_but_not_cancel_foreign_order(api_as, staff, user, book):
    order = OrderFactory(user=user, items=[(book, 1)])
    assert api_as(staff).get(reverse("api:order-detail", args=[order.pk])).status_code == 200
    assert api_as(staff).post(reverse("api:order-cancel", args=[order.pk])).status_code == 403  # IsOwnerOrReadOnly
    order.refresh_from_db()
    assert order.status == "pending"


def test_other_user_cannot_cancel(api_as, user, other_user, book):
    order = OrderFactory(user=user, items=[(book, 1)])
    assert api_as(other_user).post(reverse("api:order-cancel", args=[order.pk])).status_code == 404


# ----------------------------------------------------------------------- pay

def test_pay_returns_checkout_url(api_as, user, book, mock_stripe):
    order = OrderFactory(user=user, items=[(book, 2)])
    response = api_as(user).post(reverse("api:order-pay", args=[order.pk]))
    assert response.status_code == 200
    assert response.data == {"checkout_url": "https://checkout.stripe.com/pay/cs_test_123", "session_id": "cs_test_123"}
    order.refresh_from_db()
    assert order.stripe_session_id == "cs_test_123"
    kwargs = mock_stripe.create.call_args.kwargs
    assert kwargs["metadata"] == {"order_id": str(order.pk)} and "{CHECKOUT_SESSION_ID}" in kwargs["success_url"]


def test_pay_refused_for_non_pending_order(api_as, user, book, mock_stripe):
    order = OrderFactory(user=user, items=[(book, 1)], status="paid")
    assert api_as(user).post(reverse("api:order-pay", args=[order.pk])).status_code == 400
    assert not mock_stripe.create.called


def test_pay_when_stripe_is_down_is_503(api_as, user, book, mock_stripe):
    mock_stripe.create.side_effect = stripe.APIConnectionError("down")
    order = OrderFactory(user=user, items=[(book, 1)])
    response = api_as(user).post(reverse("api:order-pay", args=[order.pk]))
    assert response.status_code == 503 and "detail" in response.data


def test_pay_without_stripe_key_is_503(api_as, user, book, settings):
    settings.STRIPE_SECRET_KEY = ""
    order = OrderFactory(user=user, items=[(book, 1)])
    assert api_as(user).post(reverse("api:order-pay", args=[order.pk])).status_code == 503


def test_other_user_cannot_pay(api_as, user, other_user, book, mock_stripe):
    order = OrderFactory(user=user, items=[(book, 1)])
    assert api_as(other_user).post(reverse("api:order-pay", args=[order.pk])).status_code == 404
    assert not mock_stripe.create.called

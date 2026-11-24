"""Books API: список (пагінація 20/стор.), фільтри, пошук, сортування, права, вкладені серіалізатори."""

from decimal import Decimal

import pytest
from django.urls import reverse

from catalog.models import Book
from tests.factories import BookFactory, CategoryFactory

pytestmark = pytest.mark.django_db

LIST = "api:book-list"


def payload(category, **extra):
    return {"title": "Нова книга", "author": "Автор", "price": "99.90", "stock": 4, "category_id": category.pk, **extra}


# ----------------------------------------------------------- читання / пагінація

def test_list_is_public_and_paginated_by_20(api):
    BookFactory.create_batch(25)
    first = api.get(reverse(LIST))
    assert first.status_code == 200 and first.data["count"] == 25 and len(first.data["results"]) == 20
    assert first.data["next"] and first.data["previous"] is None
    second = api.get(reverse(LIST), {"page": 2})
    assert len(second.data["results"]) == 5 and second.data["next"] is None


def test_page_size_can_be_lowered_and_is_capped(api):
    BookFactory.create_batch(5)
    assert len(api.get(reverse(LIST), {"page_size": 2}).data["results"]) == 2
    BookFactory.create_batch(2)
    assert api.get(reverse(LIST), {"page_size": 1000}).data["count"] == 7  # не падає, обмежено max_page_size


def test_invalid_page_is_404(api):
    assert api.get(reverse(LIST), {"page": 99}).status_code == 404


def test_book_has_nested_category(api, book):
    data = api.get(reverse("api:book-detail", args=[book.pk])).data
    assert data["category"] == {"id": book.category_id, "name": book.category.name, "slug": book.category.slug}
    assert data["in_stock"] is True and data["price"] == "450.00" and "category_id" not in data


def test_retrieve_missing_book_is_404(api, db):
    assert api.get(reverse("api:book-detail", args=[999999])).status_code == 404


# ------------------------------------------------------------ фільтри / пошук

def test_filter_by_category_slug_and_id(api):
    a, b = CategoryFactory(slug="fantasy"), CategoryFactory(slug="it")
    BookFactory(category=a), BookFactory(category=b), BookFactory(category=b)
    assert api.get(reverse(LIST), {"category": "it"}).data["count"] == 2
    assert api.get(reverse(LIST), {"category_id": a.pk}).data["count"] == 1


def test_filter_by_price_range(api):
    for price in ("10.00", "100.00", "500.00"):
        BookFactory(price=Decimal(price))
    assert api.get(reverse(LIST), {"price_min": 50, "price_max": 200}).data["count"] == 1
    assert api.get(reverse(LIST), {"price_min": 100}).data["count"] == 2


def test_filter_in_stock(api):
    BookFactory(stock=0), BookFactory(stock=3), BookFactory(stock=1)
    assert api.get(reverse(LIST), {"in_stock": "true"}).data["count"] == 2
    assert api.get(reverse(LIST), {"in_stock": "false"}).data["count"] == 1


def test_search_is_case_insensitive_for_cyrillic(api):
    BookFactory(title="Дюна", author="Френк Герберт"), BookFactory(title="Кобзар", author="Тарас Шевченко")
    assert [b["title"] for b in api.get(reverse(LIST), {"search": "ГЕРБЕРТ"}).data["results"]] == ["Дюна"]
    assert api.get(reverse(LIST), {"author": "шевч"}).data["count"] == 1


def test_ordering_by_price(api):
    for price in ("30.00", "10.00", "20.00"):
        BookFactory(price=Decimal(price))
    asc = [b["price"] for b in api.get(reverse(LIST), {"ordering": "price"}).data["results"]]
    desc = [b["price"] for b in api.get(reverse(LIST), {"ordering": "-price"}).data["results"]]
    assert asc == ["10.00", "20.00", "30.00"] and desc == asc[::-1]


# -------------------------------------------------------------------- права

def test_anonymous_cannot_create(api, category):
    assert api.post(reverse(LIST), payload(category)).status_code == 401


def test_customer_without_model_permission_cannot_create(api_as, customer, category):
    assert api_as(customer).post(reverse(LIST), payload(category)).status_code == 403


def test_librarian_creates_book_and_becomes_owner(api_as, librarian, category):
    response = api_as(librarian).post(reverse(LIST), payload(category), format="json")
    assert response.status_code == 201 and response.data["category"]["slug"] == category.slug
    assert response.data["created_by"] == librarian.username
    assert Book.objects.get().created_by == librarian


def test_admin_can_create(api_as, staff, category):
    assert api_as(staff).post(reverse(LIST), payload(category)).status_code == 201


@pytest.mark.parametrize("override", [{"price": "-1"}, {"price": "abc"}, {"stock": -1}, {"title": ""}, {"category_id": 999999}])
def test_create_validation_errors(api_as, librarian, category, override):
    assert api_as(librarian).post(reverse(LIST), payload(category, **override)).status_code == 400


def test_create_requires_category(api_as, librarian, category):
    data = payload(category)
    del data["category_id"]
    assert "category_id" in api_as(librarian).post(reverse(LIST), data).data


def test_owner_can_update_and_delete_own_book(api_as, librarian, category):
    book = BookFactory(created_by=librarian, category=category)
    client = api_as(librarian)
    url = reverse("api:book-detail", args=[book.pk])
    assert client.patch(url, {"stock": 7}).data["stock"] == 7
    assert client.put(url, payload(category, title="Замінена")).data["title"] == "Замінена"
    assert client.delete(url).status_code == 204 and not Book.objects.exists()


def test_librarian_cannot_touch_someone_elses_book(api_as, librarian, librarian2, category):
    book = BookFactory(created_by=librarian2, category=category)
    client, url = api_as(librarian), reverse("api:book-detail", args=[book.pk])
    assert client.patch(url, {"stock": 1}).status_code == 403
    assert client.delete(url).status_code == 403
    book.refresh_from_db()
    assert book.stock != 1


def test_admin_can_modify_any_book(api_as, staff, librarian, category):
    book = BookFactory(created_by=librarian, category=category)
    url = reverse("api:book-detail", args=[book.pk])
    assert api_as(staff).patch(url, {"stock": 9}).status_code == 200
    assert api_as(staff).delete(url).status_code == 204


def test_book_without_owner_is_admin_only(api_as, librarian, staff, category):
    book = BookFactory(created_by=None, category=category)  # напр. акаунт автора видалено
    url = reverse("api:book-detail", args=[book.pk])
    assert api_as(librarian).patch(url, {"stock": 1}).status_code == 403
    assert api_as(staff).patch(url, {"stock": 1}).status_code == 200


def test_anonymous_cannot_modify(api, book):
    assert api.patch(reverse("api:book-detail", args=[book.pk]), {"stock": 1}).status_code == 401

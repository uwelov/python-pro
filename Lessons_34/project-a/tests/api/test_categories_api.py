"""Categories API: список з book_count, вкладені книги (перші 20), права (IsAdminOrReadOnly), захист від каскаду."""

import pytest
from django.urls import reverse

from catalog.models import Category
from tests.factories import BookFactory, CategoryFactory

pytestmark = pytest.mark.django_db


def test_list_is_public_with_book_count(api):
    fantasy = CategoryFactory(name="Фантастика")
    BookFactory.create_batch(3, category=fantasy)
    CategoryFactory(name="Історія")
    data = {c["name"]: c["book_count"] for c in api.get(reverse("api:category-list")).data["results"]}
    assert data == {"Історія": 0, "Фантастика": 3}


def test_retrieve_by_slug_has_nested_books(api, category):
    BookFactory.create_batch(2, category=category)
    data = api.get(reverse("api:category-detail", args=[category.slug])).data
    assert data["slug"] == category.slug and data["book_count"] == 2
    assert {"id", "title", "author", "price"} == set(data["books"][0])


def test_nested_books_are_capped_at_20(api, category):
    BookFactory.create_batch(25, category=category)
    data = api.get(reverse("api:category-detail", args=[category.slug])).data
    assert data["book_count"] == 25 and len(data["books"]) == 20


def test_retrieve_unknown_slug_is_404(api, db):
    assert api.get(reverse("api:category-detail", args=["nope"])).status_code == 404


def test_search_by_name(api):
    CategoryFactory(name="Фантастика"), CategoryFactory(name="Історія")
    assert api.get(reverse("api:category-list"), {"search": "істор"}).data["count"] == 1


def test_only_admin_can_write(api, api_as, user, staff):
    body = {"name": "Нова", "slug": "new"}
    assert api.post(reverse("api:category-list"), body).status_code == 401
    assert api_as(user).post(reverse("api:category-list"), body).status_code == 403
    response = api_as(staff).post(reverse("api:category-list"), body)
    assert response.status_code == 201 and Category.objects.filter(slug="new").exists()


def test_admin_update_and_duplicate_slug(api_as, staff, category):
    client = api_as(staff)
    url = reverse("api:category-detail", args=[category.slug])
    assert client.patch(url, {"name": "Змінена"}).data["name"] == "Змінена"
    other = CategoryFactory()
    assert client.patch(url, {"slug": other.slug}).status_code == 400  # унікальність


def test_regular_user_cannot_update_or_delete(api_as, user, category):
    url = reverse("api:category-detail", args=[category.slug])
    assert api_as(user).patch(url, {"name": "x"}).status_code == 403
    assert api_as(user).delete(url).status_code == 403


def test_cannot_delete_category_with_books(api_as, staff, category, book):
    response = api_as(staff).delete(reverse("api:category-detail", args=[category.slug]))
    assert response.status_code == 409 and "detail" in response.data
    assert Category.objects.filter(pk=category.pk).exists() and category.books.count() == 1


def test_can_delete_empty_category(api_as, staff, category):
    assert api_as(staff).delete(reverse("api:category-detail", args=[category.slug])).status_code == 204


def test_conflict_message_is_translated(api_as, staff, category, book):
    response = api_as(staff).delete(reverse("api:category-detail", args=[category.slug]), HTTP_ACCEPT_LANGUAGE="en")
    assert "contains books" in response.data["detail"]

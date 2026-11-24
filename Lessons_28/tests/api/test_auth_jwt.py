"""JWT: отримання, оновлення (з ротацією), перевірка, відкликання токенів."""

import pytest
from django.urls import reverse
from rest_framework_simplejwt.tokens import RefreshToken

from tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def obtain(api, user, password="pw12345!"):
    return api.post(reverse("api:token_obtain_pair"), {"username": user.username, "password": password})


def test_obtain_token_pair(api, user):
    response = obtain(api, user)
    assert response.status_code == 200 and set(response.data) == {"access", "refresh"}


@pytest.mark.parametrize("payload", [{"username": "nobody", "password": "x"}, {"username": "", "password": ""}, {}])
def test_obtain_rejects_bad_credentials(api, payload):
    assert api.post(reverse("api:token_obtain_pair"), payload).status_code in (400, 401)


def test_obtain_wrong_password_is_401(api, user):
    assert obtain(api, user, password="wrong").status_code == 401


def test_inactive_user_cannot_log_in(api):
    user = UserFactory(is_active=False)
    assert obtain(api, user).status_code == 401


def test_access_token_authenticates_requests(api, user):
    access = obtain(api, user).data["access"]
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    assert api.get(reverse("api:cart-list")).status_code == 200


def test_invalid_or_missing_token_is_401(api):
    assert api.get(reverse("api:cart-list")).status_code == 401
    api.credentials(HTTP_AUTHORIZATION="Bearer not.a.token")
    assert api.get(reverse("api:cart-list")).status_code == 401


def test_wrong_auth_scheme_is_rejected(api, user):
    access = obtain(api, user).data["access"]
    api.credentials(HTTP_AUTHORIZATION=f"Token {access}")
    assert api.get(reverse("api:cart-list")).status_code == 401


def test_refresh_rotates_and_blacklists_old_token(api, user):
    refresh = obtain(api, user).data["refresh"]
    first = api.post(reverse("api:token_refresh"), {"refresh": refresh})
    assert first.status_code == 200 and first.data["refresh"] != refresh and first.data["access"]
    # старий refresh після ротації більше не діє
    assert api.post(reverse("api:token_refresh"), {"refresh": refresh}).status_code == 401


def test_refresh_rejects_garbage(api):
    assert api.post(reverse("api:token_refresh"), {"refresh": "garbage"}).status_code == 401


def test_verify_token(api, user):
    access = obtain(api, user).data["access"]
    assert api.post(reverse("api:token_verify"), {"token": access}).status_code == 200
    assert api.post(reverse("api:token_verify"), {"token": "bad"}).status_code == 401


def test_blacklist_logs_out(api, user):
    refresh = obtain(api, user).data["refresh"]
    assert api.post(reverse("api:token_blacklist"), {"refresh": refresh}).status_code == 200
    assert api.post(reverse("api:token_refresh"), {"refresh": refresh}).status_code == 401


def test_access_token_cannot_be_used_as_refresh(api, user):
    access = str(RefreshToken.for_user(user).access_token)
    assert api.post(reverse("api:token_refresh"), {"refresh": access}).status_code == 401

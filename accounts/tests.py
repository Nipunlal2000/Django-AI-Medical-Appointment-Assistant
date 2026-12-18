import pytest
from django.urls import Resolver404, resolve

from config.settings import env_bool

from .models import User


def test_environment_booleans(monkeypatch):
    for value, expected in [("TRUE", True), ("FALSE", False)]:
        monkeypatch.setenv("TEST_FLAG", value)
        assert env_bool("TEST_FLAG") is expected
    monkeypatch.setenv("TEST_FLAG", "yes")
    with pytest.raises(ValueError):
        env_bool("TEST_FLAG")


def test_legacy_route_removed():
    with pytest.raises(Resolver404):
        resolve("/api/books/")


@pytest.mark.django_db
def test_user_and_login(api, django_user_model):
    assert django_user_model is User
    user = User.objects.create_user("demo@EXAMPLE.INVALID", "local-only", name="Demo")
    assert user.email == "demo@example.invalid"
    assert user.role == "PATIENT" and user.patient.user == user
    assert not hasattr(user, "doctor") and user.check_password("local-only")
    tokens = api.post("/api/token/", {"email": user.email, "password": "local-only"}).data
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    assert api.get("/api/patients/").data["data"][0]["id"] == user.patient.pk
    for url in ("/api/token/refresh/", "/api/api/token/refresh/"):
        assert api.post(url, {"refresh": tokens["refresh"]}).status_code == 200


@pytest.mark.django_db
def test_provisioning_is_atomic(admin_user):
    assert admin_user.is_superadmin
    assert not hasattr(admin_user, "patient") and not hasattr(admin_user, "doctor")
    for fields in ({"role": "DOCTOR"}, {"role": "SUPERADMIN"}, {"role": "OTHER"},
                   {"is_staff": True}, {"is_superuser": True}):
        with pytest.raises(ValueError):
            User.objects.create_user("bad@example.invalid", name="Test", **fields)
    with pytest.raises(ValueError):
        User.objects.create_superuser("bad@example.invalid", role="DOCTOR", name="Test")
    assert User.objects.count() == 1

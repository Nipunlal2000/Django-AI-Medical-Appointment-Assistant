import pytest
from django.core.cache import cache
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def isolate_cache(settings):
    settings.EMAIL_NOTIFICATIONS_ENABLED = False
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def admin_user(django_user_model):
    return django_user_model.objects.create_superuser("admin@example.invalid", name="Admin")


@pytest.fixture
def doctor(django_user_model):
    return django_user_model.objects.create_user(
        "doctor@example.invalid", name="Dr Demo", role="DOCTOR",
        profile={"speciality": "Dermatology", "location": "Clinic"},
    ).doctor


@pytest.fixture
def patient(django_user_model):
    return django_user_model.objects.create_user("one@example.invalid", name="One").patient

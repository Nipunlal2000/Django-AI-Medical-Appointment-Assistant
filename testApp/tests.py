from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase
from django.urls import Resolver404, resolve
from rest_framework.test import APIRequestFactory

from testproject.settings import env_bool
from .manager import UserManager
from .models import User


class BaselineTests(SimpleTestCase):
    def test_user_draft_does_not_replace_active_user(self):
        self.assertTrue(User._meta.abstract)
        self.assertEqual(get_user_model()._meta.label, "auth.User")

    def test_environment_booleans(self):
        for raw, expected in [("TRUE", True), ("FALSE", False)]:
            with patch.dict("os.environ", PHASE_ZERO_FLAG=raw):
                self.assertIs(env_bool("PHASE_ZERO_FLAG"), expected)
        with patch.dict("os.environ", PHASE_ZERO_FLAG="yes"):
            with self.assertRaises(ValueError):
                env_bool("PHASE_ZERO_FLAG")

    def test_business_routes(self):
        for route in ("doctors", "availability", "availability-slots",
                      "patients", "book-appointments"):
            view = resolve(f"/api/{route}/").func.cls
            self.assertTrue(hasattr(view, "get") and hasattr(view, "post"))
        with self.assertRaises(Resolver404):
            resolve("/api/books/")

    def test_anonymous_patient_and_booking_access_denied(self):
        factory = APIRequestFactory()
        for path in ("/api/patients/", "/api/book-appointments/"):
            for method in (factory.get, factory.post):
                self.assertEqual(resolve(path).func(method(path)).status_code, 401)


class ManagerTests(SimpleTestCase):
    def setUp(self):
        self.manager = UserManager().db_manager("default")
        self.manager.model = Mock()

    def test_patient_defaults(self):
        user = self.manager.create_user("test@EXAMPLE.COM", "sample", name="Demo")
        self.manager.model.assert_called_once_with(
            email="test@example.com", name="Demo", role="PATIENT"
        )
        user.set_password.assert_called_once_with("sample")
        user.save.assert_called_once_with(using="default")

    def test_privilege_boundaries(self):
        for kwargs in ({"role": "SUPERADMIN"}, {"role": "UNKNOWN"},
                       {"is_staff": True}, {"is_superuser": True}):
            with self.assertRaises(ValueError):
                self.manager.create_user("test@example.com", name="Demo", **kwargs)
        with self.assertRaises(ValueError):
            self.manager.create_superuser("test@example.com", name="Demo", role="DOCTOR")
        self.manager.create_superuser("admin@example.com", name="Demo")
        self.manager.model.assert_called_once_with(
            email="admin@example.com", name="Demo", role="SUPERADMIN",
            is_staff=True, is_superuser=True
        )

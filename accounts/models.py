from django.contrib.auth.models import AbstractUser
from django.db import models

from .manager import UserManager


class User(AbstractUser):
    ROLE_CHOICES = (
        ("SUPERADMIN", "Super Admin"),
        ("DOCTOR", "Doctor"),
        ("PATIENT", "Patient"),
    )

    username = None
    name = models.CharField(max_length=100, db_index=True)
    email = models.EmailField(unique=True)
    is_email_verified = models.BooleanField(default=False)
    first_name = None
    last_name = None
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    objects = UserManager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(role="SUPERADMIN", is_staff=True, is_superuser=True)
                    | models.Q(role__in=["PATIENT", "DOCTOR"], is_staff=False, is_superuser=False)
                ),
                name="account_role_matches_privileges",
            ),
        ]

    @property
    def is_superadmin(self):
        return self.role == "SUPERADMIN" and self.is_superuser and self.is_staff

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name

    def __str__(self):
        return self.email

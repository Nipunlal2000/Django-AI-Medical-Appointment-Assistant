from django.contrib.auth.base_user import BaseUserManager
from django.db import transaction


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email or not email.strip():
            raise ValueError("Email is required")
        if not (extra_fields.get("name") or "").strip():
            raise ValueError("Name is required")
        email = self.normalize_email(email.strip())
        profile = extra_fields.pop("profile", {})
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        with transaction.atomic(using=self._db):
            user.save(using=self._db)
            if user.role == "PATIENT":
                from patients.models import Patient

                Patient.objects.using(self._db).create(user=user, **profile)
            elif user.role == "DOCTOR":
                from doctors.models import Doctor

                if not profile.get("speciality") or not profile.get("location"):
                    raise ValueError("Doctor speciality and location are required")
                Doctor.objects.using(self._db).create(user=user, **profile)
        return user

    def create_user(self, email, password=None, **extra_fields):
        role = extra_fields.setdefault("role", "PATIENT")
        if role not in ("DOCTOR", "PATIENT"):
            raise ValueError("Expected a doctor or patient role")
        if extra_fields.get("is_staff") or extra_fields.get("is_superuser"):
            raise ValueError("Use create_superuser for privileged accounts")
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        if extra_fields.setdefault("role", "SUPERADMIN") != "SUPERADMIN":
            raise ValueError("Superusers must have the SUPERADMIN role")
        for flag in ("is_staff", "is_superuser"):
            if extra_fields.setdefault(flag, True) is not True:
                raise ValueError(f"Superusers require {flag}=True")
        return self._create_user(email, password, **extra_fields)

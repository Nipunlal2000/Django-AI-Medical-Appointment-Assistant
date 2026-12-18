from django.db import IntegrityError
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from .models import User


class ProfileSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="user.name", max_length=100)
    email = serializers.EmailField(
        source="user.email", write_only=True, max_length=254,
        validators=[UniqueValidator(queryset=User.objects.all(), lookup="iexact")],
    )

    def create(self, validated_data):
        identity = validated_data.pop("user")
        try:
            user = User.objects.create_user(
                role=self.role, profile=validated_data, **identity
            )
        except IntegrityError as exc:
            if User.objects.filter(email__iexact=identity["email"]).exists():
                raise serializers.ValidationError({"email": "Email already in use."}) from exc
            raise
        return getattr(user, self.role.lower())

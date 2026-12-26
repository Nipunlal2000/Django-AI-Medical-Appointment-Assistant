import uuid

from django.conf import settings
from django.db import models


class Conversation(models.Model):
    """The single durable checkpoint for a LangGraph conversation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    checkpoint = models.JSONField(default=dict)
    version = models.PositiveBigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)


class ConversationTurn(models.Model):
    conversation = models.ForeignKey(Conversation, related_name="turns", on_delete=models.CASCADE)
    version = models.PositiveBigIntegerField()
    request = models.CharField(max_length=64)
    reply = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["version"]
        constraints = [
            models.UniqueConstraint(fields=["conversation", "version"], name="unique_conversation_turn")
        ]


class AppointmentPreference(models.Model):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    period = models.CharField(max_length=12, choices=[
        ("morning", "Morning"), ("afternoon", "Afternoon"), ("evening", "Evening"),
    ])

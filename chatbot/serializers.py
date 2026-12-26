from django.conf import settings
from rest_framework import serializers

from ai_sidecar.guardrails.input_guard import INVALID, valid_message


class ChatTurnSerializer(serializers.Serializer):
    conversation_id = serializers.UUIDField(required=False)
    message = serializers.CharField(max_length=settings.MAX_MESSAGE_LENGTH)
    version = serializers.IntegerField(min_value=0, required=False)

    def validate_message(self, value):
        if not valid_message(self.initial_data["message"], settings.MAX_MESSAGE_LENGTH):
            raise serializers.ValidationError(INVALID)
        return value

    def validate(self, attrs):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("Only message, conversation_id and version are accepted.")
        return attrs

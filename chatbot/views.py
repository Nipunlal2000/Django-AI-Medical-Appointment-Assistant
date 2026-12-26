from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Conversation
from .serializers import ChatTurnSerializer
from .services import run_turn


class ChatView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChatTurnSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        turn = serializer.validated_data
        conversation_id = turn.get("conversation_id")
        if conversation_id:
            conversation = get_object_or_404(Conversation, pk=conversation_id, owner=request.user)
        else:
            conversation = Conversation(owner=request.user)
        return Response(run_turn(conversation, turn["message"], turn.get("version")))

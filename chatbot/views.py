from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Conversation
from .serializers import ChatTurnSerializer
from .services import commit_turn, run_turn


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


class ConfirmAppointmentView(APIView):
    """Apply an approved checkpoint directly, without calling the graph again."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChatTurnSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        turn = serializer.validated_data
        if "conversation_id" not in turn or "version" not in turn:
            return Response({"detail": "A versioned confirmation is required."}, status=400)
        conversation = get_object_or_404(Conversation, pk=turn["conversation_id"], owner=request.user)
        result = commit_turn(conversation, turn["message"], turn["version"], {"execute": True})
        if result["confirmation"] != "confirmed":
            return Response({"detail": result["reply"]}, status=409)
        return Response({"data": result})

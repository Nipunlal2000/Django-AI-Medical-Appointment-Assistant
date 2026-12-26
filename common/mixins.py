from rest_framework import generics, serializers, status
from rest_framework.response import Response


class CollectionView(generics.ListCreateAPIView):
    """Preserve the original business API envelopes across domain apps."""

    def list(self, request, *args, **kwargs):
        data = self.get_serializer(self.get_queryset(), many=True).data
        return Response({
            "status": "Success", "status_code": 200,
            "message": f"{self.plural_label} fetched successfully", "data": data,
        })

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
            return self.create_validated(serializer)
        except serializers.ValidationError as exc:
            return Response({
                "status": "Bad Request", "status_code": 400,
                "message": f"Failed to create {self.label.lower()}", "errors": exc.detail,
            }, status=status.HTTP_400_BAD_REQUEST)

    def create_validated(self, serializer):
        self.perform_create(serializer)
        return Response({
            "status": "Created", "status_code": 201,
            "message": f"{self.label} created successfully", "data": serializer.data,
        }, status=status.HTTP_201_CREATED)

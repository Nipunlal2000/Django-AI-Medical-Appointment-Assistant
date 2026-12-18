from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .views import internal_user_count

urlpatterns = [
    path("token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("api/token/refresh/", TokenRefreshView.as_view(), name="legacy_token_refresh"),
    path("internal/user-count/", internal_user_count),
]

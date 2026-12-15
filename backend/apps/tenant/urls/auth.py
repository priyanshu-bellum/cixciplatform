"""Tenant auth URLs (login, refresh, logout)."""
from django.urls import path
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import (
    TokenObtainPairView, TokenRefreshView, TokenBlacklistView,
)
from rest_framework.exceptions import AuthenticationFailed


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        from apps.tenant.maintenance import reject_login_during_maintenance
        reject_login_during_maintenance(self.user)
        if self.user and not getattr(self.user, "is_cixci_admin", False) and getattr(self.user, "company", None):
            if self.user.company.status == "suspended":
                raise AuthenticationFailed("Your company account has been suspended. Please contact CIXCI support.")
        return data


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


from apps.tenant import login_views  # noqa: E402

urlpatterns = [
    path("login/", CustomTokenObtainPairView.as_view(), name="token_obtain"),
    # Sign-in without a password (BR-TEN-005)
    path("email-code/request/", login_views.EmailCodeRequestView.as_view(), name="login_email_code_request"),
    path("email-code/verify/", login_views.EmailCodeVerifyView.as_view(), name="login_email_code_verify"),
    path("passkey/options/", login_views.PasskeyLoginOptionsView.as_view(), name="login_passkey_options"),
    path("passkey/verify/", login_views.PasskeyLoginView.as_view(), name="login_passkey_verify"),
    path("passkeys/", login_views.PasskeyListView.as_view(), name="passkey_list"),
    path("passkeys/register/options/", login_views.PasskeyRegisterOptionsView.as_view(), name="passkey_register_options"),
    path("passkeys/register/", login_views.PasskeyRegisterView.as_view(), name="passkey_register"),
    path("passkeys/<uuid:pk>/", login_views.PasskeyDetailView.as_view(), name="passkey_detail"),
    path("refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("logout/", TokenBlacklistView.as_view(), name="token_blacklist"),
]


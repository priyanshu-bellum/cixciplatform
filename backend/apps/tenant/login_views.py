"""Sign-in by email code or passkey, and passkey management (BR-TEN-005)."""
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import login_methods
from .login_models import Passkey


def _client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (forwarded.split(",")[0].strip() or request.META.get("REMOTE_ADDR")) or None


class _PublicLogin(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]


class EmailCodeRequestView(_PublicLogin):
    throttle_scope = "login_code"

    def post(self, request):
        email = (request.data.get("email") or "").strip()
        if not email:
            raise ValidationError({"email": "Enter your email address."})
        login_methods.request_email_code(email, _client_ip(request))
        # The same answer whether or not the account exists.
        return Response({"detail": "If an active account exists for that email, a sign-in code has been sent."})


class EmailCodeVerifyView(_PublicLogin):
    throttle_scope = "login_code"

    def post(self, request):
        return Response(login_methods.verify_email_code(request.data.get("email"), request.data.get("code")))


class PasskeyLoginOptionsView(_PublicLogin):
    throttle_scope = "passkey_login"

    def post(self, request):
        return Response(login_methods.authentication_options())


class PasskeyLoginView(_PublicLogin):
    throttle_scope = "passkey_login"

    def post(self, request):
        credential = request.data.get("credential")
        if not isinstance(credential, dict):
            raise ValidationError({"credential": "Supply the passkey response."})
        return Response(login_methods.login_with_passkey(request, request.data.get("state"), credential))


def _row(key):
    return {"id": str(key.pk), "name": key.name, "created_at": key.created_at, "last_used_at": key.last_used_at}


class PasskeyListView(APIView):
    """Your passkeys; a CIXCI admin may list another user's with ?user=<id>."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_id = request.query_params.get("user")
        if user_id and str(user_id) != str(request.user.pk):
            if not request.user.is_cixci_admin:
                raise PermissionDenied("Only a CIXCI admin can see another user's passkeys.")
            keys = Passkey.objects.filter(user_id=user_id)
        else:
            keys = Passkey.objects.filter(user=request.user)
        return Response([_row(key) for key in keys])


class PasskeyRegisterOptionsView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        return Response(login_methods.registration_options(request.user))


class PasskeyRegisterView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        credential = request.data.get("credential")
        if not isinstance(credential, dict):
            raise ValidationError({"credential": "Supply the passkey response."})
        key = login_methods.register_passkey(request.user, request, request.data.get("state"), credential, request.data.get("name"))
        return Response(_row(key), status=status.HTTP_201_CREATED)


class PasskeyDetailView(APIView):
    """Remove a passkey: your own, or any user's for a CIXCI admin (a lost device)."""
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        key = Passkey.objects.select_related("user").filter(pk=pk).first()
        if not key or (key.user_id != request.user.pk and not request.user.is_cixci_admin):
            return Response({"error": "Passkey not found."}, status=status.HTTP_404_NOT_FOUND)
        login_methods.remove_passkey(request.user, key)
        return Response(status=status.HTTP_204_NO_CONTENT)

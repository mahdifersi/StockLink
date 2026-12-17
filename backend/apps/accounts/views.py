from django.contrib.auth import login, logout, update_session_auth_hash
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import services
from apps.accounts.serializers import (
    ActiveOrgSerializer,
    EmailSerializer,
    LoginSerializer,
    OtpCodeSerializer,
    PasswordResetConfirmSerializer,
    ProfileUpdateSerializer,
    RegisterSerializer,
    TokenSerializer,
    TutorialSerializer,
    me_payload,
)
from apps.common.context import SESSION_KEY
from apps.common.errors import BusinessError
from apps.organizations.models import Membership

GENERIC = OpenApiResponse(description="Contexte utilisateur (voir GET /me)")


class CsrfView(APIView):
    permission_classes = [AllowAny]

    @method_decorator(ensure_csrf_cookie)
    @extend_schema(responses={200: OpenApiResponse(description="Pose le cookie csrftoken")})
    def get(self, request):
        return Response({"ok": True})


class RegisterView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=RegisterSerializer, responses={201: GENERIC})
    def post(self, request):
        s = RegisterSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user, org = services.register(**s.validated_data)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        request.session[SESSION_KEY] = str(org.id)
        return Response(me_payload(request), status=201)


class LoginView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=LoginSerializer, responses={200: GENERIC})
    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = services.login_user(request, s.validated_data["email"], s.validated_data["password"])
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")  # rotates session key
        request.session.pop(services.OTP_SESSION_KEY, None)  # the second factor is asked again at each login
        return Response(me_payload(request))


class TutorialView(APIView):
    """Guided tour of the application: remember that it was completed or skipped (per profile)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=TutorialSerializer, responses={200: GENERIC})
    def post(self, request):
        s = TutorialSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        request.user = services.mark_tutorial(
            request.user, s.validated_data["key"], s.validated_data["outcome"], s.validated_data["seen"]
        )
        return Response(me_payload(request))


class OtpSetupView(APIView):
    """Platform administrators: get the TOTP secret to register in an authenticator app."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={200: GENERIC})
    def post(self, request):
        return Response(services.otp_setup(request.user))


class OtpVerifyView(APIView):
    """Platform administrators: confirm a TOTP code (first code confirms the enrolment)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=OtpCodeSerializer, responses={200: GENERIC})
    def post(self, request):
        s = OtpCodeSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.otp_verify(request, s.validated_data["code"])
        return Response(me_payload(request))


class LogoutView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        logout(request)
        return Response(status=204)


class MeView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={200: GENERIC})
    def get(self, request):
        return Response(me_payload(request))

    @extend_schema(request=ProfileUpdateSerializer, responses={200: GENERIC})
    def patch(self, request):
        if not request.user.is_authenticated:
            raise BusinessError("NOT_AUTHENTICATED", "Veuillez vous connecter.", http_status=401)
        s = ProfileUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        for k, v in s.validated_data.items():
            setattr(request.user, k, v)
        request.user.save()
        return Response(me_payload(request))


class ActiveOrganizationView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=ActiveOrgSerializer, responses={200: GENERIC})
    def post(self, request):
        s = ActiveOrgSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        org_id = s.validated_data["organization_id"]
        ok = Membership.objects.filter(
            user=request.user, organization_id=org_id, status=Membership.Status.ACTIVE
        ).exists()
        if not ok:
            raise BusinessError("NOT_FOUND", "Entreprise introuvable.", http_status=404)
        request.session[SESSION_KEY] = str(org_id)
        request._org_ctx = None
        if hasattr(request, "_request"):
            request._request._org_ctx = None
        return Response(me_payload(request))


class VerifyEmailView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=TokenSerializer, responses={200: OpenApiResponse(description="Email vérifié")})
    def post(self, request):
        s = TokenSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.verify_email(s.validated_data["token"])
        return Response({"verified": True})


class ResendVerificationView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={202: None})
    def post(self, request):
        if not request.user.email_verified_at:
            with transaction.atomic():
                services.send_verification(request.user)
        return Response(status=202)


class PasswordResetView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=EmailSerializer, responses={202: None})
    def post(self, request):
        s = EmailSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.request_password_reset(s.validated_data["email"])
        return Response({"message": "Si un compte existe pour cet email, un lien a été envoyé."}, status=202)


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=PasswordResetConfirmSerializer, responses={200: None})
    def post(self, request):
        s = PasswordResetConfirmSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.confirm_password_reset(s.validated_data["token"], s.validated_data["password"])
        return Response({"reset": True})


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=PasswordResetConfirmSerializer, responses={200: None})
    def post(self, request):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError

        current = request.data.get("current_password", "")
        new = request.data.get("new_password", "")
        if not request.user.check_password(current):
            raise BusinessError("INVALID_CREDENTIALS", "Mot de passe actuel incorrect.", http_status=400)
        try:
            validate_password(new, request.user)
        except ValidationError as exc:
            raise BusinessError(
                "WEAK_PASSWORD", "Mot de passe trop faible.", {"fields": {"new_password": exc.messages}}, 400
            )
        request.user.set_password(new)
        request.user.save()
        update_session_auth_hash(request, request.user)
        return Response({"changed": True})

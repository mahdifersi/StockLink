from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import LoginAttempt, OneTimeToken, User
from apps.common.errors import BusinessError, invalid
from apps.messaging.models import enqueue
from apps.organizations.models import Membership, Organization

CFG = settings.STOCKLINK


def client_ip(request):
    return (
        request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
        or request.META.get("REMOTE_ADDR", "")
    )[:64]


def check_login_rate(email, ip):
    since = timezone.now() - timedelta(minutes=CFG["LOGIN_LOCK_MINUTES"])
    failures = LoginAttempt.objects.filter(email=email, succeeded=False, created_at__gte=since).count()
    if failures >= CFG["LOGIN_MAX_FAILURES"]:
        raise BusinessError(
            "TOO_MANY_ATTEMPTS", "Trop de tentatives. Réessayez dans quelques minutes.", http_status=429
        )


def login_user(request, email, password):
    email = (email or "").strip().lower()
    ip = client_ip(request)
    check_login_rate(email, ip)
    user = authenticate(request, username=email, password=password)
    LoginAttempt.objects.create(email=email, ip=ip, succeeded=user is not None)
    if user is None:
        raise BusinessError("INVALID_CREDENTIALS", "Email ou mot de passe incorrect.", http_status=400)
    return user


def send_verification(user):
    raw = OneTimeToken.issue(user, OneTimeToken.Purpose.VERIFY_EMAIL, CFG["EMAIL_TOKEN_TTL_HOURS"])
    enqueue(
        "VERIFY_EMAIL",
        f"verify_email:{user.id}:{timezone.now().timestamp()}",
        user_id=user.id,
        link=f"{settings.FRONTEND_URL}/verify-email?token={raw}",
        sensitive=True,
    )


@transaction.atomic
def register(*, email, password, first_name, last_name, kind, language="fr"):
    email = email.strip().lower()
    if User.objects.filter(email=email).exists():
        raise invalid(
            "EMAIL_TAKEN", "Un compte existe déjà avec cet email.", {"fields": {"email": ["EMAIL_TAKEN"]}}
        )
    if kind not in Organization.Kind.values:
        raise invalid("INVALID_KIND", "Profil invalide.")
    # Public registration never grants platform roles.
    user = User.objects.create_user(
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        preferred_language=language if language in ("fr", "ar") else "fr",
        is_staff=False,
        is_platform_admin=False,
    )
    org = Organization.objects.create(kind=kind, status=Organization.Status.DRAFT)
    Membership.objects.create(user=user, organization=org, role=Membership.Role.OWNER)
    send_verification(user)
    return user, org


@transaction.atomic
def verify_email(raw_token):
    user = OneTimeToken.consume(raw_token, OneTimeToken.Purpose.VERIFY_EMAIL)
    if user is None:
        raise invalid("TOKEN_INVALID", "Lien invalide ou expiré. Demandez un nouveau lien.")
    if not user.email_verified_at:
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified_at"])
    return user


@transaction.atomic
def request_password_reset(email):
    """Always neutral: the response never reveals whether the account exists."""
    user = User.objects.filter(email=(email or "").strip().lower(), is_active=True).first()
    if not user:
        return
    raw = OneTimeToken.issue(user, OneTimeToken.Purpose.RESET_PASSWORD, CFG["RESET_TOKEN_TTL_HOURS"])
    enqueue(
        "RESET_PASSWORD",
        f"reset:{user.id}:{timezone.now().timestamp()}",
        user_id=user.id,
        link=f"{settings.FRONTEND_URL}/reset-password?token={raw}",
        sensitive=True,
    )


@transaction.atomic
def confirm_password_reset(raw_token, password):
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError

    user = OneTimeToken.consume(raw_token, OneTimeToken.Purpose.RESET_PASSWORD)
    if user is None:
        raise invalid("TOKEN_INVALID", "Lien invalide ou expiré. Demandez un nouveau lien.")
    try:
        validate_password(password, user)
    except ValidationError as exc:
        transaction.set_rollback(True)
        raise invalid("WEAK_PASSWORD", "Mot de passe trop faible.", {"fields": {"password": exc.messages}})
    user.set_password(password)
    user.save(update_fields=["password"])
    # Invalidate other sessions by rotating the hash (Django session auth hash) — done by set_password.
    return user


# --- Second factor for platform administrators (TOTP) -------------------------------------------

OTP_SESSION_KEY = "otp_verified_user"


def otp_required(user):
    # Read at call time (not the module-level CFG snapshot) so per-environment overrides always apply.
    return bool(
        user.is_authenticated and user.is_platform_admin and settings.STOCKLINK.get("ADMIN_2FA_REQUIRED")
    )


def otp_verified(request):
    return request.session.get(OTP_SESSION_KEY) == request.user.pk


def otp_state(request):
    user = request.user
    return {
        "required": otp_required(user),
        "enrolled": bool(user.totp_confirmed_at),
        "verified": otp_verified(request),
    }


@transaction.atomic
def otp_setup(user):
    """Returns the pending secret (created once). Refused once enrolment is confirmed."""
    from apps.accounts import totp

    user = User.objects.select_for_update().get(pk=user.pk)
    if not user.is_platform_admin:
        raise BusinessError("FORBIDDEN", "Action non autorisée.", http_status=403)
    if user.totp_confirmed_at:
        raise BusinessError(
            "OTP_ALREADY_ENROLLED",
            "Le second facteur est déjà configuré. En cas de perte, demandez sa réinitialisation.",
            http_status=409,
        )
    if not user.totp_secret:
        user.totp_secret = totp.generate_secret()
        user.save(update_fields=["totp_secret"])
    return {"secret": user.totp_secret, "otpauth_uri": totp.provisioning_uri(user.totp_secret, user.email)}


def otp_verify(request, code):
    """Checks a TOTP code (confirming the enrolment on first success) and marks the session verified."""
    from apps.accounts import totp
    from apps.audit.models import audit

    key = f"otp:{request.user.email}"
    ip = client_ip(request)
    check_login_rate(key, ip)
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=request.user.pk)
        if not user.is_platform_admin or not user.totp_secret:
            raise BusinessError("OTP_NOT_SETUP", "Configurez d'abord le second facteur.", http_status=409)
        step = totp.match_step(user.totp_secret, code, last_used_step=user.totp_last_step)
        if step is not None:
            first = user.totp_confirmed_at is None
            user.totp_last_step = step
            if first:
                user.totp_confirmed_at = timezone.now()
            user.save(update_fields=["totp_last_step", "totp_confirmed_at"])
            if first:
                audit(user, "admin.otp_enrolled", user)
    # Recorded outside the transaction: a failed attempt must count even though the request fails.
    LoginAttempt.objects.create(email=key, ip=ip, succeeded=step is not None)
    if step is None:
        raise BusinessError("OTP_INVALID", "Code incorrect ou expiré.", http_status=400)
    request.session[OTP_SESSION_KEY] = user.pk
    request.session.cycle_key()


@transaction.atomic
def otp_reset(user, actor_label="cli"):
    """Lost device: clears the second factor (audited). Next login requires a new enrolment."""
    from apps.audit.models import audit

    user = User.objects.select_for_update().get(pk=user.pk)
    user.totp_secret = ""
    user.totp_confirmed_at = None
    user.totp_last_step = None
    user.save(update_fields=["totp_secret", "totp_confirmed_at", "totp_last_step"])
    audit(None, "admin.otp_reset", user, by=actor_label)


@transaction.atomic
def mark_tutorial(user, key, outcome, seen=True):
    """Records that a guided tour was completed or skipped (idempotent), or re-enables it."""
    user = User.objects.select_for_update().get(pk=user.pk)
    current = [k for k in (user.tutorials_seen or []) if k != key]
    user.tutorials_seen = sorted(current + [key]) if seen else sorted(current)
    user.save(update_fields=["tutorials_seen"])
    return user

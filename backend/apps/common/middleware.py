import logging
import time
import uuid

access_log = logging.getLogger("stocklink.request")


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get("X-Request-Id", "")
        request.request_id = incoming[:64] if incoming.replace("-", "").replace("_", "").isalnum() else ""
        if not request.request_id:
            request.request_id = "req_" + uuid.uuid4().hex[:16]
        started = time.monotonic()
        response = self.get_response(request)
        response["X-Request-Id"] = request.request_id
        if request.path.startswith("/api/") and not request.path.startswith("/api/v1/health/"):
            user = getattr(request, "user", None)
            access_log.info(
                "%s %s %s",
                request.method,
                request.path,
                response.status_code,
                extra={
                    "request_id": request.request_id,
                    "method": request.method,
                    "path": request.path,  # no query string: may contain search terms or tokens
                    "status": response.status_code,
                    "duration_ms": round((time.monotonic() - started) * 1000, 1),
                    "user_id": getattr(user, "pk", None) if getattr(user, "is_authenticated", False) else None,
                    "org_id": request.session.get("active_org_id") if hasattr(request, "session") else None,
                },
            )
        return response


class SecurityHeadersMiddleware:
    """Content Security Policy and related headers for API and served SPA."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        response.setdefault("Referrer-Policy", "same-origin")
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.path.startswith("/api/"):
            response.setdefault("Cache-Control", "no-store")  # private data: never cached by proxies or browsers
        return response


class AdminSecondFactorMiddleware:
    """Platform administrators without a confirmed second factor (when required) only reach the routes
    needed to log in and confirm it. Covers every admin capability, including checks made in services."""

    ALLOWED_PREFIXES = (
        "/api/v1/auth/",
        "/api/v1/me",
        "/api/v1/health/",
        "/api/v1/reference/",
        "/api/v1/plans",
        "/api/v1/schema",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            request.path.startswith("/api/")
            and not request.path.startswith(self.ALLOWED_PREFIXES)
            and user is not None
            and user.is_authenticated
            and user.is_platform_admin
        ):
            from django.http import JsonResponse

            from apps.accounts.services import otp_required, otp_verified

            if otp_required(user) and not otp_verified(request):
                return JsonResponse(
                    {
                        "code": "OTP_REQUIRED",
                        "message": "Confirmez votre code de second facteur pour accéder à l'administration.",
                        "details": {},
                        "request_id": getattr(request, "request_id", ""),
                    },
                    status=403,
                )
        return self.get_response(request)

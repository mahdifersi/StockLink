from rest_framework.authentication import SessionAuthentication

SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")


class CsrfEnforcedSessionAuthentication(SessionAuthentication):
    """Session auth enforcing CSRF on every unsafe request, including anonymous ones
    (login, registration, password reset) — DRF only checks authenticated sessions by default."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None and request.method not in SAFE_METHODS:
            self.enforce_csrf(request)
        return result


try:
    from drf_spectacular.extensions import OpenApiAuthenticationExtension

    class SessionCookieScheme(OpenApiAuthenticationExtension):
        target_class = "apps.common.auth.CsrfEnforcedSessionAuthentication"
        name = "sessionCookie"

        def get_security_definition(self, auto_schema):
            return {"type": "apiKey", "in": "cookie", "name": "sessionid",
                    "description": "Session Django HttpOnly. Mutations : en-têtes X-CSRFToken et X-Organization-Id."}
except ImportError:  # pragma: no cover
    pass

"""Uniform error envelope: {code, message, details, request_id}.

400 invalid input, 401 unauthenticated, 403 forbidden, 404 out of scope, 409 version/business conflict.
"""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


class BusinessError(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "CONFLICT"

    def __init__(self, code, message, details=None, http_status=None):
        self.code = code
        self.message = message
        self.details = details or {}
        if http_status:
            self.status_code = http_status
        super().__init__(detail=message, code=code)


def invalid(code, message, details=None):
    return BusinessError(code, message, details, http_status=400)


def forbidden(message="Action non autorisée.", code="FORBIDDEN", details=None):
    return BusinessError(code, message, details, http_status=403)


def not_found(message="Ressource introuvable."):
    return BusinessError("NOT_FOUND", message, http_status=404)


def conflict(code, message, details=None):
    return BusinessError(code, message, details, http_status=409)


def _request_id(context):
    request = context.get("request")
    return getattr(request, "request_id", None) or getattr(
        getattr(request, "_request", None), "request_id", None
    )


def exception_handler(exc, context):
    rid = _request_id(context)
    if isinstance(exc, BusinessError):
        return Response(
            {"code": exc.code, "message": exc.message, "details": exc.details, "request_id": rid},
            status=exc.status_code,
        )
    if isinstance(exc, DjangoValidationError):
        # Model/field validation reaching the view, e.g. a malformed UUID in a query parameter: input error, not 500.
        fields = exc.message_dict if hasattr(exc, "error_dict") else {"non_field_errors": exc.messages}
        return Response(
            {
                "code": "VALIDATION_ERROR",
                "message": "Certaines valeurs sont invalides.",
                "details": {"fields": fields},
                "request_id": rid,
            },
            status=400,
        )
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, exceptions.ValidationError):
        body = {
            "code": "VALIDATION_ERROR",
            "message": "Certaines valeurs sont invalides.",
            "details": {"fields": response.data},
            "request_id": rid,
        }
    else:
        mapping = {
            401: ("NOT_AUTHENTICATED", "Veuillez vous connecter."),
            403: ("FORBIDDEN", "Action non autorisée."),
            404: ("NOT_FOUND", "Ressource introuvable."),
            405: ("METHOD_NOT_ALLOWED", "Méthode non autorisée."),
            429: ("THROTTLED", "Trop de tentatives. Réessayez plus tard."),
        }
        code, message = mapping.get(response.status_code, ("ERROR", "Erreur."))
        if isinstance(exc, exceptions.NotAuthenticated | exceptions.AuthenticationFailed):
            response.status_code = 401
            code, message = mapping[401]
        if response.status_code == 403 and "CSRF" in str(getattr(exc, "detail", "")):
            code, message = "CSRF_FAILED", "Jeton CSRF invalide. Rechargez la page."
        body = {"code": code, "message": message, "details": {}, "request_id": rid}
    response.data = body
    return response

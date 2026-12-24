"""One error shape for every failure: {"error": {"code", "message", "details"}}."""

from typing import Any

from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"


class UploadRejected(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "validation_failed"

    def __init__(self, message: str, details: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.details = details


def handle(exc: Exception, context: dict[str, Any]) -> Response | None:
    response = exception_handler(exc, context)
    if response is None:
        return None
    details: list[dict[str, Any]] = getattr(exc, "details", [])
    if isinstance(exc, UploadRejected):
        code, message = "VALIDATION_FAILED", str(exc.detail)
    elif isinstance(exc, ValidationError):
        code, message = "VALIDATION_FAILED", "Some fields are not valid."
        if isinstance(exc.detail, dict):
            details = [
                {"field": field, "reason": " ".join(str(r) for r in reasons)}
                for field, reasons in exc.detail.items()
            ]
        else:
            message = " ".join(str(r) for r in exc.detail)
    else:
        message = str(response.data.get("detail", "Request failed."))
        codes = exc.get_codes() if isinstance(exc, APIException) else "not_found"
        code = str(codes if isinstance(codes, str) else "error").upper()
    response.data = {"error": {"code": code, "message": message, "details": details}}
    return response

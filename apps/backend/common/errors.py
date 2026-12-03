import logging

from django.core.exceptions import RequestDataTooBig
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import JsonResponse
from rest_framework import exceptions, serializers
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger("cp_time.api")


class Conflict(exceptions.APIException):
    status_code = 409
    default_detail = "Данные изменились. Обновите страницу и повторите действие."
    default_code = "revision_conflict"


class PreconditionRequired(exceptions.APIException):
    status_code = 428
    default_detail = "Укажите ожидаемую ревизию объекта."
    default_code = "revision_required"


class RequestTooLarge(exceptions.APIException):
    status_code = 413
    default_detail = "Превышен допустимый размер запроса."
    default_code = "request_too_large"


class ErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    fields = serializers.JSONField()
    correlation_id = serializers.UUIDField(allow_null=True)


def error_body(request, code, message, fields=None):
    return {
        "code": code,
        "message": message,
        "fields": fields or {},
        "correlation_id": getattr(request, "correlation_id", None),
    }


def exception_handler(exc, context):
    request = context.get("request")
    if isinstance(exc, RequestDataTooBig):
        exc = RequestTooLarge()
    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(
            exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        )
    response = drf_exception_handler(exc, context)
    if response is None:
        # Exception values can contain DB values or credentials; log only safe metadata.
        logger.error(
            "Unhandled API error",
            extra={
                "correlation_id": getattr(request, "correlation_id", None),
                "error_type": type(exc).__name__,
            },
        )
        return Response(
            error_body(request, "server_error", "Внутренняя ошибка сервера."), status=500
        )
    code = getattr(exc, "default_code", "request_error")
    detail = getattr(exc, "detail", None)
    if isinstance(detail, exceptions.ErrorDetail):
        code = detail.code
    if isinstance(exc, exceptions.PermissionDenied) and str(detail).startswith("CSRF Failed:"):
        code = "csrf_failed"
    messages = {
        400: "Проверьте введённые данные.",
        403: "Недостаточно прав для этого действия.",
        404: "Объект не найден.",
        405: "Метод запроса не поддерживается.",
        415: "Используйте формат application/json.",
        429: "Слишком много попыток входа. Попробуйте позже.",
    }
    message = (
        str(detail)
        if isinstance(exc, (Conflict, PreconditionRequired, RequestTooLarge))
        else messages.get(response.status_code, "Не удалось выполнить запрос.")
    )
    if code == "not_authenticated":
        message = "Войдите в систему."
    elif code == "invalid_credentials":
        message = "Неверный логин или пароль."
    elif code == "csrf_failed":
        message = "Проверка безопасности не пройдена. Обновите страницу."
    fields = response.data if isinstance(exc, exceptions.ValidationError) else {}
    response.data = error_body(request, code, message, fields)
    return response


def csrf_failure(request, reason=""):
    return JsonResponse(
        error_body(request, "csrf_failed", "Обновите страницу и повторите запрос."), status=403
    )


def not_found(request, exception=None):
    return JsonResponse(error_body(request, "not_found", "Страница не найдена."), status=404)


def server_error(request):
    return JsonResponse(
        error_body(request, "server_error", "Внутренняя ошибка сервера."), status=500
    )

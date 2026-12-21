"""
Єдиний формат обробки помилок за стандартом RFC 7807 Problem Details (Етап 2 і Етап 7).
При DEBUG=False внутрішні деталі помилок сервера не розкриваються клієнту.
"""
from django.conf import settings
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import exception_handler


def problem_response(
    *,
    status_code: int,
    title: str,
    detail: str,
    instance: str = "",
    error_type: str = "about:blank",
    errors: dict | None = None,
) -> Response:
    body = {
        "type": error_type,
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": instance,
    }
    if errors:
        body["errors"] = errors
    return Response(body, status=status_code, content_type="application/problem+json")


def problem_details_exception_handler(exc, context):
    request = context.get("request")
    instance = request.path if request else ""

    response = exception_handler(exc, context)
    if response is not None:
        code = response.status_code
        if isinstance(exc, (NotAuthenticated, AuthenticationFailed)):
            code = status.HTTP_401_UNAUTHORIZED
            title = "Потрібна автентифікація"
        elif isinstance(exc, PermissionDenied):
            code = status.HTTP_403_FORBIDDEN
            title = "Доступ заборонено"
        elif code == status.HTTP_400_BAD_REQUEST:
            title = "Помилка валідації вхідних даних"
        elif code == status.HTTP_404_NOT_FOUND:
            title = "Ресурс не знайдено"
        else:
            title = "Помилка обробки запиту"

        detail = (
            str(response.data.get("detail"))
            if isinstance(response.data, dict) and "detail" in response.data
            else title
        )
        errors = response.data if isinstance(response.data, dict) and "detail" not in response.data else None
        return problem_response(
            status_code=code,
            title=title,
            detail=detail,
            instance=instance,
            error_type=f"https://httpstatuses.com/{code}",
            errors=errors,
        )

    # Непередбачена серверна помилка (500): не розкриваємо stack trace у проді (Етап 7)
    detail = str(exc) if settings.DEBUG else "Внутрішня помилка сервера. Зверніться до адміністратора."
    return problem_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        title="Внутрішня помилка сервера",
        detail=detail,
        instance=instance,
        error_type="https://httpstatuses.com/500",
    )

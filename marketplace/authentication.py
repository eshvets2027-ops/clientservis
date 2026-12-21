"""Проміжне автентифікаційне забезпечення DRF для перевірки JWT (Етап 5)."""
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from marketplace.services import AuthError, AuthService


class JWTAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header:
            return None

        parts = auth_header.split()
        if len(parts) != 2 or parts[0] != self.keyword:
            raise AuthenticationFailed("Некоректний заголовок Authorization. Очікується Bearer <token>.")

        token = parts[1]
        try:
            user = AuthService.decode_access_token(token)
        except AuthError as exc:
            raise AuthenticationFailed(exc.detail) from exc

        return (user, token)

    def authenticate_header(self, request) -> str:
        return self.keyword

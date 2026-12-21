"""
REST API контролери (Етапи 1–7).
Уся бізнес-логіка делегована сервісам та репозиторіям.
"""
from pathlib import Path

from django.conf import settings
from django.core.paginator import Paginator
from django.db import connection
from django.http import FileResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from marketplace.exceptions import problem_response
from marketplace.models import BackgroundJob, ListingStatus, UserRole
from marketplace.permissions import IsAdminRole, IsAuthenticatedJWT, IsSellerOrAdmin
from marketplace.repositories import (
    CategoryRepository,
    ListingRepository,
    MessageRepository,
    UserRepository,
)
from marketplace.serializers import (
    BackgroundJobSerializer,
    CategorySerializer,
    FavoriteCreateSerializer,
    FavoriteSerializer,
    ListingModerateSerializer,
    ListingDeleteSerializer,
    ListingReadSerializer,
    ListingWriteSerializer,
    LoginSerializer,
    MessageCreateSerializer,
    MessageReadSerializer,
    RefreshSerializer,
    RegisterSerializer,
    UserPublicSerializer,
)
from marketplace.services import (
    AuthError,
    AuthService,
    DomainError,
    FileStorageService,
    FileValidationError,
    ListingService,
)


class HealthCheckView(APIView):
    """Службовий endpoint перевірки стану сервісу та БД (Етап 1)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(summary="Перевірка стану застосунку", tags=["System"])
    def get(self, request):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return Response({"status": "ok", "database": "connected", "service": "marketplace-api"})


# ---------------- Етап 5 і 7: Автентифікація JWT та OAuth 2.0 ----------------


class RegisterView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(request=RegisterSerializer, summary="Реєстрація користувача", tags=["Auth"])
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = AuthService.register(**serializer.validated_data)
        except AuthError as exc:
            return problem_response(
                status_code=exc.status_code,
                title="Помилка реєстрації",
                detail=exc.detail,
                instance=request.path,
            )
        return Response(
            {
                "user": UserPublicSerializer(result["user"]).data,
                "access_token": result["access_token"],
                "refresh_token": result["refresh_token"],
                "token_type": result["token_type"],
                "expires_in": result["expires_in"],
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(request=LoginSerializer, summary="Вхід та отримання JWT-пари", tags=["Auth"])
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = AuthService.login(**serializer.validated_data)
        except AuthError as exc:
            return problem_response(
                status_code=exc.status_code,
                title="Помилка входу",
                detail=exc.detail,
                instance=request.path,
            )
        return Response(
            {
                "user": UserPublicSerializer(result["user"]).data,
                "access_token": result["access_token"],
                "refresh_token": result["refresh_token"],
                "token_type": result["token_type"],
                "expires_in": result["expires_in"],
            }
        )


class RefreshTokenView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(request=RefreshSerializer, summary="Оновлення access-токена", tags=["Auth"])
    def post(self, request):
        serializer = RefreshSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = AuthService.refresh(serializer.validated_data["refresh_token"])
        except AuthError as exc:
            return problem_response(
                status_code=exc.status_code,
                title="Помилка оновлення токена",
                detail=exc.detail,
                instance=request.path,
            )
        return Response(
            {
                "user": UserPublicSerializer(result["user"]).data,
                "access_token": result["access_token"],
                "refresh_token": result["refresh_token"],
                "token_type": result["token_type"],
                "expires_in": result["expires_in"],
            }
        )


class LogoutView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=RefreshSerializer, summary="Вихід та відкликання refresh-токена", tags=["Auth"])
    def post(self, request):
        serializer = RefreshSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        AuthService.logout(serializer.validated_data["refresh_token"])
        return Response({"detail": "Сеанс завершено, refresh-токен відкликано."})


class MeView(APIView):
    permission_classes = [IsAuthenticatedJWT]

    @extend_schema(summary="Профіль поточного користувача", tags=["Auth"])
    def get(self, request):
        return Response(UserPublicSerializer(request.user).data)


class GoogleOAuthLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(summary="Ініціація входу через Google OAuth 2.0", tags=["OAuth"])
    def get(self, request):
        auth_url, state = AuthService.build_google_oauth_url()
        return Response({"authorization_url": auth_url, "state": state})


class GoogleOAuthCallbackView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(summary="Callback OAuth 2.0 Authorization Code Flow", tags=["OAuth"])
    def get(self, request):
        code = request.query_params.get("code", "")
        state = request.query_params.get("state", "")
        if not code or not state:
            return problem_response(
                status_code=400,
                title="Некоректний OAuth callback",
                detail="Параметри code та state є обов'язковими.",
                instance=request.path,
            )
        try:
            result = AuthService.exchange_google_code(code=code, state=state)
        except AuthError as exc:
            return problem_response(
                status_code=exc.status_code,
                title="Помилка OAuth автентифікації",
                detail=exc.detail,
                instance=request.path,
            )
        return Response(
            {
                "user": UserPublicSerializer(result["user"]).data,
                "access_token": result["access_token"],
                "refresh_token": result["refresh_token"],
                "token_type": result["token_type"],
            }
        )


# ---------------- Етап 2 і 6: Категорії ----------------


class CategoryListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticatedJWT(), IsAdminRole()]
        return [AllowAny()]

    @extend_schema(summary="Список категорій з кількістю активних оголошень", tags=["Categories"])
    def get(self, request):
        categories = CategoryRepository.list_all()
        return Response(CategorySerializer(categories, many=True).data)

    @extend_schema(request=CategorySerializer, summary="Створення категорії (лише admin)", tags=["Categories"])
    def post(self, request):
        serializer = CategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category = CategoryRepository.create(**serializer.validated_data)
        return Response(CategorySerializer(category).data, status=status.HTTP_201_CREATED)


class CategoryDetailView(APIView):
    def get_permissions(self):
        if self.request.method in ("PUT", "PATCH", "DELETE"):
            return [IsAuthenticatedJWT(), IsAdminRole()]
        return [AllowAny()]

    @extend_schema(summary="Деталі категорії", tags=["Categories"])
    def get(self, request, category_id: int):
        category = CategoryRepository.get_by_id(category_id)
        if not category:
            return problem_response(
                status_code=404,
                title="Категорію не знайдено",
                detail=f"Категорію з id={category_id} не знайдено.",
                instance=request.path,
            )
        return Response(CategorySerializer(category).data)

    @extend_schema(request=CategorySerializer, summary="Оновлення категорії (лише admin)", tags=["Categories"])
    def put(self, request, category_id: int):
        category = CategoryRepository.get_by_id(category_id)
        if not category:
            return problem_response(
                status_code=404,
                title="Категорію не знайдено",
                detail=f"Категорію з id={category_id} не знайдено.",
                instance=request.path,
            )
        serializer = CategorySerializer(category, data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = CategoryRepository.update(category, **serializer.validated_data)
        return Response(CategorySerializer(updated).data)

    @extend_schema(summary="Видалення категорії (лише admin)", tags=["Categories"])
    def delete(self, request, category_id: int):
        category = CategoryRepository.get_by_id(category_id)
        if not category:
            return problem_response(
                status_code=404,
                title="Категорію не знайдено",
                detail=f"Категорію з id={category_id} не знайдено.",
                instance=request.path,
            )
        CategoryRepository.delete(category)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------- Етап 2, 3, 4, 6: Оголошення (CRUD, фільтрація, фото) ----------------


class ListingListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticatedJWT(), IsSellerOrAdmin()]
        return [AllowAny()]

    @extend_schema(
        summary="Пошук, фільтрація, сортування та пагінація оголошень",
        parameters=[
            OpenApiParameter("category", str, description="Slug категорії"),
            OpenApiParameter("q", str, description="Пошук за назвою або описом"),
            OpenApiParameter("city", str, description="Фільтр за містом"),
            OpenApiParameter("min_price", float, description="Мінімальна ціна"),
            OpenApiParameter("max_price", float, description="Максимальна ціна"),
            OpenApiParameter("sort", str, description="price | -price | created_at | -created_at"),
            OpenApiParameter("page", int, description="Номер сторінки"),
            OpenApiParameter("page_size", int, description="Кількість на сторінці (1–100)"),
            OpenApiParameter("mine", bool, description="Повернути лише оголошення поточного користувача"),
        ],
        tags=["Listings"],
    )
    def get(self, request):
        try:
            page = int(request.query_params.get("page", 1))
            page_size = int(request.query_params.get("page_size", 12))
            if page < 1 or page_size < 1 or page_size > 100:
                raise ValueError("Некоректні параметри пагінації")
        except ValueError:
            return problem_response(
                status_code=400,
                title="Невалідні параметри пагінації",
                detail="Параметр page має бути >= 1, а page_size — у межах від 1 до 100.",
                instance=request.path,
            )

        min_price = request.query_params.get("min_price")
        max_price = request.query_params.get("max_price")
        try:
            min_price_val = float(min_price) if min_price is not None and min_price != "" else None
            max_price_val = float(max_price) if max_price is not None and max_price != "" else None
        except ValueError:
            return problem_response(
                status_code=400,
                title="Невалідний діапазон цін",
                detail="Параметри min_price та max_price повинні бути числами.",
                instance=request.path,
            )

        status_filter = request.query_params.get("status")
        # Неавтентифіковані та покупці бачать за замовчуванням лише активні оголошення
        if not status_filter:
            if not (request.user and getattr(request.user, "is_authenticated", False) and request.user.role == UserRole.ADMIN):
                status_filter = ListingStatus.ACTIVE
        elif status_filter == "all":
            if not (request.user and getattr(request.user, "is_authenticated", False)):
                status_filter = ListingStatus.ACTIVE
            else:
                status_filter = None

        qs = ListingRepository.list_filtered(
            category_slug=request.query_params.get("category") or None,
            search_query=request.query_params.get("q") or None,
            min_price=min_price_val,
            max_price=max_price_val,
            city=request.query_params.get("city") or None,
            status=status_filter,
            sort_by=request.query_params.get("sort", "-created_at"),
        )
        if request.query_params.get("mine") == "1":
            if not (request.user and getattr(request.user, "is_authenticated", False)):
                return problem_response(
                    status_code=401,
                    title="Потрібна автентифікація",
                    detail="Для перегляду власних товарів увійдіть у систему.",
                    instance=request.path,
                )
            qs = qs.filter(seller=request.user)
        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page)
        return Response(
            {
                "count": paginator.count,
                "page": page_obj.number,
                "page_size": page_size,
                "total_pages": paginator.num_pages,
                "results": ListingReadSerializer(page_obj.object_list, many=True).data,
            }
        )

    @extend_schema(request=ListingWriteSerializer, summary="Створення оголошення (seller/admin)", tags=["Listings"])
    def post(self, request):
        serializer = ListingWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            listing, job_id = ListingService.create_listing(
                seller=request.user,
                **serializer.validated_data,
                run_inline=bool(getattr(settings, "TESTING", False)),
            )
        except DomainError as exc:
            return problem_response(
                status_code=exc.status_code,
                title="Помилка створення оголошення",
                detail=exc.detail,
                instance=request.path,
            )
        return Response(
            {
                "listing": ListingReadSerializer(listing).data,
                "moderation_job_id": job_id,
            },
            status=status.HTTP_201_CREATED,
        )


class ListingDetailView(APIView):
    def get_permissions(self):
        if self.request.method == "DELETE":
            return [IsAuthenticatedJWT()]
        if self.request.method in ("PUT", "PATCH"):
            return [IsAuthenticatedJWT(), IsSellerOrAdmin()]
        return [AllowAny()]

    @extend_schema(summary="Детальна інформація про оголошення", tags=["Listings"])
    def get(self, request, listing_id: int):
        listing = ListingRepository.get_by_id(listing_id)
        if not listing:
            return problem_response(
                status_code=404,
                title="Оголошення не знайдено",
                detail=f"Оголошення з id={listing_id} не існує.",
                instance=request.path,
            )
        return Response(ListingReadSerializer(listing).data)

    @extend_schema(request=ListingWriteSerializer, summary="Оновлення оголошення (власник або admin)", tags=["Listings"])
    def put(self, request, listing_id: int):
        listing = ListingRepository.get_by_id(listing_id)
        if not listing:
            return problem_response(
                status_code=404,
                title="Оголошення не знайдено",
                detail=f"Оголошення з id={listing_id} не існує.",
                instance=request.path,
            )
        serializer = ListingWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated = ListingService.update_listing(
                listing=listing, actor=request.user, data=serializer.validated_data
            )
        except DomainError as exc:
            return problem_response(
                status_code=exc.status_code,
                title="Операцію відхилено",
                detail=exc.detail,
                instance=request.path,
            )
        return Response(ListingReadSerializer(updated).data)

    @extend_schema(summary="Видалення оголошення (власник або admin)", tags=["Listings"])
    def delete(self, request, listing_id: int):
        listing = ListingRepository.get_by_id(listing_id)
        if not listing:
            return problem_response(
                status_code=404,
                title="Оголошення не знайдено",
                detail=f"Оголошення з id={listing_id} не існує.",
                instance=request.path,
            )
        serializer = ListingDeleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            ListingService.delete_listing(
                listing=listing,
                actor=request.user,
                reason=serializer.validated_data["reason"],
            )
        except DomainError as exc:
            return problem_response(
                status_code=exc.status_code,
                title="Операцію відхилено",
                detail=exc.detail,
                instance=request.path,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ListingModerationView(APIView):
    permission_classes = [IsAuthenticatedJWT, IsAdminRole]

    @extend_schema(request=ListingModerateSerializer, summary="Ручна модерація оголошення (лише admin)", tags=["Listings"])
    def patch(self, request, listing_id: int):
        listing = ListingRepository.get_by_id(listing_id)
        if not listing:
            return problem_response(
                status_code=404,
                title="Оголошення не знайдено",
                detail=f"Оголошення з id={listing_id} не існує.",
                instance=request.path,
            )
        serializer = ListingModerateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = ListingRepository.update(listing, **serializer.validated_data)
        return Response(ListingReadSerializer(updated).data)


class ListingImageView(APIView):
    parser_classes = [MultiPartParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticatedJWT(), IsSellerOrAdmin()]
        return [AllowAny()]

    @extend_schema(summary="Отримання фотографії товару", tags=["Files"])
    def get(self, request, listing_id: int):
        listing = ListingRepository.get_by_id(listing_id)
        if not listing or not listing.image_path:
            return problem_response(
                status_code=404,
                title="Зображення не знайдено",
                detail="Для цього оголошення ще не завантажено фотографію.",
                instance=request.path,
            )
        file_path = (Path(settings.MEDIA_ROOT).resolve() / listing.image_path).resolve()
        if not file_path.exists():
            return problem_response(
                status_code=404,
                title="Файл відсутній",
                detail="Файл зображення не знайдено на сервері.",
                instance=request.path,
            )
        return FileResponse(open(file_path, "rb"))

    @extend_schema(summary="Завантаження фото товару (JPEG/PNG/WEBP до 5 МБ)", tags=["Files"])
    def post(self, request, listing_id: int):
        listing = ListingRepository.get_by_id(listing_id)
        if not listing:
            return problem_response(
                status_code=404,
                title="Оголошення не знайдено",
                detail=f"Оголошення з id={listing_id} не існує.",
                instance=request.path,
            )
        if request.user.role != UserRole.ADMIN and listing.seller_id != request.user.id:
            return problem_response(
                status_code=403,
                title="Доступ заборонено",
                detail="Завантажувати фото може лише власник оголошення або адміністратор.",
                instance=request.path,
            )

        uploaded = request.FILES.get("image")
        try:
            new_path = FileStorageService.validate_and_save_image(uploaded)
        except FileValidationError as exc:
            return problem_response(
                status_code=exc.status_code,
                title="Помилка завантаження файлу",
                detail=exc.detail,
                instance=request.path,
            )

        old_path = listing.image_path
        ListingRepository.update(listing, image_path=new_path)
        if old_path:
            FileStorageService.delete_image(old_path)

        return Response({"image_url": f"/api/listings/{listing.id}/image"}, status=status.HTTP_201_CREATED)


# ---------------- Обране, Повідомлення та Фонові задачі ----------------


class FavoriteListCreateView(APIView):
    permission_classes = [IsAuthenticatedJWT]

    @extend_schema(summary="Список обраних оголошень користувача", tags=["Favorites"])
    def get(self, request):
        favorites = ListingRepository.list_favorites(request.user)
        return Response(FavoriteSerializer(favorites, many=True).data)

    @extend_schema(request=FavoriteCreateSerializer, summary="Додати оголошення до обраного", tags=["Favorites"])
    def post(self, request):
        serializer = FavoriteCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        listing = ListingRepository.get_by_id(serializer.validated_data["listing_id"])
        if not listing:
            return problem_response(
                status_code=404,
                title="Оголошення не знайдено",
                detail="Неможливо додати до обраного неіснуюче оголошення.",
                instance=request.path,
            )
        favorite, created = ListingRepository.add_favorite(request.user, listing)
        return Response(
            FavoriteSerializer(favorite).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class FavoriteDeleteView(APIView):
    permission_classes = [IsAuthenticatedJWT]

    @extend_schema(summary="Видалити оголошення з обраного", tags=["Favorites"])
    def delete(self, request, listing_id: int):
        ListingRepository.remove_favorite(request.user, listing_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ListingMessageListCreateView(APIView):
    permission_classes = [IsAuthenticatedJWT]

    @extend_schema(summary="Повідомлення між покупцем і продавцем щодо товару", tags=["Messages"])
    def get(self, request, listing_id: int):
        listing = ListingRepository.get_by_id(listing_id)
        if not listing:
            return problem_response(
                status_code=404,
                title="Оголошення не знайдено",
                detail="Оголошення не знайдено.",
                instance=request.path,
            )
        messages = MessageRepository.list_for_listing(listing_id)
        return Response(MessageReadSerializer(messages, many=True).data)

    @extend_schema(request=MessageCreateSerializer, summary="Надіслати повідомлення щодо товару", tags=["Messages"])
    def post(self, request, listing_id: int):
        listing = ListingRepository.get_by_id(listing_id)
        if not listing:
            return problem_response(
                status_code=404,
                title="Оголошення не знайдено",
                detail="Оголошення не знайдено.",
                instance=request.path,
            )
        serializer = MessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        receiver_id = serializer.validated_data.get("receiver_id")
        receiver = UserRepository.get_by_id(receiver_id) if receiver_id else listing.seller
        if not receiver:
            return problem_response(
                status_code=404,
                title="Отримувача не знайдено",
                detail="Користувача-отримувача не знайдено.",
                instance=request.path,
            )

        msg = MessageRepository.create_message(
            listing=listing,
            sender=request.user,
            receiver=receiver,
            body=serializer.validated_data["body"].strip(),
        )
        return Response(MessageReadSerializer(msg).data, status=status.HTTP_201_CREATED)


class BackgroundJobStatusView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(summary="Перевірка статусу фонової задачі модерації (Етап 4)", tags=["Jobs"])
    def get(self, request, job_id: str):
        job = BackgroundJob.objects.filter(job_id=job_id).first()
        if not job:
            return problem_response(
                status_code=404,
                title="Задачу не знайдено",
                detail=f"Фонова задача {job_id} не знайдена.",
                instance=request.path,
            )
        return Response(BackgroundJobSerializer(job).data)

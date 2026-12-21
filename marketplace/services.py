"""
Сервісний шар бізнес-логіки (Етапи 1, 3, 4, 5, 7):
- AuthService: bcrypt, JWT access/refresh, відкликання токенів, OAuth 2.0
- GeocodingService: зовнішній REST API з тайм-аутом та кешуванням
- ModerationService + фоновий потік (queue.Queue + Thread)
- FileStorageService: перевірка MIME/розміру та безпечне збереження зображень
- ListingService: координація створення/оновлення/видалення оголошень
"""
from datetime import timedelta
import json
import logging
from pathlib import Path
import queue
import secrets
import threading
import time
from urllib.parse import urlencode
import uuid

import bcrypt
from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import UploadedFile
from django.db import close_old_connections
from django.utils import timezone
import jwt
import requests

from marketplace.models import (
    BackgroundJob,
    JobStatus,
    Listing,
    ListingDeletionRecord,
    ListingStatus,
    User,
    UserRole,
)
from marketplace.repositories import CategoryRepository, ListingRepository, UserRepository

logger = logging.getLogger(__name__)

SEED_FILE = Path(__file__).resolve().parent / "data" / "seed_data.json"
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
BANNED_WORDS = ("шахрайство", "підробка", "зброя", "наркотики", "scam", "spam")


def load_seed_json() -> dict:
    with open(SEED_FILE, "r", encoding="utf-8") as fp:
        return json.load(fp)


class DomainError(Exception):
    def __init__(self, detail: str, status_code: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class AuthError(DomainError):
    def __init__(self, detail: str, status_code: int = 401):
        super().__init__(detail, status_code=status_code)


class FileValidationError(DomainError):
    pass


# ---------------- Етап 5 і 7: Автентифікація JWT та OAuth 2.0 ----------------


class AuthService:
    @staticmethod
    def hash_password(raw_password: str) -> str:
        return bcrypt.hashpw(raw_password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")

    @staticmethod
    def verify_password(raw_password: str, password_hash: str) -> bool:
        if not password_hash:
            return False
        try:
            return bcrypt.checkpw(raw_password.encode("utf-8"), password_hash.encode("utf-8"))
        except ValueError:
            return False

    @classmethod
    def register(cls, *, email: str, full_name: str, password: str, role: str = "buyer") -> dict:
        if UserRepository.get_by_email(email):
            raise AuthError("Користувач із такою поштою вже існує.", status_code=409)
        safe_role = role if role in (UserRole.BUYER, UserRole.SELLER) else UserRole.BUYER
        user = UserRepository.create_user(
            email=email,
            full_name=full_name,
            password_hash=cls.hash_password(password),
            role=safe_role,
        )
        return {"user": user, **cls.issue_token_pair(user)}

    @classmethod
    def login(cls, *, email: str, password: str) -> dict:
        user = UserRepository.get_by_email(email)
        if not user or not cls.verify_password(password, user.password_hash):
            raise AuthError("Невірна електронна пошта або пароль.", status_code=401)
        return {"user": user, **cls.issue_token_pair(user)}

    @classmethod
    def issue_token_pair(cls, user: User) -> dict:
        now = timezone.now()
        access_exp = now + timedelta(minutes=settings.JWT_ACCESS_TTL_MINUTES)
        refresh_exp = now + timedelta(days=settings.JWT_REFRESH_TTL_DAYS)
        refresh_jti = uuid.uuid4().hex

        access_payload = {
            "sub": str(user.id),
            "email": user.email,
            "role": user.role,
            "type": "access",
            "iat": int(now.timestamp()),
            "exp": int(access_exp.timestamp()),
        }
        refresh_payload = {
            "sub": str(user.id),
            "jti": refresh_jti,
            "type": "refresh",
            "iat": int(now.timestamp()),
            "exp": int(refresh_exp.timestamp()),
        }

        UserRepository.save_refresh_token(user, refresh_jti, refresh_exp)
        access_token = jwt.encode(access_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
        refresh_token = jwt.encode(refresh_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
            "expires_in": settings.JWT_ACCESS_TTL_MINUTES * 60,
        }

    @classmethod
    def decode_access_token(cls, token: str) -> User:
        try:
            payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        except jwt.ExpiredSignatureError as exc:
            raise AuthError("Термін дії access-токена минув.") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthError("Невалідний access-токен.") from exc

        if payload.get("type") != "access":
            raise AuthError("Очікувався access-токен.")
        user = UserRepository.get_by_id(int(payload["sub"]))
        if not user:
            raise AuthError("Користувача не знайдено.")
        return user

    @classmethod
    def refresh(cls, refresh_token: str) -> dict:
        try:
            payload = jwt.decode(refresh_token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        except jwt.InvalidTokenError as exc:
            raise AuthError("Невалідний або прострочений refresh-токен.") from exc

        if payload.get("type") != "refresh" or not payload.get("jti"):
            raise AuthError("Некоректний тип токена.")

        stored = UserRepository.get_valid_refresh_token(payload["jti"])
        if not stored:
            raise AuthError("Refresh-токен відкликано або прострочено.")

        UserRepository.revoke_refresh_token(payload["jti"])
        return {"user": stored.user, **cls.issue_token_pair(stored.user)}

    @classmethod
    def logout(cls, refresh_token: str) -> None:
        try:
            payload = jwt.decode(refresh_token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
            if payload.get("jti"):
                UserRepository.revoke_refresh_token(payload["jti"])
        except jwt.InvalidTokenError:
            pass

    @classmethod
    def build_google_oauth_url(cls) -> tuple[str, str]:
        state = secrets.token_urlsafe(24)
        cache.set(f"oauth_state:{state}", True, timeout=600)
        params = {
            "client_id": settings.OAUTH_CLIENT_ID or "demo-client-id",
            "redirect_uri": settings.OAUTH_REDIRECT_URI,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
        }
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}", state

    @classmethod
    def exchange_google_code(cls, *, code: str, state: str) -> dict:
        if not cache.get(f"oauth_state:{state}"):
            raise AuthError("Невалідний або прострочений OAuth state.", status_code=400)
        cache.delete(f"oauth_state:{state}")

        if not settings.OAUTH_CLIENT_ID or not settings.OAUTH_CLIENT_SECRET:
            raise AuthError("Заповніть OAUTH_CLIENT_ID та OAUTH_CLIENT_SECRET у файлі .env.", status_code=503)

        try:
            token_resp = requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.OAUTH_CLIENT_ID,
                    "client_secret": settings.OAUTH_CLIENT_SECRET,
                    "redirect_uri": settings.OAUTH_REDIRECT_URI,
                    "grant_type": "authorization_code",
                },
                timeout=5.0,
            )
            token_resp.raise_for_status()
            user_resp = requests.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {token_resp.json().get('access_token', '')}"},
                timeout=5.0,
            )
            user_resp.raise_for_status()
            profile = user_resp.json()
        except requests.RequestException as exc:
            raise AuthError("Помилка взаємодії із зовнішнім OAuth-провайдером.", status_code=502) from exc

        email = profile.get("email", "").lower()
        if not email:
            raise AuthError("Провайдер не повернув email.", status_code=400)

        user = UserRepository.get_by_email(email)
        if not user:
            user = UserRepository.create_user(
                email=email,
                full_name=profile.get("name", email.split("@")[0]),
                password_hash=cls.hash_password(secrets.token_urlsafe(32)),
                role=UserRole.BUYER,
                oauth_provider="google",
                oauth_subject=str(profile.get("sub", "")),
            )
        return {"user": user, **cls.issue_token_pair(user)}


# ---------------- Етап 4: Зовнішній REST-сервіс (Геокодування) + Кеш ----------------


class GeocodingService:
    @staticmethod
    def geocode_city(city: str) -> tuple[float, float] | None:
        normalized = city.strip().lower()
        if not normalized:
            return None

        cache_key = f"geocode:{normalized}"
        cached = cache.get(cache_key)
        if cached is not None:
            return None if cached == "NOT_FOUND" else (cached["lat"], cached["lon"])

        try:
            resp = requests.get(
                settings.GEOCODING_API_URL,
                params={"q": f"{city}, Україна", "format": "json", "limit": 1},
                headers={"User-Agent": settings.GEOCODING_USER_AGENT},
                timeout=settings.GEOCODING_TIMEOUT_SECONDS,
            )
            resp.raise_for_status()
            data = resp.json()
        except (requests.Timeout, requests.RequestException, ValueError) as exc:
            logger.warning("Geocoding failed for %s: %s", city, exc)
            return None

        if not isinstance(data, list) or not data:
            cache.set(cache_key, "NOT_FOUND", timeout=600)
            return None

        try:
            coords = (float(data[0]["lat"]), float(data[0]["lon"]))
        except (KeyError, TypeError, ValueError):
            return None

        cache.set(cache_key, {"lat": coords[0], "lon": coords[1]}, timeout=3600)
        return coords


# ---------------- Етап 4: ШІ-модерація та фоновий виконавець (без брокера) ----------------


class ModerationService:
    @staticmethod
    def moderate(title: str, description: str) -> tuple[bool, str]:
        if settings.MODERATION_API_URL and settings.MODERATION_API_KEY:
            try:
                resp = requests.post(
                    settings.MODERATION_API_URL,
                    json={"input": f"{title}\n{description}"},
                    headers={"Authorization": f"Bearer {settings.MODERATION_API_KEY}"},
                    timeout=5.0,
                )
                resp.raise_for_status()
                flagged = bool(resp.json().get("flagged", False))
                return (not flagged, "Відхилено ШІ-модерацією" if flagged else "Схвалено ШІ-модерацією")
            except (requests.RequestException, ValueError) as exc:
                logger.warning("External moderation failed: %s", exc)

        text = f"{title} {description}".lower()
        for word in BANNED_WORDS:
            if word in text:
                return (False, f"Виявлено заборонене слово '{word}'.")
        return (True, "Автомодерація пройдена успішно.")


_task_queue: queue.Queue[str] = queue.Queue(maxsize=100)
_worker_lock = threading.Lock()
_worker_started = False


def _process_job(job_id: str) -> None:
    close_old_connections()
    job = BackgroundJob.objects.select_related("listing").filter(job_id=job_id).first()
    if not job or not job.listing:
        return

    job.status = JobStatus.PROCESSING
    job.save(update_fields=["status", "updated_at"])
    time.sleep(0.5)

    try:
        approved, note = ModerationService.moderate(job.listing.title, job.listing.description)
        job.listing.status = ListingStatus.ACTIVE if approved else ListingStatus.REJECTED
        job.listing.moderation_note = note
        job.listing.save(update_fields=["status", "moderation_note", "updated_at"])

        job.status = JobStatus.DONE
        job.result_detail = note
        job.save(update_fields=["status", "result_detail", "updated_at"])
    finally:
        close_old_connections()


def _worker_loop() -> None:
    while True:
        job_id = _task_queue.get()
        try:
            _process_job(job_id)
        finally:
            _task_queue.task_done()


def enqueue_moderation(listing: Listing, run_inline: bool = False) -> BackgroundJob:
    global _worker_started
    job = BackgroundJob.objects.create(
        job_id=uuid.uuid4().hex,
        listing=listing,
        job_type="ai_moderation",
        status=JobStatus.PENDING,
    )
    if run_inline:
        _process_job(job.job_id)
        job.refresh_from_db()
        return job

    with _worker_lock:
        if not _worker_started:
            threading.Thread(target=_worker_loop, name="bg-worker", daemon=True).start()
            _worker_started = True
    _task_queue.put_nowait(job.job_id)
    return job


# ---------------- Етап 3 і 7: Безпечне завантаження файлів ----------------


class FileStorageService:
    @staticmethod
    def validate_and_save_image(uploaded_file: UploadedFile) -> str:
        if not uploaded_file or uploaded_file.size == 0:
            raise FileValidationError("Файл зображення порожній.", status_code=400)
        if uploaded_file.size > settings.MAX_UPLOAD_IMAGE_BYTES:
            raise FileValidationError("Розмір файлу перевищує 5 МБ.", status_code=413)

        ext = Path(uploaded_file.name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise FileValidationError("Дозволені формати: .jpg, .jpeg, .png, .webp.", status_code=400)
        if getattr(uploaded_file, "content_type", "") not in ALLOWED_CONTENT_TYPES:
            raise FileValidationError("Непідтримуваний MIME-тип файлу.", status_code=400)

        upload_dir = Path(settings.MEDIA_ROOT).resolve() / "listings"
        upload_dir.mkdir(parents=True, exist_ok=True)
        safe_name = f"{uuid.uuid4().hex}{ext}"
        target_path = (upload_dir / safe_name).resolve()

        if not target_path.is_relative_to(upload_dir):
            raise FileValidationError("Некоректний шлях файлу.", status_code=400)

        with open(target_path, "wb+") as dest:
            for chunk in uploaded_file.chunks():
                dest.write(chunk)
        return f"listings/{safe_name}"

    @staticmethod
    def delete_image(relative_path: str) -> None:
        if not relative_path:
            return
        base_dir = Path(settings.MEDIA_ROOT).resolve()
        target_path = (base_dir / relative_path).resolve()
        if target_path.is_relative_to(base_dir) and target_path.exists():
            target_path.unlink()


# ---------------- Координатор операцій з оголошеннями ----------------


class ListingService:
    @staticmethod
    def create_listing(
        *,
        seller: User,
        title: str,
        description: str,
        price,
        city: str,
        category_id: int,
        run_inline: bool = False,
    ) -> tuple[Listing, str]:
        category = CategoryRepository.get_by_id(category_id)
        if not category:
            raise DomainError("Обрану категорію не знайдено.", status_code=404)

        coords = None if getattr(settings, "TESTING", False) else GeocodingService.geocode_city(city)
        listing = ListingRepository.create(
            title=title.strip(),
            description=description.strip(),
            price=price,
            city=city.strip(),
            latitude=coords[0] if coords else None,
            longitude=coords[1] if coords else None,
            category=category,
            seller=seller,
            status=ListingStatus.PENDING,
        )
        job = enqueue_moderation(listing, run_inline=run_inline)
        return listing, job.job_id

    @staticmethod
    def update_listing(*, listing: Listing, actor: User, data: dict) -> Listing:
        if actor.role != UserRole.ADMIN and listing.seller_id != actor.id:
            raise DomainError("Ви можете редагувати лише власні оголошення.", status_code=403)

        fields = {
            "title": data["title"].strip(),
            "description": data["description"].strip(),
            "price": data["price"],
            "city": data["city"].strip(),
        }
        category = CategoryRepository.get_by_id(data["category_id"])
        if not category:
            raise DomainError("Обрану категорію не знайдено.", status_code=404)
        fields["category"] = category
        return ListingRepository.update(listing, **fields)

    @staticmethod
    def delete_listing(*, listing: Listing, actor: User, reason: str = "") -> None:
        if actor.role != UserRole.ADMIN and listing.seller_id != actor.id:
            raise DomainError("Ви можете видаляти лише власні оголошення.", status_code=403)
        if actor.role == UserRole.ADMIN and not reason.strip():
            raise DomainError("Адміністратор має вказати причину видалення.", status_code=400)
        ListingDeletionRecord.objects.create(
            listing_id=listing.id,
            title=listing.title,
            owner=listing.seller,
            deleted_by=actor,
            reason=reason.strip(),
        )
        FileStorageService.delete_image(listing.image_path)
        ListingRepository.delete(listing)

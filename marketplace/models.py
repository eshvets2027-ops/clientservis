"""
Доменні моделі предметної області «Платформа оголошень» (Етапи 1, 2, 4, 5).
Сутності: User, Category, Listing, Favorite, Message, RefreshToken, BackgroundJob.
"""
from django.db import models


class UserRole(models.TextChoices):
    ADMIN = "admin", "Адміністратор"
    SELLER = "seller", "Продавець"
    BUYER = "buyer", "Покупець"


class ListingStatus(models.TextChoices):
    PENDING = "pending", "На модерації"
    ACTIVE = "active", "Активне"
    REJECTED = "rejected", "Відхилене"
    SOLD = "sold", "Продане"


class JobStatus(models.TextChoices):
    PENDING = "pending", "В черзі"
    PROCESSING = "processing", "Виконується"
    DONE = "done", "Завершено"
    FAILED = "failed", "Помилка"


class User(models.Model):
    """Користувач платформи з роллю для RBAC (admin / seller / buyer)."""

    email = models.EmailField(unique=True, max_length=255)
    full_name = models.CharField(max_length=120)
    password_hash = models.CharField(max_length=255)
    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.BUYER,
    )
    oauth_provider = models.CharField(max_length=40, blank=True, default="")
    oauth_subject = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "mp_users"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.role})"

    @property
    def is_authenticated(self) -> bool:
        return True


class Category(models.Model):
    """Категорія оголошень (один-до-багатьох з Listing)."""

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "mp_categories"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Listing(models.Model):
    """Оголошення про продаж товару."""

    title = models.CharField(max_length=180)
    description = models.TextField(max_length=4000)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    city = models.CharField(max_length=100)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    image_path = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=ListingStatus.choices,
        default=ListingStatus.PENDING,
    )
    moderation_note = models.CharField(max_length=255, blank=True, default="")
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="listings",
    )
    seller = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="listings",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "mp_listings"
        ordering = ["-created_at"]
        # Етап 4: складений індекс для швидкої фільтрації за status/category та сортування
        indexes = [
            models.Index(
                fields=["status", "category", "-created_at"],
                name="idx_listing_status_cat_created",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.price} грн)"


class Favorite(models.Model):
    """Обране (збережені оголошення покупця)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="favorites")
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="favorited_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "mp_favorites"
        constraints = [
            models.UniqueConstraint(fields=["user", "listing"], name="uniq_user_favorite"),
        ]
        ordering = ["-created_at"]


class Message(models.Model):
    """Повідомлення між покупцем і продавцем щодо конкретного оголошення."""

    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sent_messages")
    receiver = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_messages")
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "mp_messages"
        ordering = ["created_at"]


class RefreshToken(models.Model):
    """Збережений refresh-токен для оновлення пари JWT та відкликання при виході (Етап 5)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="refresh_tokens")
    token_jti = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "mp_refresh_tokens"


class BackgroundJob(models.Model):
    """Стан фонової задачі модерації оголошення (Етап 4)."""

    job_id = models.CharField(max_length=64, unique=True)
    listing = models.ForeignKey(
        Listing, on_delete=models.CASCADE, related_name="jobs", null=True, blank=True
    )
    job_type = models.CharField(max_length=50, default="ai_moderation")
    status = models.CharField(
        max_length=20,
        choices=JobStatus.choices,
        default=JobStatus.PENDING,
    )
    result_detail = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "mp_background_jobs"
        ordering = ["-created_at"]


class ListingDeletionRecord(models.Model):
    """Журнал видаленого оголошення для адміністраторської модерації."""

    listing_id = models.IntegerField()
    title = models.CharField(max_length=180)
    owner = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        related_name="deleted_listings",
        null=True,
        blank=True,
    )
    deleted_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        related_name="listing_deletion_actions",
        null=True,
        blank=True,
    )
    reason = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "mp_listing_deletion_records"
        ordering = ["-created_at"]

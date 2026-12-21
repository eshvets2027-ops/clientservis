"""
Репозиторний шар доступу до даних (Етапи 1 і 2).
Ізолює ORM-запити від сервісів та усуває проблему N+1 за допомогою select_related і Count.
"""
from django.db.models import Count, Q, QuerySet
from django.utils import timezone

from marketplace.models import (
    Category,
    Favorite,
    Listing,
    ListingStatus,
    Message,
    RefreshToken,
    User,
)


class CategoryRepository:
    @staticmethod
    def list_all() -> QuerySet[Category]:
        return Category.objects.annotate(
            active_listings_count=Count(
                "listings",
                filter=Q(listings__status=ListingStatus.ACTIVE),
            )
        ).order_by("name")

    @staticmethod
    def get_by_id(category_id: int) -> Category | None:
        return Category.objects.filter(pk=category_id).first()

    @staticmethod
    def create(**fields) -> Category:
        return Category.objects.create(**fields)

    @staticmethod
    def update(category: Category, **fields) -> Category:
        for key, value in fields.items():
            setattr(category, key, value)
        category.save()
        return category

    @staticmethod
    def delete(category: Category) -> None:
        category.delete()


class ListingRepository:
    @staticmethod
    def list_filtered(
        *,
        category_slug: str | None = None,
        search_query: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        city: str | None = None,
        status: str | None = None,
        sort_by: str = "-created_at",
    ) -> QuerySet[Listing]:
        # select_related виконує SQL JOIN замість зайвих запитів (усунення N+1)
        qs = Listing.objects.select_related("category", "seller").all()

        if status:
            qs = qs.filter(status=status)
        if category_slug:
            qs = qs.filter(category__slug=category_slug)
        if city:
            qs = qs.filter(city__icontains=city)
        if min_price is not None:
            qs = qs.filter(price__gte=min_price)
        if max_price is not None:
            qs = qs.filter(price__lte=max_price)
        if search_query:
            qs = qs.filter(
                Q(title__icontains=search_query) | Q(description__icontains=search_query)
            )

        allowed_sorts = {"price", "-price", "created_at", "-created_at", "title"}
        order_field = sort_by if sort_by in allowed_sorts else "-created_at"
        return qs.order_by(order_field, "-id")

    @staticmethod
    def get_by_id(listing_id: int) -> Listing | None:
        return Listing.objects.select_related("category", "seller").filter(pk=listing_id).first()

    @staticmethod
    def create(**fields) -> Listing:
        return Listing.objects.create(**fields)

    @staticmethod
    def update(listing: Listing, **fields) -> Listing:
        for key, value in fields.items():
            setattr(listing, key, value)
        listing.save()
        return listing

    @staticmethod
    def delete(listing: Listing) -> None:
        listing.delete()

    @staticmethod
    def list_favorites(user: User) -> QuerySet[Favorite]:
        return (
            Favorite.objects.select_related("listing", "listing__category", "listing__seller")
            .filter(user=user)
            .order_by("-created_at")
        )

    @staticmethod
    def add_favorite(user: User, listing: Listing) -> tuple[Favorite, bool]:
        return Favorite.objects.get_or_create(user=user, listing=listing)

    @staticmethod
    def remove_favorite(user: User, listing_id: int) -> int:
        deleted_count, _ = Favorite.objects.filter(user=user, listing_id=listing_id).delete()
        return deleted_count


class UserRepository:
    @staticmethod
    def get_by_id(user_id: int) -> User | None:
        return User.objects.filter(pk=user_id).first()

    @staticmethod
    def get_by_email(email: str) -> User | None:
        return User.objects.filter(email=email.lower()).first()

    @staticmethod
    def create_user(**fields) -> User:
        fields["email"] = fields["email"].lower()
        return User.objects.create(**fields)

    @staticmethod
    def save_refresh_token(user: User, token_jti: str, expires_at) -> RefreshToken:
        return RefreshToken.objects.create(user=user, token_jti=token_jti, expires_at=expires_at)

    @staticmethod
    def get_valid_refresh_token(token_jti: str) -> RefreshToken | None:
        return (
            RefreshToken.objects.select_related("user")
            .filter(token_jti=token_jti, revoked_at__isnull=True, expires_at__gt=timezone.now())
            .first()
        )

    @staticmethod
    def revoke_refresh_token(token_jti: str) -> None:
        RefreshToken.objects.filter(token_jti=token_jti, revoked_at__isnull=True).update(
            revoked_at=timezone.now()
        )


class MessageRepository:
    @staticmethod
    def list_for_listing(listing_id: int) -> QuerySet[Message]:
        return (
            Message.objects.select_related("sender", "receiver")
            .filter(listing_id=listing_id)
            .order_by("created_at")
        )

    @staticmethod
    def create_message(*, listing: Listing, sender: User, receiver: User, body: str) -> Message:
        return Message.objects.create(
            listing=listing,
            sender=sender,
            receiver=receiver,
            body=body,
        )

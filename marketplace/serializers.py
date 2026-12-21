"""
Серіалізатори DRF із жорстким переліком дозволених полів (захист від mass assignment — Етап 7).
"""
from decimal import Decimal

from rest_framework import serializers

from marketplace.models import BackgroundJob, Category, Favorite, Listing, Message, User


class UserPublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "full_name", "role", "created_at"]
        read_only_fields = fields


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)
    full_name = serializers.CharField(min_length=2, max_length=120)
    password = serializers.CharField(min_length=8, max_length=128, write_only=True)
    role = serializers.ChoiceField(choices=["buyer", "seller"], default="buyer")


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class RefreshSerializer(serializers.Serializer):
    refresh_token = serializers.CharField()


class CategorySerializer(serializers.ModelSerializer):
    active_listings_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "description", "active_listings_count", "created_at"]
        read_only_fields = ["id", "active_listings_count", "created_at"]


class ListingReadSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    seller = UserPublicSerializer(read_only=True)
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Listing
        fields = [
            "id",
            "title",
            "description",
            "price",
            "city",
            "latitude",
            "longitude",
            "image_url",
            "status",
            "moderation_note",
            "category",
            "seller",
            "created_at",
            "updated_at",
        ]

    def get_image_url(self, obj: Listing) -> str | None:
        if not obj.image_path:
            return None
        return f"/api/listings/{obj.id}/image"


class ListingWriteSerializer(serializers.Serializer):
    title = serializers.CharField(min_length=3, max_length=180)
    description = serializers.CharField(min_length=10, max_length=4000)
    price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("1"))
    city = serializers.CharField(min_length=2, max_length=100)
    category_id = serializers.IntegerField(min_value=1)


class ListingModerateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["active", "rejected", "sold"])
    moderation_note = serializers.CharField(max_length=255, required=False, default="")


class ListingDeleteSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class FavoriteSerializer(serializers.ModelSerializer):
    listing = ListingReadSerializer(read_only=True)

    class Meta:
        model = Favorite
        fields = ["id", "listing", "created_at"]


class FavoriteCreateSerializer(serializers.Serializer):
    listing_id = serializers.IntegerField(min_value=1)


class MessageReadSerializer(serializers.ModelSerializer):
    sender = UserPublicSerializer(read_only=True)
    receiver = UserPublicSerializer(read_only=True)

    class Meta:
        model = Message
        fields = ["id", "listing_id", "sender", "receiver", "body", "created_at"]


class MessageCreateSerializer(serializers.Serializer):
    body = serializers.CharField(min_length=1, max_length=2000)
    receiver_id = serializers.IntegerField(required=False)


class BackgroundJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = BackgroundJob
        fields = ["job_id", "listing_id", "job_type", "status", "result_detail", "created_at", "updated_at"]

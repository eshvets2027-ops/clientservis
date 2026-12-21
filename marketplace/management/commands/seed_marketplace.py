"""
Команда заповнення бази даних початковими даними з JSON (data/seed_data.json).
Запуск: python manage.py seed_marketplace
"""
import secrets
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand

from marketplace.models import Category, Listing, Message, User
from marketplace.services import AuthService, load_seed_json


class Command(BaseCommand):
    help = "Заповнює БД початковими категоріями, користувачами, оголошеннями та повідомленнями з JSON."

    def handle(self, *args, **options):
        seed = load_seed_json()

        categories_by_slug = {}
        for item in seed.get("categories", []):
            cat, _ = Category.objects.get_or_create(
                slug=item["slug"],
                defaults={
                    "name": item["name"],
                    "description": item.get("description", ""),
                },
            )
            categories_by_slug[cat.slug] = cat

        users_by_email = {}
        for u in seed.get("users", []):
            role = u["role"]
            env_email = getattr(settings, f"DEMO_{role.upper()}_EMAIL", "")
            env_password = getattr(settings, f"DEMO_{role.upper()}_PASSWORD", "")
            email = (env_email or u["email"]).lower()
            password = env_password or secrets.token_urlsafe(32)
            user, created = User.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": u["full_name"],
                    "role": role,
                    "password_hash": AuthService.hash_password(password),
                },
            )
            if not created and env_password:
                user.password_hash = AuthService.hash_password(env_password)
                user.role = role
                user.save(update_fields=["password_hash", "role"])
            users_by_email[user.email] = user
            users_by_email[u["email"].lower()] = user

        created_listings = []
        for item in seed.get("listings", []):
            listing, _ = Listing.objects.get_or_create(
                title=item["title"],
                defaults={
                    "description": item["description"],
                    "price": Decimal(item["price"]),
                    "city": item["city"],
                    "latitude": item.get("latitude"),
                    "longitude": item.get("longitude"),
                    "category": categories_by_slug[item["category_slug"]],
                    "seller": users_by_email[item["seller_email"].lower()],
                    "status": item.get("status", "active"),
                    "moderation_note": "Початкове демо-оголошення",
                },
            )
            created_listings.append(listing)

        if not Message.objects.exists():
            for msg in seed.get("messages", []):
                listing = created_listings[msg["listing_index"]]
                Message.objects.create(
                    listing=listing,
                    sender=users_by_email[msg["sender_email"].lower()],
                    receiver=users_by_email[msg["receiver_email"].lower()],
                    body=msg["body"],
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Готово! Категорій: {Category.objects.count()}, "
                f"Користувачів: {User.objects.count()}, Оголошень: {Listing.objects.count()}"
            )
        )

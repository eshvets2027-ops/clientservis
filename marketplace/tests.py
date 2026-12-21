"""
Інтеграційні тести для всіх ключових етапів (Етапи 2–6):
- перевірка здоров'я /health
- пагінація, фільтрація, відсутність N+1 (assertNumQueries) та помилки RFC 7807
- повний цикл JWT (вхід -> оновлення -> вихід із відкликанням)
- RBAC (розмежування 401 та 403, перевірка власника)
- завантаження файлів, фонова задача модерації та кешування геокодування
"""
import shutil
import tempfile
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from marketplace.models import BackgroundJob, Category, Listing, ListingDeletionRecord, User
from marketplace.services import AuthService, GeocodingService


@override_settings(TESTING=True)
class MarketplaceIntegrationTests(APITestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.category = Category.objects.create(name="Ноутбуки", slug="laptops")
        self.buyer = User.objects.create(
            email="buyer@test.ua",
            full_name="Покупець",
            password_hash=AuthService.hash_password("BuyerPass123!"),
            role="buyer",
        )
        self.seller = User.objects.create(
            email="seller@test.ua",
            full_name="Продавець",
            password_hash=AuthService.hash_password("SellerPass123!"),
            role="seller",
        )
        self.other_seller = User.objects.create(
            email="other@test.ua",
            full_name="Інший Продавець",
            password_hash=AuthService.hash_password("SellerPass123!"),
            role="seller",
        )
        self.seller_token = AuthService.issue_token_pair(self.seller)["access_token"]
        self.listing = Listing.objects.create(
            title="Ультрабук Pro 14",
            description="Робочий ноутбук у чудовому стані, повний комплект.",
            price="25000.00",
            city="Київ",
            category=self.category,
            seller=self.seller,
            status="active",
        )

    def tearDown(self):
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_health_endpoint(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "ok")

    def test_category_filter_in_html_catalog(self):
        response = self.client.get("/?category=laptops")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ноутбуки")

    def test_admin_delete_any_listing_requires_reason_and_buyer_can_delete_owned_listing(self):
        admin = User.objects.create(
            email="admin@test.ua",
            full_name="Адміністратор",
            password_hash=AuthService.hash_password("AdminPass123!"),
            role="admin",
        )
        admin_token = AuthService.issue_token_pair(admin)["access_token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_token}")
        missing_reason = self.client.delete(
            f"/api/listings/{self.listing.id}",
            {},
            format="json",
        )
        self.assertEqual(missing_reason.status_code, 400)

        deleted = self.client.delete(
            f"/api/listings/{self.listing.id}",
            {"reason": "Порушено правила розміщення оголошень"},
            format="json",
        )
        self.assertEqual(deleted.status_code, 204)
        record = ListingDeletionRecord.objects.get(listing_id=self.listing.id)
        self.assertEqual(record.deleted_by, admin)
        self.assertIn("Порушено", record.reason)

        owned = Listing.objects.create(
            title="Товар покупця",
            description="Оголошення належить покупцю для перевірки видалення.",
            price="500.00",
            city="Київ",
            category=self.category,
            seller=self.buyer,
            status="active",
        )
        buyer_token = AuthService.issue_token_pair(self.buyer)["access_token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {buyer_token}")
        buyer_deleted = self.client.delete(f"/api/listings/{owned.id}", {}, format="json")
        self.assertEqual(buyer_deleted.status_code, 204)

    def test_favorite_api_add_list_and_delete(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.seller_token}")
        added = self.client.post("/api/favorites", {"listing_id": self.listing.id}, format="json")
        self.assertEqual(added.status_code, 201)
        listed = self.client.get("/api/favorites")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()), 1)
        duplicate = self.client.post("/api/favorites", {"listing_id": self.listing.id}, format="json")
        self.assertEqual(duplicate.status_code, 200)
        deleted = self.client.delete(f"/api/favorites/{self.listing.id}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(len(self.client.get("/api/favorites").json()), 0)

    def test_listings_pagination_no_n_plus_one_and_rfc7807(self):
        with self.assertNumQueries(2):
            res = self.client.get("/api/listings?page=1&page_size=10")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["count"], 1)

        bad = self.client.get("/api/listings?page_size=200")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad["Content-Type"], "application/problem+json")

    def test_jwt_lifecycle_and_rbac_401_403(self):
        # 401 без токена
        self.assertEqual(
            self.client.post("/api/categories", {"name": "Тест", "slug": "test"}, format="json").status_code,
            401,
        )

        # Вхід
        login = self.client.post(
            "/api/auth/login",
            {"email": "buyer@test.ua", "password": "BuyerPass123!"},
            format="json",
        )
        self.assertEqual(login.status_code, 200)
        access = login.json()["access_token"]
        refresh = login.json()["refresh_token"]

        # 403 для покупця при спробі створити категорію
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        self.assertEqual(
            self.client.post("/api/categories", {"name": "Тест", "slug": "test"}, format="json").status_code,
            403,
        )

        # Оновлення та вихід
        refreshed = self.client.post("/api/auth/refresh", {"refresh_token": refresh}, format="json")
        self.assertEqual(refreshed.status_code, 200)
        new_refresh = refreshed.json()["refresh_token"]

        self.assertEqual(
            self.client.post("/api/auth/logout", {"refresh_token": new_refresh}, format="json").status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/api/auth/refresh", {"refresh_token": new_refresh}, format="json").status_code,
            401,
        )

        # 403 при спробі видалити чуже оголошення
        other_token = AuthService.issue_token_pair(self.other_seller)["access_token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {other_token}")
        self.assertEqual(self.client.delete(f"/api/listings/{self.listing.id}").status_code, 403)

    def test_upload_image_and_background_job(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.seller_token}")

            # Створення оголошення + фонова задача
            created = self.client.post(
                "/api/listings",
                {
                    "title": "Навушники Studio",
                    "description": "Якісні бездротові навушники з коробкою.",
                    "price": "4200.00",
                    "city": "Львів",
                    "category_id": self.category.id,
                },
                format="json",
            )
            self.assertEqual(created.status_code, 201)
            job_id = created.json()["moderation_job_id"]
            self.assertTrue(BackgroundJob.objects.filter(job_id=job_id, status="done").exists())

            # Завантаження фото
            png = SimpleUploadedFile("item.png", b"\x89PNG\r\n\x1a\nbytes", content_type="image/png")
            up = self.client.post(f"/api/listings/{self.listing.id}/image", {"image": png}, format="multipart")
            self.assertEqual(up.status_code, 201)
            self.assertEqual(self.client.get(f"/api/listings/{self.listing.id}/image").status_code, 200)

    def test_image_rejects_oversized_and_invalid_format(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.seller_token}")
        oversized = SimpleUploadedFile(
            "large.jpg",
            b"x" * (settings.MAX_UPLOAD_IMAGE_BYTES + 1),
            content_type="image/jpeg",
        )
        response = self.client.post(
            f"/api/listings/{self.listing.id}/image",
            {"image": oversized},
            format="multipart",
        )
        self.assertEqual(response.status_code, 413)

        invalid = SimpleUploadedFile(
            "document.pdf",
            b"%PDF-1.7",
            content_type="application/pdf",
        )
        response = self.client.post(
            f"/api/listings/{self.listing.id}/image",
            {"image": invalid},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)

    @patch("marketplace.services.requests.get")
    def test_geocoding_cache(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.raise_for_status.return_value = None
        mock_get.return_value.json.return_value = [{"lat": "50.4501", "lon": "30.5234"}]

        first = GeocodingService.geocode_city("Київ")
        second = GeocodingService.geocode_city("Київ")
        self.assertEqual(first, (50.4501, 30.5234))
        self.assertEqual(second, (50.4501, 30.5234))
        self.assertEqual(mock_get.call_count, 1)

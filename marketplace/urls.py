"""URL-маршрути застосунку marketplace (HTML-сторінки + REST API)."""
from django.urls import path

from marketplace import api_views, web_views

urlpatterns = [
    # HTML інтерфейс (Python Django Templates + HTML/CSS)
    path("", web_views.home_view, name="home"),
    path("listings/<int:listing_id>/", web_views.listing_detail_view, name="listing-detail-page"),
    path("seller/", web_views.seller_dashboard_view, name="seller-dashboard"),
    path("favorites/", web_views.favorites_view, name="favorites-page"),
    path("login/", web_views.auth_page_view, name="auth-page"),
    # REST API — Автентифікація (Етап 5 і 7)
    path("api/auth/register", api_views.RegisterView.as_view(), name="api-register"),
    path("api/auth/login", api_views.LoginView.as_view(), name="api-login"),
    path("api/auth/refresh", api_views.RefreshTokenView.as_view(), name="api-refresh"),
    path("api/auth/logout", api_views.LogoutView.as_view(), name="api-logout"),
    path("api/auth/me", api_views.MeView.as_view(), name="api-me"),
    path("api/auth/oauth/google/login", api_views.GoogleOAuthLoginView.as_view(), name="api-oauth-login"),
    path("api/auth/oauth/google/callback", api_views.GoogleOAuthCallbackView.as_view(), name="api-oauth-callback"),
    # REST API — Категорії (Етап 2 і 6)
    path("api/categories", api_views.CategoryListCreateView.as_view(), name="api-category-list"),
    path("api/categories/<int:category_id>", api_views.CategoryDetailView.as_view(), name="api-category-detail"),
    # REST API — Оголошення та файли (Етапи 2, 3, 4, 6)
    path("api/listings", api_views.ListingListCreateView.as_view(), name="api-listing-list"),
    path("api/listings/<int:listing_id>", api_views.ListingDetailView.as_view(), name="api-listing-detail"),
    path("api/listings/<int:listing_id>/moderate", api_views.ListingModerationView.as_view(), name="api-listing-moderate"),
    path("api/listings/<int:listing_id>/image", api_views.ListingImageView.as_view(), name="api-listing-image"),
    # REST API — Обране, чат і фонові задачі
    path("api/favorites", api_views.FavoriteListCreateView.as_view(), name="api-favorite-list"),
    path("api/favorites/<int:listing_id>", api_views.FavoriteDeleteView.as_view(), name="api-favorite-delete"),
    path("api/listings/<int:listing_id>/messages", api_views.ListingMessageListCreateView.as_view(), name="api-listing-messages"),
    path("api/jobs/<str:job_id>", api_views.BackgroundJobStatusView.as_view(), name="api-job-status"),
]

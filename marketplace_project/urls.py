"""Маршрутизація Django-проєкту: HTML-сторінки, REST API та OpenAPI Swagger."""
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

from marketplace.api_views import HealthCheckView

urlpatterns = [
    # Етап 1: службова перевірка стану
    path("health", HealthCheckView.as_view(), name="health-check"),
    # Етап 3: OpenAPI / Swagger UI документація
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    # Основні маршрути застосунку (HTML + API)
    path("", include("marketplace.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

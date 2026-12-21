"""
HTML-контролери Django (Rozetka-style інтерфейс на чистому HTML та CSS).
Форми захищені стандартним CSRF-токеном Django (Етап 6).
"""
from django.conf import settings
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from marketplace.models import ListingStatus
from marketplace.repositories import CategoryRepository, ListingRepository, MessageRepository


def home_view(request):
    category_slug = request.GET.get("category", "").strip() or None
    search_query = request.GET.get("q", "").strip() or None
    sort_by = request.GET.get("sort", "-created_at").strip()
    page = request.GET.get("page", 1)

    categories = CategoryRepository.list_all()
    listings_qs = ListingRepository.list_filtered(
        category_slug=category_slug,
        search_query=search_query,
        status=ListingStatus.ACTIVE,
        sort_by=sort_by,
    )
    paginator = Paginator(listings_qs, 9)
    page_obj = paginator.get_page(page)

    return render(
        request,
        "marketplace/index.html",
        {
            "categories": categories,
            "page_obj": page_obj,
            "active_category": category_slug,
            "search_query": search_query or "",
            "sort_by": sort_by,
        },
    )


def listing_detail_view(request, listing_id: int):
    listing = get_object_or_404(ListingRepository.list_filtered(), pk=listing_id)
    messages_list = MessageRepository.list_for_listing(listing.id)
    return render(
        request,
        "marketplace/listing_detail.html",
        {
            "listing": listing,
            "messages_list": messages_list,
        },
    )


def favorites_view(request):
    return render(request, "marketplace/favorites.html")


def seller_dashboard_view(request):
    categories = CategoryRepository.list_all()
    recent_listings = ListingRepository.list_filtered()[:12]
    return render(
        request,
        "marketplace/seller_dashboard.html",
        {
            "categories": categories,
            "listings": recent_listings,
            "max_upload_image_mb": settings.MAX_UPLOAD_IMAGE_MB,
        },
    )


def auth_page_view(request):
    if request.method == "POST":
        return redirect("home")
    return render(request, "marketplace/auth.html")

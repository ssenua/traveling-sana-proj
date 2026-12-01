from django.contrib import admin

from .models import (
    Booking,
    Category,
    Departure,
    DiscountCode,
    Itinerary,
    ItineraryStop,
    Place,
    Review,
    SeasonalPrice,
    Tour,
    WishlistItem,
)


class DepartureInline(admin.TabularInline):
    model = Departure
    extra = 0


class SeasonalPriceInline(admin.TabularInline):
    model = SeasonalPrice
    extra = 0


class ItineraryStopInline(admin.TabularInline):
    model = ItineraryStop
    extra = 0


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    search_fields = ['name']


@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin):
    list_display = ['name', 'city', 'category']
    list_filter = ['category']
    search_fields = ['name', 'city']


@admin.register(Tour)
class TourAdmin(admin.ModelAdmin):
    list_display = ['title', 'place', 'agency', 'base_price', 'season', 'is_approved', 'is_active']
    list_filter = ['is_approved', 'is_active', 'season']
    search_fields = ['title', 'place__name', 'place__city']
    inlines = [DepartureInline, SeasonalPriceInline]
    actions = ['approve_tours']

    @admin.action(description='Approve selected tours')
    def approve_tours(self, request, queryset):
        queryset.update(is_approved=True)


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'departure', 'people_count', 'total_price', 'status', 'created_at']
    list_filter = ['status']


@admin.register(DiscountCode)
class DiscountCodeAdmin(admin.ModelAdmin):
    list_display = ['code', 'percent', 'fixed_amount', 'expires_at', 'used_count', 'max_uses', 'is_active']


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ['tour', 'user', 'rating', 'created_at']
    list_filter = ['rating']


@admin.register(WishlistItem)
class WishlistItemAdmin(admin.ModelAdmin):
    list_display = ['user', 'place', 'added_at']


@admin.register(Itinerary)
class ItineraryAdmin(admin.ModelAdmin):
    list_display = ['title', 'user', 'created_at']
    inlines = [ItineraryStopInline]

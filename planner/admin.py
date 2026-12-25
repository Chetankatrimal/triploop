from django.contrib import admin

from .models import Follow, PlaceCache, Stop, SuggestedPlace, Trip, UserProfile


class StopInline(admin.TabularInline):
    model = Stop
    extra = 0
    ordering = ("optimized_order",)


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    list_display = ("title", "destination", "owner", "travel_mode", "total_km", "is_public", "created_at")
    list_filter = ("destination", "is_public", "travel_mode")
    search_fields = ("title", "hotel_name", "owner__username")
    inlines = [StopInline]


@admin.register(SuggestedPlace)
class SuggestedPlaceAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "zone", "category", "is_stay_suggestion")
    list_filter = ("city", "is_stay_suggestion", "category")
    search_fields = ("name", "city", "zone")


admin.site.register(UserProfile)
admin.site.register(Follow)
admin.site.register(PlaceCache)

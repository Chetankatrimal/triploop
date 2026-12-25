import uuid

from django.contrib.auth.models import User
from django.db import models
from django.utils.text import slugify


class UserProfile(models.Model):
    """Extra profile details for every user account."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    bio = models.CharField(max_length=220, blank=True, default="")
    home_city = models.CharField(max_length=80, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"@{self.user.username}"

    @property
    def followers_count(self):
        return self.user.followers_set.count()

    @property
    def following_count(self):
        return self.user.following_set.count()


class Follow(models.Model):
    """Directed follow relationship: follower follows following."""
    follower = models.ForeignKey(User, on_delete=models.CASCADE, related_name="following_set")
    following = models.ForeignKey(User, on_delete=models.CASCADE, related_name="followers_set")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["follower", "following"], name="unique_follow"),
            models.CheckConstraint(
                condition=~models.Q(follower=models.F("following")),
                name="prevent_self_follow",
            ),
        ]

    def __str__(self):
        return f"{self.follower.username} -> {self.following.username}"


class SuggestedPlace(models.Model):
    """Curated popular tourist spots so users do not have to search manually."""
    CITY_CHOICES = [
        ("Goa", "Goa"),
        ("Gokarna", "Gokarna"),
        ("Hampi", "Hampi"),
    ]
    city = models.CharField(max_length=60, choices=CITY_CHOICES, db_index=True)
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=40, default="Attraction")
    zone = models.CharField(max_length=40, blank=True, default="")
    is_stay_suggestion = models.BooleanField(default=False)
    latitude = models.FloatField()
    longitude = models.FloatField()
    short_note = models.CharField(max_length=180, blank=True, default="")

    class Meta:
        ordering = ["city", "-is_stay_suggestion", "zone", "name"]
        unique_together = ("city", "name")

    def __str__(self):
        return f"{self.name} ({self.city})"


class PlaceCache(models.Model):
    """Caches geocoded lookups so we never hit external APIs twice for the same place."""
    query_key = models.CharField(max_length=200, unique=True, db_index=True)
    display_name = models.CharField(max_length=220)
    latitude = models.FloatField()
    longitude = models.FloatField()
    source = models.CharField(max_length=30, default="nominatim")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.display_name} ({self.latitude:.4f}, {self.longitude:.4f})"


class Trip(models.Model):
    """A saved round-trip cycle chain starting and ending at the user's hotel/stay."""
    MODE_CHOICES = [
        ("bike", "Scooty / Bike"),
        ("car", "Car / Taxi"),
    ]

    owner = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="trips"
    )
    title = models.CharField(max_length=140)
    slug = models.SlugField(max_length=160, unique=True, blank=True)
    destination = models.CharField(max_length=60, default="Goa", db_index=True)
    description = models.TextField(blank=True, default="")

    hotel_name = models.CharField(max_length=160)
    hotel_lat = models.FloatField()
    hotel_lng = models.FloatField()

    travel_mode = models.CharField(max_length=12, choices=MODE_CHOICES, default="bike")
    total_km = models.FloatField(default=0.0)
    total_minutes = models.IntegerField(default=0)
    original_km = models.FloatField(default=0.0)
    original_minutes = models.IntegerField(default=0)
    solver_used = models.CharField(max_length=60, default="haversine-ortools")

    is_public = models.BooleanField(default=False, db_index=True)
    views_count = models.PositiveIntegerField(default=0)
    clones_count = models.PositiveIntegerField(default=0)
    cloned_from = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="clones"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:50] or "trip-loop"
            self.slug = f"{base}-{uuid.uuid4().hex[:6]}"
        super().save(*args, **kwargs)

    @property
    def km_saved(self):
        return round(max(0.0, self.original_km - self.total_km), 1)

    @property
    def minutes_saved(self):
        return max(0, self.original_minutes - self.total_minutes)

    @property
    def estimated_fuel_inr(self):
        # Rough illustrative estimate for student trip budgeting:
        # Scooty/bike ~45 km/L, Car ~15 km/L, Petrol ~₹102/L
        mileage = 45.0 if self.travel_mode == "bike" else 15.0
        petrol_price = 102.0
        return round((self.total_km / mileage) * petrol_price)

    def __str__(self):
        return f"{self.title} ({self.destination})"


class Stop(models.Model):
    """A destination stop inside a Trip, storing both original and optimized order."""
    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name="stops")
    name = models.CharField(max_length=160)
    latitude = models.FloatField()
    longitude = models.FloatField()
    original_order = models.PositiveIntegerField(default=1)
    optimized_order = models.PositiveIntegerField(default=1)
    leg_km_from_prev = models.FloatField(default=0.0)
    leg_minutes_from_prev = models.IntegerField(default=0)

    class Meta:
        ordering = ["optimized_order"]

    def __str__(self):
        return f"{self.optimized_order}. {self.name}"

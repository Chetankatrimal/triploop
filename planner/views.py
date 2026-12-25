import json

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Count, F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from .forms import ProfileForm, SignUpForm
from .geocoding import lookup_place
from .models import Follow, Stop, SuggestedPlace, Trip, UserProfile
from .optimizer import build_google_maps_links, optimize_cycle


def _serialize_suggestions():
    """Group curated popular places by city for quick-tap UI chips."""
    grouped = {}
    for p in SuggestedPlace.objects.all():
        grouped.setdefault(p.city, []).append(
            {
                "id": p.id,
                "name": p.name,
                "category": p.category,
                "zone": p.zone,
                "is_stay": p.is_stay_suggestion,
                "lat": p.latitude,
                "lng": p.longitude,
                "note": p.short_note,
            }
        )
    return grouped


def home(request):
    """Main one-screen TripLoop builder with interactive Leaflet map & quick-add chips."""
    suggestions = _serialize_suggestions()
    clone_slug = request.GET.get("clone", "").strip()
    preload_trip = None
    if clone_slug:
        src = Trip.objects.filter(slug=clone_slug).prefetch_related("stops").first()
        if src and (src.is_public or (request.user.is_authenticated and src.owner == request.user)):
            preload_trip = {
                "title": f"{src.title} (Copy)",
                "destination": src.destination,
                "travel_mode": src.travel_mode,
                "hotel": {"name": src.hotel_name, "lat": src.hotel_lat, "lng": src.hotel_lng},
                "stops": [
                    {"name": s.name, "lat": s.latitude, "lng": s.longitude}
                    for s in src.stops.all().order_by("optimized_order")
                ],
            }

    recent_public = (
        Trip.objects.filter(is_public=True)
        .select_related("owner")
        .annotate(stop_count=Count("stops"))[:4]
    )

    return render(
        request,
        "planner/home.html",
        {
            "suggestions_json": json.dumps(suggestions),
            "preload_trip_json": json.dumps(preload_trip),
            "cities": list(suggestions.keys()) or ["Goa", "Gokarna", "Hampi"],
            "recent_public": recent_public,
        },
    )


@require_GET
def api_search_place(request):
    """Manual place search endpoint backed by curated table -> DB cache -> ORS/Nominatim."""
    q = request.GET.get("q", "").strip()
    city = request.GET.get("city", "").strip()
    if len(q) < 2:
        return JsonResponse({"results": []})
    results = lookup_place(q, city_hint=city)
    return JsonResponse({"results": results})


@require_POST
def api_optimize_loop(request):
    """Optimize a round-trip cycle chain (Hotel -> Stops -> Hotel) and return JSON."""
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid JSON request."}, status=400)

    hotel = payload.get("hotel")
    stops = payload.get("stops") or []
    travel_mode = payload.get("travel_mode", "bike")
    if travel_mode not in ("bike", "car"):
        travel_mode = "bike"

    if not hotel or "lat" not in hotel or "lng" not in hotel:
        return JsonResponse({"error": "Please select a hotel or stay location first."}, status=400)
    if len(stops) < 2:
        return JsonResponse({"error": "Please add at least 2 places to visit."}, status=400)
    if len(stops) > 20:
        return JsonResponse({"error": "Please keep the loop to 20 stops or fewer."}, status=400)

    try:
        hotel_clean = {
            "name": str(hotel.get("name", "Your Stay")).strip()[:160] or "Your Stay",
            "lat": float(hotel["lat"]),
            "lng": float(hotel["lng"]),
        }
        stops_clean = [
            {
                "name": str(s.get("name", f"Stop {i + 1}")).strip()[:160] or f"Stop {i + 1}",
                "lat": float(s["lat"]),
                "lng": float(s["lng"]),
            }
            for i, s in enumerate(stops)
        ]
    except (TypeError, ValueError, KeyError):
        return JsonResponse({"error": "Each stop must have valid name, lat, and lng values."}, status=400)

    result = optimize_cycle(hotel_clean, stops_clean, travel_mode=travel_mode)
    return JsonResponse(result)


@require_POST
def api_save_trip(request):
    """Save an optimized trip loop to the database (requires login for ownership/publishing)."""
    if not request.user.is_authenticated:
        return JsonResponse(
            {"error": "Please log in or sign up to save and publish trips.", "login_url": reverse("login")},
            status=401,
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid JSON request."}, status=400)

    title = str(payload.get("title", "")).strip()[:140]
    destination = str(payload.get("destination", "Goa")).strip()[:60] or "Goa"
    description = str(payload.get("description", "")).strip()[:600]
    travel_mode = payload.get("travel_mode", "bike")
    if travel_mode not in ("bike", "car"):
        travel_mode = "bike"
    is_public = bool(payload.get("is_public", False))
    hotel = payload.get("hotel")
    stops = payload.get("stops") or []

    if not title:
        title = f"{destination} {len(stops)}-Stop Loop"
    if not hotel or len(stops) < 2 or len(stops) > 20:
        return JsonResponse({"error": "Provide a hotel and 2 to 20 stops before saving."}, status=400)

    try:
        hotel_clean = {
            "name": str(hotel.get("name", "Your Stay")).strip()[:160],
            "lat": float(hotel["lat"]),
            "lng": float(hotel["lng"]),
        }
        stops_clean = [
            {"name": str(s["name"]).strip()[:160], "lat": float(s["lat"]), "lng": float(s["lng"])}
            for s in stops
        ]
    except (TypeError, ValueError, KeyError):
        return JsonResponse({"error": "Invalid coordinates in trip payload."}, status=400)

    result = optimize_cycle(hotel_clean, stops_clean, travel_mode=travel_mode)

    trip = Trip.objects.create(
        owner=request.user,
        title=title,
        destination=destination,
        description=description,
        hotel_name=hotel_clean["name"],
        hotel_lat=hotel_clean["lat"],
        hotel_lng=hotel_clean["lng"],
        travel_mode=travel_mode,
        total_km=result["total_km"],
        total_minutes=result["total_minutes"],
        original_km=result["original_km"],
        original_minutes=result["original_minutes"],
        solver_used=result["solver_used"],
        is_public=is_public,
    )

    Stop.objects.bulk_create(
        [
            Stop(
                trip=trip,
                name=s["name"],
                latitude=s["lat"],
                longitude=s["lng"],
                original_order=s["original_order"],
                optimized_order=s["optimized_order"],
                leg_km_from_prev=s["leg_km_from_prev"],
                leg_minutes_from_prev=s["leg_minutes_from_prev"],
            )
            for s in result["ordered_stops"]
        ]
    )

    return JsonResponse({"slug": trip.slug, "url": reverse("trip_detail", args=[trip.slug])})


def trip_detail(request, slug):
    """Display a saved or public trip loop with map, Google Maps links, share & publish actions."""
    trip = get_object_or_404(Trip.objects.select_related("owner", "cloned_from"), slug=slug)
    is_owner = request.user.is_authenticated and trip.owner_id == request.user.id

    if not trip.is_public and not is_owner:
        messages.error(request, "This trip is private.")
        return redirect("explore")

    Trip.objects.filter(pk=trip.pk).update(views_count=F("views_count") + 1)

    stops = list(trip.stops.all().order_by("optimized_order"))
    hotel_dict = {"name": trip.hotel_name, "lat": trip.hotel_lat, "lng": trip.hotel_lng}
    stops_dicts = [{"name": s.name, "lat": s.latitude, "lng": s.longitude} for s in stops]
    gmaps_links = build_google_maps_links(hotel_dict, stops_dicts, travel_mode=trip.travel_mode)

    is_following_owner = False
    if request.user.is_authenticated and trip.owner and not is_owner:
        is_following_owner = Follow.objects.filter(follower=request.user, following=trip.owner).exists()

    map_data = {
        "hotel": hotel_dict,
        "stops": [
            {
                "name": s.name,
                "lat": s.latitude,
                "lng": s.longitude,
                "order": s.optimized_order,
                "leg_km": s.leg_km_from_prev,
                "leg_min": s.leg_minutes_from_prev,
            }
            for s in stops
        ],
    }

    share_url = request.build_absolute_uri(reverse("trip_detail", args=[trip.slug]))

    return render(
        request,
        "planner/trip_detail.html",
        {
            "trip": trip,
            "stops": stops,
            "is_owner": is_owner,
            "is_following_owner": is_following_owner,
            "gmaps_links": gmaps_links,
            "map_data_json": json.dumps(map_data),
            "share_url": share_url,
        },
    )


@login_required
@require_POST
def toggle_publish_trip(request, slug):
    """Owner can publish or unpublish a trip to the public Explore feed."""
    trip = get_object_or_404(Trip, slug=slug, owner=request.user)
    trip.is_public = not trip.is_public
    trip.save(update_fields=["is_public"])
    state = "published publicly" if trip.is_public else "set to private"
    messages.success(request, f'"{trip.title}" is now {state}.')
    return redirect("trip_detail", slug=trip.slug)


@login_required
@require_POST
def delete_trip(request, slug):
    """Owner can delete one of their trips."""
    trip = get_object_or_404(Trip, slug=slug, owner=request.user)
    title = trip.title
    trip.delete()
    messages.success(request, f'Deleted "{title}".')
    return redirect("my_trips")


@login_required
@require_POST
def clone_trip(request, slug):
    """Copy someone's public trip into the user's own account so they can customize it."""
    src = get_object_or_404(Trip.objects.prefetch_related("stops"), slug=slug)
    if not src.is_public and src.owner_id != request.user.id:
        messages.error(request, "You cannot clone a private trip.")
        return redirect("explore")

    copy = Trip.objects.create(
        owner=request.user,
        title=f"{src.title} (Copy)",
        destination=src.destination,
        description=src.description,
        hotel_name=src.hotel_name,
        hotel_lat=src.hotel_lat,
        hotel_lng=src.hotel_lng,
        travel_mode=src.travel_mode,
        total_km=src.total_km,
        total_minutes=src.total_minutes,
        original_km=src.original_km,
        original_minutes=src.original_minutes,
        solver_used=src.solver_used,
        is_public=False,
        cloned_from=src,
    )
    Stop.objects.bulk_create(
        [
            Stop(
                trip=copy,
                name=s.name,
                latitude=s.latitude,
                longitude=s.longitude,
                original_order=s.original_order,
                optimized_order=s.optimized_order,
                leg_km_from_prev=s.leg_km_from_prev,
                leg_minutes_from_prev=s.leg_minutes_from_prev,
            )
            for s in src.stops.all()
        ]
    )
    Trip.objects.filter(pk=src.pk).update(clones_count=F("clones_count") + 1)
    messages.success(request, "Trip copied to your account! You can publish or customize it anytime.")
    return redirect("trip_detail", slug=copy.slug)


def explore(request):
    """Public community feed of published trips with search and city filter."""
    q = request.GET.get("q", "").strip()
    city = request.GET.get("city", "").strip()

    trips = (
        Trip.objects.filter(is_public=True)
        .select_related("owner")
        .annotate(stop_count=Count("stops"))
    )
    if city:
        trips = trips.filter(destination__iexact=city)
    if q:
        trips = trips.filter(
            Q(title__icontains=q)
            | Q(destination__icontains=q)
            | Q(hotel_name__icontains=q)
            | Q(owner__username__icontains=q)
        )

    destinations = (
        Trip.objects.filter(is_public=True)
        .values_list("destination", flat=True)
        .distinct()
        .order_by("destination")
    )

    return render(
        request,
        "planner/explore.html",
        {"trips": trips, "query": q, "selected_city": city, "destinations": destinations},
    )


@login_required
def my_trips(request):
    """User's saved trips plus published trips from travelers they follow."""
    own_trips = (
        Trip.objects.filter(owner=request.user)
        .annotate(stop_count=Count("stops"))
        .order_by("-created_at")
    )
    following_ids = Follow.objects.filter(follower=request.user).values_list("following_id", flat=True)
    following_trips = (
        Trip.objects.filter(owner_id__in=following_ids, is_public=True)
        .select_related("owner")
        .annotate(stop_count=Count("stops"))
        .order_by("-created_at")[:20]
    )
    return render(
        request,
        "planner/my_trips.html",
        {"own_trips": own_trips, "following_trips": following_trips},
    )


def people(request):
    """Search travelers and follow/unfollow them."""
    q = request.GET.get("q", "").strip()
    users = (
        User.objects.select_related("profile")
        .annotate(
            public_trips_count=Count("trips", filter=Q(trips__is_public=True), distinct=True),
            followers_num=Count("followers_set", distinct=True),
        )
        .order_by("-followers_num", "username")
    )
    if q:
        users = users.filter(
            Q(username__icontains=q)
            | Q(first_name__icontains=q)
            | Q(profile__home_city__icontains=q)
        )

    following_ids = set()
    if request.user.is_authenticated:
        following_ids = set(
            Follow.objects.filter(follower=request.user).values_list("following_id", flat=True)
        )

    return render(
        request,
        "planner/people.html",
        {"users": users, "query": q, "following_ids": following_ids},
    )


def profile_view(request, username):
    """Public profile page showing follower stats and published trips."""
    target_user = get_object_or_404(User.objects.select_related("profile"), username=username)
    profile, _ = UserProfile.objects.get_or_create(user=target_user)
    is_self = request.user.is_authenticated and request.user.id == target_user.id

    trips = target_user.trips.annotate(stop_count=Count("stops"))
    if not is_self:
        trips = trips.filter(is_public=True)

    is_following = False
    if request.user.is_authenticated and not is_self:
        is_following = Follow.objects.filter(follower=request.user, following=target_user).exists()

    profile_form = None
    if is_self:
        if request.method == "POST":
            profile_form = ProfileForm(request.POST, instance=profile)
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "Profile updated.")
                return redirect("profile", username=target_user.username)
        else:
            profile_form = ProfileForm(instance=profile)

    return render(
        request,
        "planner/profile.html",
        {
            "target_user": target_user,
            "profile": profile,
            "trips": trips,
            "is_self": is_self,
            "is_following": is_following,
            "followers_count": target_user.followers_set.count(),
            "following_count": target_user.following_set.count(),
            "profile_form": profile_form,
        },
    )


@login_required
@require_POST
def toggle_follow(request, username):
    """Follow or unfollow a traveler."""
    target = get_object_or_404(User, username=username)
    if target.id == request.user.id:
        messages.error(request, "You cannot follow yourself.")
        return redirect("profile", username=username)

    existing = Follow.objects.filter(follower=request.user, following=target)
    if existing.exists():
        existing.delete()
        now_following = False
        msg = f"Unfollowed @{target.username}."
    else:
        Follow.objects.create(follower=request.user, following=target)
        now_following = True
        msg = f"Now following @{target.username}!"

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse(
            {
                "following": now_following,
                "followers_count": target.followers_set.count(),
            }
        )

    messages.success(request, msg)
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or reverse("people")
    return redirect(next_url)


def signup_view(request):
    """Register a new traveler account and log them in."""
    if request.user.is_authenticated:
        return redirect("home")

    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            home_city = form.cleaned_data.get("home_city", "").strip()
            if home_city:
                profile, _ = UserProfile.objects.get_or_create(user=user)
                profile.home_city = home_city
                profile.save(update_fields=["home_city"])
            login(request, user)
            messages.success(request, f"Welcome to TripLoop, @{user.username}!")
            return redirect("home")
    else:
        form = SignUpForm()

    return render(request, "registration/signup.html", {"form": form})

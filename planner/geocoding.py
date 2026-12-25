"""
Geocoding helper for manual user-triggered place search.

Priority order (respects free API rules and caches everything in DB):
1. Curated SuggestedPlace table (0 API calls!)
2. PlaceCache table (0 API calls!)
3. OpenRouteService Geocoding API (if ORS_API_KEY is set)
4. Nominatim single manual search (strictly manual click/enter — never autocomplete!)
   with a proper custom User-Agent header per OSMF usage policy.
"""
import requests
from django.conf import settings

from .models import PlaceCache, SuggestedPlace


def lookup_place(query, city_hint=""):
    """Look up a single place name and return a list of up to 5 candidate dicts."""
    clean_q = (query or "").strip()
    if len(clean_q) < 2:
        return []

    results = []
    seen = set()

    # 1. Check curated local suggestions first
    qs = SuggestedPlace.objects.filter(name__icontains=clean_q)
    if city_hint:
        qs_city = qs.filter(city__iexact=city_hint)
        if qs_city.exists():
            qs = qs_city
    for p in qs[:5]:
        key = (round(p.latitude, 4), round(p.longitude, 4))
        seen.add(key)
        results.append(
            {
                "name": p.name,
                "subtitle": f"{p.zone + ', ' if p.zone else ''}{p.city} • {p.category}",
                "lat": p.latitude,
                "lng": p.longitude,
                "source": "curated",
            }
        )

    if len(results) >= 3:
        return results

    # 2. Check database cache
    cache_key = f"{clean_q.lower()}|{city_hint.lower()}"
    cached = PlaceCache.objects.filter(query_key=cache_key).first()
    if cached:
        key = (round(cached.latitude, 4), round(cached.longitude, 4))
        if key not in seen:
            results.append(
                {
                    "name": clean_q.title(),
                    "subtitle": cached.display_name,
                    "lat": cached.latitude,
                    "lng": cached.longitude,
                    "source": "cache",
                }
            )
        return results

    search_text = f"{clean_q}, {city_hint}, India" if city_hint else f"{clean_q}, India"

    # 3. Try OpenRouteService Geocoding if key exists
    ors_key = getattr(settings, "ORS_API_KEY", "").strip()
    if ors_key:
        try:
            r = requests.get(
                "https://api.openrouteservice.org/geocode/search",
                params={"api_key": ors_key, "text": search_text, "boundary.country": "IN", "size": 5},
                timeout=6,
            )
            if r.status_code == 200:
                feats = r.json().get("features", [])
                for f in feats:
                    lng, lat = f["geometry"]["coordinates"]
                    label = f["properties"].get("label") or clean_q
                    name = f["properties"].get("name") or clean_q
                    key = (round(lat, 4), round(lng, 4))
                    if key not in seen:
                        seen.add(key)
                        results.append(
                            {"name": name, "subtitle": label, "lat": lat, "lng": lng, "source": "ors"}
                        )
                if results:
                    first = results[0]
                    PlaceCache.objects.get_or_create(
                        query_key=cache_key,
                        defaults={
                            "display_name": first["subtitle"][:220],
                            "latitude": first["lat"],
                            "longitude": first["lng"],
                            "source": "ors",
                        },
                    )
                    return results[:5]
        except requests.RequestException:
            pass

    # 4. Respectful single manual Nominatim search (NOT for keystroke autocomplete)
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": search_text, "format": "json", "limit": 5, "countrycodes": "in"},
            headers={"User-Agent": getattr(settings, "APP_USER_AGENT", "TripLoopStudentMVP/1.0")},
            timeout=6,
        )
        if r.status_code == 200:
            items = r.json()
            for item in items:
                lat = float(item["lat"])
                lng = float(item["lon"])
                display = item.get("display_name", clean_q)
                short_name = item.get("name") or display.split(",")[0].strip()
                key = (round(lat, 4), round(lng, 4))
                if key not in seen:
                    seen.add(key)
                    results.append(
                        {"name": short_name, "subtitle": display, "lat": lat, "lng": lng, "source": "nominatim"}
                    )
            if items:
                PlaceCache.objects.get_or_create(
                    query_key=cache_key,
                    defaults={
                        "display_name": items[0].get("display_name", clean_q)[:220],
                        "latitude": float(items[0]["lat"]),
                        "longitude": float(items[0]["lon"]),
                        "source": "nominatim",
                    },
                )
    except requests.RequestException:
        pass

    return results[:5]

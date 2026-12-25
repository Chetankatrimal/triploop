from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from planner.models import Follow, Stop, SuggestedPlace, Trip, UserProfile
from planner.optimizer import optimize_cycle


PLACES = [
    # --- GOA (North + South) ---
    ("Goa", "Baga Beach", "Stay / Beach", "North Goa", True, 15.5553, 73.7517, "Popular lively stay hub in North Goa"),
    ("Goa", "Calangute Beach", "Stay / Beach", "North Goa", True, 15.5440, 73.7553, "Central North Goa beach close to Baga"),
    ("Goa", "Panaji (Panjim)", "Stay / City", "Central Goa", True, 15.4909, 73.8278, "Easy base for both North and South Goa"),
    ("Goa", "Anjuna Beach", "Beach", "North Goa", False, 15.5736, 73.7412, "Rocky coast, cafes, and sunset views"),
    ("Goa", "Vagator Beach", "Beach", "North Goa", False, 15.5983, 73.7440, "Dramatic red cliffs and relaxed beach vibes"),
    ("Goa", "Chapora Fort", "Fort", "North Goa", False, 15.6061, 73.7364, "Famous Dil Chahta Hai sunset fort"),
    ("Goa", "Fort Aguada", "Fort", "North Goa", False, 15.4922, 73.7737, "17th-century sea fort and lighthouse"),
    ("Goa", "Candolim Beach", "Beach", "North Goa", False, 15.5181, 73.7626, "Cleaner, calmer stretch near Fort Aguada"),
    ("Goa", "Arambol Beach", "Beach", "North Goa", False, 15.6869, 73.7045, "Far north backpacker beach and sweet lake"),
    ("Goa", "Morjim Beach", "Beach", "North Goa", False, 15.6317, 73.7336, "Peaceful olive ridley turtle beach"),
    ("Goa", "Basilica of Bom Jesus", "Heritage", "Old Goa", False, 15.5009, 73.9116, "UNESCO heritage church in Old Goa"),
    ("Goa", "Fontainhas Latin Quarter", "Heritage", "Central Goa", False, 15.4981, 73.8317, "Colorful Portuguese streets in Panaji"),
    ("Goa", "Dona Paula Viewpoint", "Viewpoint", "Central Goa", False, 15.4526, 73.8038, "Sea viewpoint where two rivers meet"),
    ("Goa", "Colva Beach", "Beach", "South Goa", False, 15.2793, 73.9118, "Long white-sand beach in South Goa"),
    ("Goa", "Palolem Beach", "Beach", "South Goa", True, 15.0100, 74.0232, "Crescent-shaped South Goa beach hub"),

    # --- GOKARNA ---
    ("Gokarna", "Gokarna Main Town", "Stay / Town", "Town", True, 14.5479, 74.3188, "Central stay near temple and bus stand"),
    ("Gokarna", "Kudle Beach", "Stay / Beach", "Coast", True, 14.5284, 74.3127, "Sunset beach popular with student groups"),
    ("Gokarna", "Om Beach", "Beach", "Coast", False, 14.5194, 74.3224, "Iconic Om-shaped shoreline and cafes"),
    ("Gokarna", "Half Moon Beach", "Beach", "Coast", False, 14.5122, 74.3318, "Quiet cove reached by trek or boat"),
    ("Gokarna", "Paradise Beach", "Beach", "Coast", False, 14.5064, 74.3396, "Scenic southernmost trek beach"),
    ("Gokarna", "Mahabaleshwar Temple", "Heritage", "Town", False, 14.5438, 74.3156, "Historic coastal temple in Gokarna"),
    ("Gokarna", "Mirjan Fort", "Fort", "Outskirts", False, 14.4872, 74.4167, "Green mossy laterite fort ~22 km away"),
    ("Gokarna", "Yana Caves", "Nature", "Hills", False, 14.5889, 74.5656, "Giant black limestone rock formations"),

    # --- HAMPI ---
    ("Hampi", "Hampi Bazaar Stay Area", "Stay / Town", "Core", True, 15.3350, 76.4600, "Walkable base near Virupaksha Temple"),
    ("Hampi", "Hospet Town (Stay Hub)", "Stay / City", "Hospet", True, 15.2689, 76.3909, "Budget hotels & railway junction ~13 km away"),
    ("Hampi", "Virupaksha Temple", "Heritage", "Core", False, 15.3350, 76.4590, "Ancient active temple and gateway tower"),
    ("Hampi", "Vittala Temple (Stone Chariot)", "Heritage", "East", False, 15.3419, 76.4750, "Iconic stone chariot & musical pillars"),
    ("Hampi", "Lotus Mahal", "Heritage", "Royal", False, 15.3208, 76.4706, "Indo-Islamic royal pavilion"),
    ("Hampi", "Elephant Stables", "Heritage", "Royal", False, 15.3220, 76.4716, "Grand vaulted royal elephant chambers"),
    ("Hampi", "Matanga Hill", "Viewpoint", "Core", False, 15.3335, 76.4651, "Top sunrise & sunset ridge view"),
    ("Hampi", "Hemakuta Hill", "Viewpoint", "Core", False, 15.3324, 76.4596, "Sunset ruins right beside the bazaar"),
    ("Hampi", "Queen's Bath", "Heritage", "Royal", False, 15.3114, 76.4711, "Ornate sunken royal bathhouse"),
    ("Hampi", "Anjanadri Hill", "Viewpoint", "Across River", False, 15.3782, 76.4694, "Monkey Temple hill across Tungabhadra"),
]


class Command(BaseCommand):
    help = "Seed curated tourist spots (Goa, Gokarna, Hampi) and 2 sample public trips."

    def handle(self, *args, **options):
        created_count = 0
        for city, name, cat, zone, is_stay, lat, lng, note in PLACES:
            _, created = SuggestedPlace.objects.update_or_create(
                city=city,
                name=name,
                defaults={
                    "category": cat,
                    "zone": zone,
                    "is_stay_suggestion": is_stay,
                    "latitude": lat,
                    "longitude": lng,
                    "short_note": note,
                },
            )
            if created:
                created_count += 1

        # Create demo traveler accounts (only if missing)
        demo1, d1_new = User.objects.get_or_create(
            username="arjun_rides",
            defaults={"first_name": "Arjun", "email": "arjun@example.com"},
        )
        if d1_new:
            demo1.set_password("demo1234")
            demo1.save()
        UserProfile.objects.update_or_create(
            user=demo1,
            defaults={
                "home_city": "Dharwad-Hubballi",
                "bio": "Weekend scooty trips to Goa, Gokarna & Hampi on a student budget.",
            },
        )

        demo2, d2_new = User.objects.get_or_create(
            username="meera_roams",
            defaults={"first_name": "Meera", "email": "meera@example.com"},
        )
        if d2_new:
            demo2.set_password("demo1234")
            demo2.save()
        UserProfile.objects.update_or_create(
            user=demo2,
            defaults={
                "home_city": "Belagavi",
                "bio": "Heritage ruins, sunset viewpoints, and clean route loops.",
            },
        )

        Follow.objects.get_or_create(follower=demo1, following=demo2)

        # Seed sample public Goa trip (intentionally given in a messy order to show savings!)
        if not Trip.objects.filter(title="North Goa 2-Day Scooty Loop").exists():
            hotel = {"name": "Baga Beach", "lat": 15.5553, "lng": 73.7517}
            messy_stops = [
                {"name": "Chapora Fort", "lat": 15.6061, "lng": 73.7364},
                {"name": "Fort Aguada", "lat": 15.4922, "lng": 73.7737},
                {"name": "Vagator Beach", "lat": 15.5983, "lng": 73.7440},
                {"name": "Candolim Beach", "lat": 15.5181, "lng": 73.7626},
                {"name": "Anjuna Beach", "lat": 15.5736, "lng": 73.7412},
            ]
            res = optimize_cycle(hotel, messy_stops, travel_mode="bike")
            goa_trip = Trip.objects.create(
                owner=demo1,
                title="North Goa 2-Day Scooty Loop",
                destination="Goa",
                description="Clean round-trip starting from Baga Beach covering forts and sunset beaches without backtracking.",
                hotel_name=hotel["name"],
                hotel_lat=hotel["lat"],
                hotel_lng=hotel["lng"],
                travel_mode="bike",
                total_km=res["total_km"],
                total_minutes=res["total_minutes"],
                original_km=res["original_km"],
                original_minutes=res["original_minutes"],
                solver_used=res["solver_used"],
                is_public=True,
            )
            Stop.objects.bulk_create(
                [
                    Stop(
                        trip=goa_trip,
                        name=s["name"],
                        latitude=s["lat"],
                        longitude=s["lng"],
                        original_order=s["original_order"],
                        optimized_order=s["optimized_order"],
                        leg_km_from_prev=s["leg_km_from_prev"],
                        leg_minutes_from_prev=s["leg_minutes_from_prev"],
                    )
                    for s in res["ordered_stops"]
                ]
            )

        # Seed sample public Hampi trip
        if not Trip.objects.filter(title="Hampi Classic Ruins Cycle").exists():
            hotel = {"name": "Hampi Bazaar Stay Area", "lat": 15.3350, "lng": 76.4600}
            messy_stops = [
                {"name": "Queen's Bath", "lat": 15.3114, "lng": 76.4711},
                {"name": "Vittala Temple (Stone Chariot)", "lat": 15.3419, "lng": 76.4750},
                {"name": "Hemakuta Hill", "lat": 15.3324, "lng": 76.4596},
                {"name": "Elephant Stables", "lat": 15.3220, "lng": 76.4716},
                {"name": "Matanga Hill", "lat": 15.3335, "lng": 76.4651},
                {"name": "Lotus Mahal", "lat": 15.3208, "lng": 76.4706},
            ]
            res = optimize_cycle(hotel, messy_stops, travel_mode="bike")
            hampi_trip = Trip.objects.create(
                owner=demo2,
                title="Hampi Classic Ruins Cycle",
                destination="Hampi",
                description="Best sunrise-to-sunset heritage loop from Hampi Bazaar with zero criss-crossing.",
                hotel_name=hotel["name"],
                hotel_lat=hotel["lat"],
                hotel_lng=hotel["lng"],
                travel_mode="bike",
                total_km=res["total_km"],
                total_minutes=res["total_minutes"],
                original_km=res["original_km"],
                original_minutes=res["original_minutes"],
                solver_used=res["solver_used"],
                is_public=True,
            )
            Stop.objects.bulk_create(
                [
                    Stop(
                        trip=hampi_trip,
                        name=s["name"],
                        latitude=s["lat"],
                        longitude=s["lng"],
                        original_order=s["original_order"],
                        optimized_order=s["optimized_order"],
                        leg_km_from_prev=s["leg_km_from_prev"],
                        leg_minutes_from_prev=s["leg_minutes_from_prev"],
                    )
                    for s in res["ordered_stops"]
                ]
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(PLACES)} popular spots ({created_count} new) and demo public trips!"
            )
        )

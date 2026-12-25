import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from planner.models import Follow, Trip
from planner.optimizer import build_google_maps_links, optimize_cycle


class OptimizerTests(TestCase):
    def test_cycle_improves_or_matches_messy_goa_order(self):
        hotel = {"name": "Baga Beach", "lat": 15.5553, "lng": 73.7517}
        messy_stops = [
            {"name": "Chapora Fort", "lat": 15.6061, "lng": 73.7364},
            {"name": "Fort Aguada", "lat": 15.4922, "lng": 73.7737},
            {"name": "Vagator Beach", "lat": 15.5983, "lng": 73.7440},
            {"name": "Candolim Beach", "lat": 15.5181, "lng": 73.7626},
            {"name": "Anjuna Beach", "lat": 15.5736, "lng": 73.7412},
        ]
        res = optimize_cycle(hotel, messy_stops, travel_mode="bike")
        self.assertEqual(len(res["ordered_stops"]), 5)
        self.assertLess(res["total_km"], res["original_km"])
        self.assertGreater(res["km_saved"], 0)
        self.assertTrue(res["google_maps_links"])

    def test_google_maps_splits_over_nine_stops(self):
        hotel = {"name": "Hub", "lat": 15.55, "lng": 73.75}
        stops = [{"name": f"S{i}", "lat": 15.55 + i * 0.01, "lng": 73.75} for i in range(12)]
        links = build_google_maps_links(hotel, stops, travel_mode="bike")
        self.assertGreaterEqual(len(links), 2)

    def test_far_stop_warning(self):
        hotel = {"name": "Baga Beach", "lat": 15.5553, "lng": 73.7517}
        stops = [
            {"name": "Anjuna", "lat": 15.5736, "lng": 73.7412},
            {"name": "Palolem", "lat": 15.0100, "lng": 74.0232},
        ]
        res = optimize_cycle(hotel, stops)
        self.assertTrue(any("35 km" in w for w in res["warnings"]))


class SocialAndTripFlowTests(TestCase):
    def setUp(self):
        self.u1 = User.objects.create_user(username="chetan", password="password123")
        self.u2 = User.objects.create_user(username="riya", password="password123")

    def test_optimize_save_publish_clone_and_follow(self):
        self.client.login(username="chetan", password="password123")

        payload = {
            "title": "My Goa Loop",
            "destination": "Goa",
            "travel_mode": "bike",
            "is_public": True,
            "hotel": {"name": "Baga Beach", "lat": 15.5553, "lng": 73.7517},
            "stops": [
                {"name": "Chapora Fort", "lat": 15.6061, "lng": 73.7364},
                {"name": "Fort Aguada", "lat": 15.4922, "lng": 73.7737},
                {"name": "Anjuna Beach", "lat": 15.5736, "lng": 73.7412},
            ],
        }
        save_resp = self.client.post(
            reverse("api_save_trip"),
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(save_resp.status_code, 200)
        slug = save_resp.json()["slug"]
        trip = Trip.objects.get(slug=slug)
        self.assertTrue(trip.is_public)

        # Public explore page lists the trip
        explore_resp = self.client.get(reverse("explore"))
        self.assertContains(explore_resp, "My Goa Loop")

        # Toggle publish -> private
        self.client.post(reverse("toggle_publish_trip", args=[slug]))
        trip.refresh_from_db()
        self.assertFalse(trip.is_public)

        # Publish again so Riya can clone & follow Chetan
        self.client.post(reverse("toggle_publish_trip", args=[slug]))
        self.client.logout()
        self.client.login(username="riya", password="password123")

        follow_resp = self.client.post(reverse("toggle_follow", args=["chetan"]))
        self.assertEqual(follow_resp.status_code, 302)
        self.assertTrue(Follow.objects.filter(follower=self.u2, following=self.u1).exists())

        clone_resp = self.client.post(reverse("clone_trip", args=[slug]))
        self.assertEqual(clone_resp.status_code, 302)
        self.assertEqual(Trip.objects.filter(owner=self.u2).count(), 1)
        self.assertContains(self.client.get(reverse("my_trips")), "My Goa Loop")

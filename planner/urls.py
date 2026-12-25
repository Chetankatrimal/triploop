from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    # Main 1-screen TripLoop builder
    path("", views.home, name="home"),

    # JSON APIs
    path("api/search-place/", views.api_search_place, name="api_search_place"),
    path("api/optimize/", views.api_optimize_loop, name="api_optimize"),
    path("api/trips/save/", views.api_save_trip, name="api_save_trip"),

    # Trips (view, share, publish, clone, delete)
    path("explore/", views.explore, name="explore"),
    path("my-trips/", views.my_trips, name="my_trips"),
    path("trip/<slug:slug>/", views.trip_detail, name="trip_detail"),
    path("trip/<slug:slug>/toggle-publish/", views.toggle_publish_trip, name="toggle_publish_trip"),
    path("trip/<slug:slug>/clone/", views.clone_trip, name="clone_trip"),
    path("trip/<slug:slug>/delete/", views.delete_trip, name="delete_trip"),

    # Social: search users, profiles, follow/unfollow
    path("people/", views.people, name="people"),
    path("u/<str:username>/", views.profile_view, name="profile"),
    path("u/<str:username>/follow/", views.toggle_follow, name="toggle_follow"),

    # Authentication
    path("signup/", views.signup_view, name="signup"),
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="registration/login.html"),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
]

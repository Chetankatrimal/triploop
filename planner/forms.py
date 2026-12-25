from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import UserProfile


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=False, widget=forms.EmailInput(attrs={"placeholder": "you@example.com"}))
    first_name = forms.CharField(max_length=50, required=False, widget=forms.TextInput(attrs={"placeholder": "Chetan"}))
    home_city = forms.CharField(
        max_length=80,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "e.g., Dharwad-Hubballi"}),
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "email", "home_city", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({"placeholder": "chetan_travels"})
        self.fields["password1"].widget.attrs.update({"placeholder": "At least 6 characters"})
        self.fields["password2"].widget.attrs.update({"placeholder": "Repeat password"})


class ProfileForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ("home_city", "bio")
        widgets = {
            "home_city": forms.TextInput(attrs={"placeholder": "Your city (e.g., Hubballi)"}),
            "bio": forms.Textarea(attrs={"rows": 3, "placeholder": "Share the kind of trips you love planning..."}),
        }

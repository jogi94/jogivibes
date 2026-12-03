from django.contrib.auth.forms import BaseUserCreationForm
from django.contrib.auth import get_user_model
from django import forms
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse_lazy
from django.views.generic import CreateView
from apps.core.journal import POSTS


class TravellerSignupForm(BaseUserCreationForm):
    phone_number = forms.RegexField(
        regex=r"^\+[1-9]\d{6,13}$", label="Phone number",
        help_text="Include your country code, for example +919876543210.",
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )

    class Meta:
        model = get_user_model()
        fields = ("phone_number",)


class SignupView(CreateView):
    form_class = TravellerSignupForm
    template_name = "registration/signup.html"
    success_url = reverse_lazy("login")
    extra_context = {"light_navigation": True}


def journal_post(request, slug):
    if slug not in POSTS:
        raise Http404
    return render(request, "core/journal.html", {"post": POSTS[slug], "light_navigation": True})

from django.http import Http404
from django.shortcuts import render
from apps.core.journal import POSTS


def journal_post(request, slug):
    if slug not in POSTS:
        raise Http404
    return render(request, "core/journal.html", {"post": POSTS[slug], "light_navigation": True})

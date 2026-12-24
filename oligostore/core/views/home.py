from django.shortcuts import render

from .workspace import overview


def home(request):
    if request.user.is_authenticated:
        return overview(request)
    return render(request, "core/home.html")

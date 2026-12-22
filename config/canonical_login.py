from django.http import HttpResponseRedirect


class CanonicalLoginMiddleware:
    """Redirect direct Cloud Run visits. Cloudflare fetches the same origin."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.method in {"GET", "HEAD"}
            and request.path_info.rstrip("/") == "/accounts/login"
            and request.get_host().split(":")[0].endswith(".run.app")
            and not request.headers.get("Cf-Ray")
            and not request.headers.get("CF-Worker")
        ):
            return HttpResponseRedirect("https://jogivibes.com" + request.get_full_path())
        return self.get_response(request)

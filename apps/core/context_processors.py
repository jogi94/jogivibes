from django.conf import settings


def navigation(request):
    return {
        "public_enquiry_only": settings.PUBLIC_ENQUIRY_ONLY,
    }

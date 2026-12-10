from django.conf import settings


def site(request):
    """frozen: the page is being written into the read-only snapshot, where nothing can be sent to a server."""
    return {"frozen": settings.FROZEN}

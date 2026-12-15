from django.conf import settings


def demo(request):
    """Expose demo-mode flags to every template."""
    return {
        'DEMO_MODE': settings.DEMO_MODE,
        'DEMO_USER_EMAIL': settings.DEMO_USER_EMAIL if settings.DEMO_MODE else '',
        'DEMO_USER_PASSWORD': settings.DEMO_USER_PASSWORD if settings.DEMO_MODE else '',
    }

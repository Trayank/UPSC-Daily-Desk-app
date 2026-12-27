"""Template context processors for UPSC Daily Desk."""
from django.conf import settings

from desk.upsc_tags import ALLOWED_GS_TAGS


def desk_globals(request):
    """Expose shared tag choices and signup availability to templates."""
    return {
        "ALLOWED_GS_TAGS": ALLOWED_GS_TAGS,
        "SIGNUP_ENABLED": bool(settings.GROUP_INVITE_CODE),
    }

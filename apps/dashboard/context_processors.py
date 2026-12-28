from .models import LibrarySetting


def library_context(request):
    try:
        lib = LibrarySetting.get_solo()
    except Exception:
        lib = None
    unread_count = 0
    if request.user.is_authenticated:
        try:
            unread_count = request.user.notifications.filter(is_read=False).count()
        except Exception:
            unread_count = 0
    return {
        "library_settings": lib,
        "unread_notifications_count": unread_count,
    }

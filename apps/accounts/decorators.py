from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def staff_required(view_func):
    """Allow only Administrators and Librarians."""
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_library_staff:
            raise PermissionDenied("You do not have staff permissions to access this page.")
        return view_func(request, *args, **kwargs)
    return _wrapped


def admin_required(view_func):
    """Allow only Administrators."""
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_admin:
            raise PermissionDenied("Administrator access is required for this page.")
        return view_func(request, *args, **kwargs)
    return _wrapped

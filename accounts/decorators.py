from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def role_required(*roles):
    """Allow only signed-in users of these roles who have filled in their profile."""
    def decorator(view):
        @wraps(view)
        @login_required
        def checked(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied
            if request.user.profile is None:
                return redirect('new_profile')
            return view(request, *args, **kwargs)
        return checked
    return decorator

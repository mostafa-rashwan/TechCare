from threading import Lock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import MiddlewareNotUsed
from django.core.management import call_command
from django.utils import timezone

one_at_a_time = Lock()


def is_from_today():
    first = get_user_model().objects.order_by('id').first()
    return first is not None and timezone.localdate(first.date_joined) == timezone.localdate()


class DailyDemoReset:
    """On the public demo, the first visit of each day erases everything and adds the demo people again.

    Visits then always have future dates, and nobody's changes stay for long.
    """

    def __init__(self, get_response):
        if not settings.DEMO:
            raise MiddlewareNotUsed
        self.get_response = get_response

    def __call__(self, request):
        if not is_from_today():
            with one_at_a_time:
                if not is_from_today():
                    call_command('flush', interactive=False, verbosity=0)
                    call_command('demo_data', verbosity=0)
        return self.get_response(request)

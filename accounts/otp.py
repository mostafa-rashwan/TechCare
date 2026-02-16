"""One-time codes sent by email: login, signup and password reset.

A code belongs to one purpose and one person, lasts five minutes and allows
three tries. Only a hash of it is kept in the cache.
"""
import secrets
import smtplib

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.mail import send_mail
from django.utils.crypto import constant_time_compare, salted_hmac

LOGIN = 'login'
SIGNUP = 'signup'
RESET = 'reset'

LIFETIME = 5 * 60
MAX_TRIES = 3
MAX_SENDS = 4


class CodeError(Exception):
    """The message is safe to show to the person typing the code."""


class TooManyTries(CodeError):
    pass


def _key(purpose, owner_id):
    return f'otp:{purpose}:{owner_id}'


def _hash(key, code):
    return salted_hmac(key, code).hexdigest()


def send_code(purpose, owner, sends=1):
    """Email a new code to `owner`, a user or a pending user."""
    if settings.DEMO:
        raise CodeError('This demo does not send emails. Choose a ready account on the login page.')
    code = f'{secrets.randbelow(1_000_000):06}'
    key = _key(purpose, owner.id)
    cache.set(key, {'hash': _hash(key, code), 'sends': sends}, LIFETIME)
    cache.set(f'{key}:tries', 0, LIFETIME)
    try:
        send_mail(
            'Your TechCare code',
            f'Your TechCare code is {code}. It works for five minutes.',
            settings.DEFAULT_FROM_EMAIL,
            [owner.email],
        )
    except (smtplib.SMTPException, OSError) as error:
        cache.delete(key)
        raise CodeError('We could not send the code. Please try again in a moment.') from error


def resend_code(purpose, owner):
    """Send another code, but only if one is already waiting to be typed.

    Without this check, anyone could start a login for someone else
    without knowing the password.
    """
    waiting = cache.get(_key(purpose, owner.id))
    if waiting and waiting['sends'] < MAX_SENDS:
        send_code(purpose, owner, sends=waiting['sends'] + 1)


def check_code(purpose, owner_id, code):
    """Accept the code once, or raise CodeError."""
    key = _key(purpose, owner_id)
    waiting = cache.get(key)
    if not waiting:
        raise CodeError('This code is wrong or has expired.')
    if cache.incr(f'{key}:tries') > MAX_TRIES:
        cache.delete(key)
        raise TooManyTries('Too many wrong codes. Please start again.')
    if not constant_time_compare(waiting['hash'], _hash(key, str(code))):
        raise CodeError('This code is wrong or has expired.')
    cache.delete(key)


def make_reset_token(user):
    """Proof that the emailed code was right. Dies when the password changes."""
    return default_token_generator.make_token(user)


def user_for_reset(email, token):
    """The user allowed to choose a new password, or None."""
    user = get_user_model().objects.filter(email__iexact=email or '').first()
    if user and default_token_generator.check_token(user, token):
        return user
    return None

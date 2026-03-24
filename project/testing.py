"""Small helpers for the tests."""
import tempfile
from datetime import date, time, timedelta
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Doctor, Donor, Nurse, Patient, Pharmacist
from wallet.models import Wallet

PROFILES = {'patient': Patient, 'donor': Donor, 'doctor': Doctor, 'nurse': Nurse, 'pharmacist': Pharmacist}
DEFAULTS = {
    'patient': {'address': '5 Nile St'},
    'donor': {'address': '5 Nile St', 'blood_type': 'A+', 'date_of_birth': date(1995, 1, 1)},
    'doctor': {'address': '9 Tahrir St', 'price': 200, 'specification': 'cardiology', 'date_of_birth': date(1980, 1, 1)},
    'nurse': {'address': '9 Tahrir St', 'date_of_birth': date(1990, 1, 1)},
    'pharmacist': {'pharmacy_name': 'Nile Pharmacy', 'pharmacy_address': '1 Nile St', 'date_of_birth': date(1985, 1, 1)},
}


def make_profile(role, username, money=1000, **fields):
    """A verified user of this role with a profile and money in the wallet."""
    user = get_user_model().objects.create_user(
        username, f'{username}@example.com', 'Pass-word1', role=role,
        first_name=username.capitalize(), last_name='Test', is_verified=True)
    Wallet.objects.filter(user=user).update(balance=money)
    user = get_user_model().objects.get(pk=user.pk)  # without the wallet it cached at signup
    values = {'phone_number': '01012345678', 'governorate': 'cairo', **DEFAULTS[role], **fields}
    return PROFILES[role].objects.create(user=user, **values)


def add_daily_slots(provider, *hours):
    for offset in range(7):
        day = (timezone.localdate() + timedelta(days=offset)).strftime('%A').lower()
        for hour in hours:
            provider.slots.create(day=day, time=time(hour))


def balance(profile):
    return Wallet.objects.get(user=profile.user).balance


def money(value):
    return Decimal(str(value))


def call_api(profile, method, path, data=None):
    """Send JSON to the API as this person."""
    client = APIClient()
    client.force_authenticate(get_user_model().objects.get(pk=profile.user_id))  # read again, as a real request does
    return getattr(client, method)(f'/api/{path}', data, format='json')


class TemporaryMediaMixin:
    """Uploads made by a test go to a folder that disappears after it."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = override_settings(MEDIA_ROOT=folder.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.media = Path(folder.name)

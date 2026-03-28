from datetime import datetime

from django.db import models
from django.utils import dateformat, timezone

from accounts.models import GOVERNORATES

PENDING, EDITED, ACCEPTED = 'pending', 'edited', 'accepted'
COMPLETED, REJECTED, CANCELLED = 'completed', 'rejected', 'cancelled'

# A visit in one of these states keeps its time taken.
ACTIVE = (PENDING, EDITED, ACCEPTED)


class HeldPayment(models.Model):
    """Money for a visit or an order. TechCare holds it until the work is confirmed."""
    PAYMENTS = (
        ('none', 'Not paid'), ('held', 'Held'), ('released', 'Paid to provider'), ('refunded', 'Refunded'),
    )
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    net_income = models.DecimalField(max_digits=10, decimal_places=2, default=0)  # after the TechCare fee
    payment = models.CharField(max_length=10, choices=PAYMENTS, default='none')

    class Meta:
        abstract = True


class Visit(HeldPayment):
    """What a doctor visit and a nurse visit have in common."""
    STATUS = (
        (PENDING, 'Waiting for an answer'),
        (EDITED, 'New time suggested'),
        (ACCEPTED, 'Accepted'),
        (COMPLETED, 'Completed'),
        (REJECTED, 'Rejected'),
        (CANCELLED, 'Cancelled'),
    )
    date = models.DateField()
    time = models.TimeField()
    disease_description = models.TextField(max_length=1000)
    governorate = models.CharField(max_length=50, choices=GOVERNORATES)
    address = models.TextField(max_length=300)
    status = models.CharField(max_length=10, choices=STATUS, default=PENDING)
    patient_done = models.BooleanField(default=False)
    provider_done = models.BooleanField(default=False)
    rated = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    kind = ''  # 'doctor' or 'nurse', set by the subclass

    class Meta:
        abstract = True
        ordering = ['-date', '-time']

    @property
    def provider(self):
        return getattr(self, self.kind)

    @property
    def requester(self):
        """The patient or donor who asked for the visit."""
        return self.patient or self.donor

    @property
    def requester_name(self):
        return self.requester.user.get_full_name() if self.requester else 'Deleted account'

    @property
    def requester_phone(self):
        return self.requester.phone_number if self.requester else ''

    @property
    def is_donor(self):
        return self.donor is not None and self.patient is None

    @property
    def starts_at(self):
        return timezone.make_aware(datetime.combine(self.date, self.time))

    # Used by the wallet
    @property
    def payer(self):
        return self.requester and self.requester.user

    @property
    def earner(self):
        return self.provider and self.provider.user

    @property
    def reference(self):
        return f'{self.kind}-visit-{self.pk}'

    def __str__(self):
        return f"{self.get_kind_display()} visit on {dateformat.format(self.date, 'j M Y')}"

    def get_kind_display(self):
        return self.kind.capitalize()

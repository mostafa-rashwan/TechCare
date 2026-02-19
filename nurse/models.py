from django.core.validators import MinValueValidator
from django.db import models

from accounts.models import Donor, Nurse, Patient
from bookings.models import ACTIVE, Visit


class Service(models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, max_length=600)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(1)])
    nurse = models.ForeignKey(Nurse, on_delete=models.CASCADE, related_name='nurse_services')

    def __str__(self):
        return self.name


class NurseRequest(Visit):
    kind = 'nurse'

    patient = models.ForeignKey(Patient, on_delete=models.SET_NULL, null=True, blank=True, related_name='nurse_requests')
    donor = models.ForeignKey(Donor, on_delete=models.SET_NULL, null=True, blank=True, related_name='nurse_requests')
    nurse = models.ForeignKey(Nurse, on_delete=models.SET_NULL, null=True, related_name='nurse_requests')
    service = models.ManyToManyField(Service)

    class Meta(Visit.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=['nurse', 'date', 'time'], condition=models.Q(status__in=ACTIVE),
                name='one_active_visit_per_nurse_time'),
        ]

from django.db import models

from accounts.models import Doctor, Donor, Patient
from bookings.models import ACTIVE, Visit


class DoctorRequest(Visit):
    kind = 'doctor'

    patient = models.ForeignKey(Patient, on_delete=models.SET_NULL, null=True, blank=True, related_name='doctor_requests')
    donor = models.ForeignKey(Donor, on_delete=models.SET_NULL, null=True, blank=True, related_name='doctor_requests')
    doctor = models.ForeignKey(Doctor, on_delete=models.SET_NULL, null=True, related_name='doctor_requests')

    class Meta(Visit.Meta):
        constraints = [
            models.UniqueConstraint(
                fields=['doctor', 'date', 'time'], condition=models.Q(status__in=ACTIVE),
                name='one_active_visit_per_doctor_time'),
        ]

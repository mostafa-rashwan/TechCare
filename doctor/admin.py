from django.contrib import admin

from accounts.models import TimeSlots
from bookings.admin import VisitAdmin

from .models import DoctorRequest

admin.site.register(DoctorRequest, VisitAdmin)


@admin.register(TimeSlots)
class TimeSlotsAdmin(admin.ModelAdmin):
    list_display = ('doctor', 'nurse', 'day', 'time')
    list_filter = ('day',)
    search_fields = ('doctor__user__username', 'nurse__user__username')

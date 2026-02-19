from django.contrib import admin

from bookings.admin import VisitAdmin

from .models import NurseRequest, Service

admin.site.register(NurseRequest, VisitAdmin)


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ('name', 'price', 'nurse')
    search_fields = ('name', 'nurse__user__username')

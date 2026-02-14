from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser, Patient, Doctor, Nurse, PendingUser, Pharmacist, Donor, Rate

@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    model = CustomUser
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_verified', 'is_Blocked', 'is_staff')
    list_filter = ('role', 'is_verified', 'is_Blocked', 'is_staff')
    actions = ('approve', 'block', 'unblock')
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Personal info', {'fields': ('first_name', 'last_name', 'email')}),
        ('Role info', {'fields': ('role', 'slug', 'is_verified', 'is_Blocked')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Important dates', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'email', 'role', 'password1', 'password2', 'is_staff', 'is_active')}
        ),
    )
    search_fields = ('username', 'email', 'role')
    ordering = ('username',)

    @admin.action(description='Approve: the documents are correct')
    def approve(self, request, users):
        users.update(is_verified=True)

    @admin.action(description='Block: sign out and stop new logins')
    def block(self, request, users):
        users.exclude(pk=request.user.pk).update(is_Blocked=True)

    @admin.action(description='Unblock')
    def unblock(self, request, users):
        users.update(is_Blocked=False)

@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ('user', 'gender', 'phone_number')

@admin.register(Doctor)
class DoctorAdmin(admin.ModelAdmin):
    list_display = ('user', 'gender', 'phone_number', 'price', 'governorate')

@admin.register(Nurse)
class NurseAdmin(admin.ModelAdmin):
    list_display = ('user', 'gender', 'phone_number', 'governorate')

@admin.register(Pharmacist)
class PharmacistAdmin(admin.ModelAdmin):
    list_display = ('user', 'gender', 'phone_number', 'pharmacy_name', 'governorate')

@admin.register(Donor)
class DonorAdmin(admin.ModelAdmin):
    list_display = ('user', 'phone_number', 'blood_type', 'governorate')

@admin.register(PendingUser)
class PendingUserAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "username",
        "email",
        "first_name",
        "last_name",
        "role",
    )

@admin.register(Rate)
class RateAdmin(admin.ModelAdmin):
    list_display = ('rate', 'doctor', 'nurse', 'pharmacist')
    list_filter = ('rate',)

from api.views import (
    login, Verify_OTP_login, register, verify_OTP_register, new_profile, edit_profile,
    forget_password, verify_OTP_forget_password, reset_password, resend_otp,
)
from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import blood, pharmacies, visits

urlpatterns = [
    # ── AUTH ──────────────────────────────────────────────────────────────────
    path('auth/login/',                                    login,                            name='login'),
    path('auth/verify-otp-login/',                         Verify_OTP_login,                 name='verify_otp_login'),
    path('auth/register/',                                 register,                         name='register'),
    path('auth/verify-otp-register/<str:user_id>/',        verify_OTP_register,              name='verify_otp_register'),
    path('token/refresh/',                                 TokenRefreshView.as_view(),       name='token_refresh'),
    path('auth/patient/', new_profile, {'role': 'patient'}, name='patient_register'),
    path('auth/doctor/', new_profile, {'role': 'doctor'}, name='doctor_register'),
    path('auth/nurse/', new_profile, {'role': 'nurse'}, name='nurse_register'),
    path('auth/donor/', new_profile, {'role': 'donor'}, name='donor_register'),
    path('auth/pharmacist/', new_profile, {'role': 'pharmacist'}, name='pharmacist_register'),
    path('auth/forget-password/',                          forget_password,                  name='forget_password'),
    path('auth/verify-otp-forget-password/',               verify_OTP_forget_password,       name='verify_otp_forget_password'),
    path('auth/reset-password/',                           reset_password,                   name='reset_password'),
    path('auth/resend-otp/',                               resend_otp,                       name='resend_otp'),
    path('auth/user-role/',                                visits.get_user_role,            name='get_user_role'),

    # ── DOCTORS AND NURSES ──────────────────────────────────────────────────────
    path('dashboard/doctor/', visits.provider_dashboard, {'role': 'doctor'}, name='doctor_dashboard'),
    path('dashboard/nurse/', visits.provider_dashboard, {'role': 'nurse'}, name='nurse_dashboard'),
    path('doctor/profile/edit/', edit_profile, {'role': 'doctor'}, name='edit_doctor_profile'),
    path('nurse/profile/edit/', edit_profile, {'role': 'nurse'}, name='edit_nurse_profile'),
]

# The app has a set of addresses for doctors and one for nurses. They do the same.
for role in ('doctor', 'nurse'):
    urlpatterns += [
        path(f'{role}/requests/<str:type>/', visits.work_visits),
        path(f'{role}/requests/action/<int:request_id>/', visits.answer_visit),
        path(f'{role}/requests/done/<int:request_id>/', visits.work_visit_done),
        path(f'{role}/slots/', visits.work_hours),
        path(f'{role}/slots/save/', visits.save_work_hours),
        path(f'{role}/slots/<int:slot_id>/delete/', visits.delete_work_hour),

        # ── Used by the patient ──
        path(f'{role}/<int:provider_id>/book/', visits.book, {'kind': role}),
        path(f'{role}/cancel/<int:request_id>/', visits.my_visit_action, {'kind': role, 'action': 'cancel'}),
        path(f'{role}/reschedule/<int:request_id>/', visits.my_visit_action, {'kind': role, 'action': 'reschedule'}),
        path(f'{role}/done/<int:request_id>/', visits.my_visit_action, {'kind': role, 'action': 'done'}),
        path(f'{role}/rate/<int:request_id>/', visits.my_visit_action, {'kind': role, 'action': 'rate'}),
    ]

urlpatterns += [
    path('services/add/', visits.save_service, name='add_service'),
    path('services/<int:service_id>/edit/', visits.save_service, name='edit_service'),
    path('services/<int:service_id>/delete/', visits.delete_service, name='delete_service'),

    path('dashboard/patient/', visits.patient_dashboard, name='patient_dashboard'),
    path('patient/profile/edit/', edit_profile, {'role': 'patient'}, name='edit_patient_profile'),
    path('donor/profile/edit/', edit_profile, {'role': 'donor'}, name='edit_donor_profile'),
    path('patient/requests/<str:category>/<str:type>/', visits.my_visits, name='patient_requests'),

    # ── BLOOD DONATION ──────────────────────────────────────────────────────────
    path('blood/', blood.my_requests),
    path('blood/<int:request_id>/', blood.my_request),
    path('blood/<int:request_id>/cancel/', blood.cancel),
    path('blood/<int:request_id>/offers/<int:offer_id>/accept/', blood.accept_offer),
    path('blood/<int:request_id>/done/', blood.requester_done),

    # ── Used by the donor ──
    path('blood/needed/', blood.needed),
    path('blood/<int:request_id>/offer/', blood.offer),
    path('blood/<int:request_id>/donated/', blood.donor_done),

    # ── PHARMACIES ──────────────────────────────────────────────────────────────
    path('pharmacies/', pharmacies.pharmacies),
    path('pharmacies/<int:pharmacist_id>/', pharmacies.pharmacy),
    path('pharmacies/<int:pharmacist_id>/order/', pharmacies.order),
    path('orders/', pharmacies.my_orders),
    path('orders/<int:order_id>/cancel/', pharmacies.my_order_action, {'action': 'cancel'}),
    path('orders/<int:order_id>/received/', pharmacies.my_order_action, {'action': 'received'}),
    path('orders/<int:order_id>/rate/', pharmacies.my_order_action, {'action': 'rate'}),
]

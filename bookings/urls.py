from django.urls import path

from . import views

urlpatterns = [
    path('doctors/', views.providers, {'kind': 'doctor'}, name='doctors'),
    path('nurses/', views.providers, {'kind': 'nurse'}, name='nurses'),
    path('doctors/<int:provider_id>/book/', views.book, {'kind': 'doctor'}, name='book_doctor'),
    path('nurses/<int:provider_id>/book/', views.book, {'kind': 'nurse'}, name='book_nurse'),

    path('visits/', views.my_visits, name='my_visits'),
    path('visits/doctor/<int:visit_id>/<slug:action>/', views.my_visit_action, {'kind': 'doctor'}, name='my_doctor_visit'),
    path('visits/nurse/<int:visit_id>/<slug:action>/', views.my_visit_action, {'kind': 'nurse'}, name='my_nurse_visit'),

    path('work/visits/', views.work_visits, name='work_visits'),
    path('work/visits/<int:visit_id>/<slug:action>/', views.work_visit_action, name='work_visit_action'),
    path('work/hours/', views.work_hours, name='work_hours'),
    path('work/services/', views.nurse_services, name='nurse_services'),
    path('work/services/<int:service_id>/', views.nurse_services, name='edit_nurse_service'),
    path('work/services/<int:service_id>/delete/', views.delete_nurse_service, name='delete_nurse_service'),
]

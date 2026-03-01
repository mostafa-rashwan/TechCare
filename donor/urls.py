from django.urls import path

from . import views

urlpatterns = [
    path('', views.blood, name='blood'),
    path('new/', views.new_request, name='new_blood_request'),
    path('<int:request_id>/', views.blood_request, name='blood_request'),
    path('<int:request_id>/<slug:action>/', views.request_action, name='blood_request_action'),
    path('donate/<int:request_id>/<slug:action>/', views.donor_action, name='blood_donor_action'),
]

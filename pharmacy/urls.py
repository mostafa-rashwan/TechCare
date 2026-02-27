from django.urls import path

from . import views

urlpatterns = [
    path('pharmacies/', views.pharmacies, name='pharmacies'),
    path('pharmacies/<int:pharmacist_id>/', views.pharmacy, name='pharmacy'),
    path('orders/', views.my_orders, name='my_orders'),
    path('orders/<int:order_id>/<slug:action>/', views.my_order_action, name='my_order_action'),

    path('work/orders/', views.work_orders, name='work_orders'),
    path('work/orders/<int:order_id>/<slug:action>/', views.work_order_action, name='work_order_action'),
    path('work/medicines/', views.medicines, name='medicines'),
    path('work/medicines/<int:medicine_id>/', views.medicines, name='edit_medicine'),
    path('work/medicines/<int:medicine_id>/delete/', views.delete_medicine, name='delete_medicine'),
]

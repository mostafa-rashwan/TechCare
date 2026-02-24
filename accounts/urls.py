from django.urls import path

from . import views

urlpatterns = [
    path('', views.user_profile, name='user_profile'),
    path('profile/new/', views.new_profile, name='new_profile'),
    path('profile/edit/', views.edit_profile, name='edit_profile'),
    path('login/', views.user_login, name='login'),
    path('login/demo/', views.demo_login, name='demo_login'),
    path('logout/', views.user_logout, name='logout'),
    path('register/', views.user_register, name='register'),
    path('terms/', views.terms, name='terms'),

    path('verify/otp/login/', views.verify_otp_login, name='verify_otp_l'),
    path('verify/otp/signup/', views.verify_otp_signup, name='verify_otp_s'),
    path('verify/otp/forget', views.verify_otp_forget_password, name='verify_otp_forget_password'),
    path('verify/otp/faild', views.verify_otp_faild, name='verify_otp_faild'),
    path('resend/otp/login/', views.resend_otp_login, name='resend_otp_login'),
    path('resend/otp/signup/', views.resend_otp_signup, name='resend_otp_signup'),
    path('resend/otp/forget/', views.resend_otp_forget_password, name='resend_otp_forget_password'),

    path('forget/password', views.forget_password, name='forget_password'),
    path('reset/password/', views.reset_password, name='reset_password'),
]

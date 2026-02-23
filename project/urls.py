from django.contrib import admin
from django.urls import include, path

from accounts.files import media_file

from .views import home

urlpatterns = [
    path('', home, name='home'),
    path('admin/', admin.site.urls),
    path('api/', include('api.urls')),
    path('auth/', include('accounts.urls')),
    path('', include('bookings.urls')),
    path('', include('pharmacy.urls')),
    path('blood/', include('donor.urls')),
    path('wallet/', include('wallet.urls', namespace='wallet')),
    path('media/<path:path>', media_file, name='media'),
]

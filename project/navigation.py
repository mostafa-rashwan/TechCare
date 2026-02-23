from django.conf import settings
from django.urls import reverse

VISITOR = [('Doctors', 'doctors'), ('Nurses', 'nurses'), ('Pharmacies', 'pharmacies')]
SEEKER = [*VISITOR, ('Blood', 'blood'), ('My visits', 'my_visits'), ('My orders', 'my_orders'),
          ('Wallet', 'wallet:dashboard')]
MENUS = {
    'patient': SEEKER,
    'donor': SEEKER,
    'doctor': [('Visits', 'work_visits'), ('Working hours', 'work_hours'), ('Blood', 'blood'), ('Wallet', 'wallet:dashboard')],
    'nurse': [('Visits', 'work_visits'), ('Services', 'nurse_services'), ('Working hours', 'work_hours'),
              ('Blood', 'blood'), ('Wallet', 'wallet:dashboard')],
    'pharmacist': [('Orders', 'work_orders'), ('Medicines', 'medicines'), ('Blood', 'blood'), ('Wallet', 'wallet:dashboard')],
}


def site_nav(request):
    """The main menu, and what else every page needs. Each role sees only what it can use."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {'site_nav': _items(request, VISITOR), 'unread': 0, 'demo': settings.DEMO, 'can_book': True}
    return {
        'site_nav': _items(request, MENUS.get(user.role, VISITOR)),
        'unread': user.wallet.notifications.filter(is_read=False).count() if hasattr(user, 'wallet') else 0,
        'demo': settings.DEMO,
        'can_book': user.role in ('patient', 'donor'),
    }


def _items(request, menu):
    items = []
    for label, name in menu:
        url = reverse(name)
        items.append({'label': label, 'url': url, 'current': request.path.startswith(url)})
    return items

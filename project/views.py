from django.db.models import Min
from django.shortcuts import redirect, render

from accounts.models import GOVERNORATES
from bookings.services import VISIBLE, add_free_times
from pharmacy.models import Medicine
from pharmacy.services import visible_pharmacies

SEARCH_PAGES = {'doctor': 'doctors', 'nurse': 'nurses', 'pharmacy': 'pharmacies'}


def home(request):
    """The search box sends people to the right list. Below it are a few real people to start with."""
    need = request.GET.get('need')
    if need == 'blood':
        return redirect('new_blood_request')
    if need in SEARCH_PAGES:
        response = redirect(SEARCH_PAGES[need])
        governorate = request.GET.get('governorate')
        if governorate in dict(GOVERNORATES):
            response['Location'] += f'?governorate={governorate}'
        return response

    doctors, nurses = _free_this_week('doctor'), _free_this_week('nurse')
    return render(request, 'home.html', {
        'governorates': GOVERNORATES, 'doctors': doctors, 'nurses': nurses,
        'doctors_next': _soonest(doctors), 'nurses_next': _soonest(nurses),
        'doctor_from': VISIBLE['doctor']().aggregate(price=Min('lowest_price'))['price'],
        'nurse_from': VISIBLE['nurse']().aggregate(price=Min('lowest_price'))['price'],
        'medicine_from': Medicine.objects.filter(
            pharmacist__in=visible_pharmacies(), stock__gt=0).aggregate(price=Min('price'))['price'],
    })


def _free_this_week(kind):
    return [person for person in add_free_times(VISIBLE[kind]()[:2], kind) if person.days]


def _soonest(people):
    """The first free day of anyone in the list, with its times."""
    return min((person.days[0] for person in people), default=None)

from django.shortcuts import redirect, render

from accounts.models import GOVERNORATES
from bookings.services import VISIBLE, free_times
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

    return render(request, 'home.html', {
        'governorates': GOVERNORATES, 'pharmacies': visible_pharmacies()[:3],
        'doctors': _free_this_week('doctor', 3), 'nurses': _free_this_week('nurse', 2),
    })


def _free_this_week(kind, how_many):
    people = []
    for person in VISIBLE[kind]()[:how_many]:
        days = free_times(person, kind)
        if days:
            person.next_free = (days[0][0], days[0][1][0])
            people.append(person)
    return people

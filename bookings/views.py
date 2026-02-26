from datetime import time

from django.contrib import messages
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import DAY

from . import services
from .forms import PlaceForm, SearchForm, ServiceForm
from .models import ACCEPTED, CANCELLED, COMPLETED, EDITED, PENDING, REJECTED

# The tabs above a list of visits, and what each one shows.
TABS = (
    ('waiting', 'Waiting', (PENDING, EDITED)),
    ('accepted', 'Accepted', (ACCEPTED,)),
    ('completed', 'Completed', (COMPLETED,)),
    ('closed', 'Closed', (REJECTED, CANCELLED)),
)
TITLES = {'doctor': 'Doctors who visit you at home', 'nurse': 'Nurses who visit you at home'}


# ── Finding someone and booking ──────────────────────────────

def providers(request, kind):
    """Open to everyone, so people can look before they create an account."""
    form = SearchForm(request.GET, kind=kind)
    found = services.VISIBLE[kind]()
    if form.is_valid():
        wanted = form.cleaned_data
        if wanted['governorate']:
            found = found.filter(governorate=wanted['governorate'])
        if wanted.get('specialty'):
            found = found.filter(specification=wanted['specialty'])
        for word in wanted['name'].split():
            found = found.filter(Q(user__first_name__icontains=word) | Q(user__last_name__icontains=word))
    found = list(found)
    for provider in found:
        days = services.free_times(provider, kind)
        provider.next_free = (days[0][0], days[0][1][0]) if days else None
    return render(request, 'bookings/providers.html', {
        'kind': kind, 'title': TITLES[kind], 'form': form, 'providers': found,
    })


@role_required('patient', 'donor')
def book(request, kind, provider_id):
    provider = services.VISIBLE[kind]().filter(pk=provider_id).first()
    if provider is None:
        raise Http404
    me = request.user.profile
    form = PlaceForm(request.POST or None, initial={'governorate': me.governorate, 'address': me.address})
    if request.method == 'POST' and form.is_valid():
        day, _, slot = request.POST.get('when', '').partition(' ')
        try:
            services.book(
                me, provider.pk, kind, day=day, slot=slot,
                service_ids=[pk for pk in request.POST.getlist('services') if pk.isdigit()],
                description=form.cleaned_data['disease_description'],
                governorate=form.cleaned_data['governorate'], address=form.cleaned_data['address'],
            )
        except services.BookingError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, 'Your request is sent. The price is held from your wallet.')
            return redirect('my_visits')
    return render(request, 'bookings/book.html', {
        'kind': kind, 'provider': provider, 'form': form, 'balance': request.user.wallet.balance,
        'days': services.free_times(provider, kind),
        'chosen_time': request.POST.get('when'), 'chosen_services': request.POST.getlist('services'),
    })


# ── Lists of visits ──────────────────────────────────────────

def _visit_list(request, template, querysets):
    for visits in querysets:
        services.close_unanswered(visits)
    tab = request.GET.get('show', 'waiting')
    statuses = {name: allowed for name, _, allowed in TABS}.get(tab)
    if statuses is None:
        raise Http404
    visits = [visit for visits in querysets for visit in visits.filter(status__in=statuses)]
    # The next visit comes first while it is ahead of us, the latest one first afterwards.
    visits.sort(key=lambda visit: (visit.date, visit.time), reverse=tab in ('completed', 'closed'))
    for visit in visits:
        visit.can_cancel = services.can_cancel(visit)
    return render(request, template, {
        'visits': visits, 'tab': tab,
        'tabs': [(name, label) for name, label, _ in TABS],
    })


@role_required('patient', 'donor')
def my_visits(request):
    me = request.user.profile
    return _visit_list(request, 'bookings/my_visits.html', [
        me.doctor_requests.select_related('doctor__user'),
        me.nurse_requests.select_related('nurse__user').prefetch_related('service'),
    ])


@role_required('doctor', 'nurse')
def work_visits(request):
    kind = request.user.role
    visits = services.VISITS[kind].objects.filter(**{kind: request.user.profile})
    visits = visits.select_related('patient__user', 'donor__user')
    if kind == 'nurse':
        visits = visits.prefetch_related('service')
    return _visit_list(request, 'bookings/work_visits.html', [visits])


# ── Answering, cancelling, confirming ────────────────────────

def _act(request, back, action, *args, success):
    try:
        action(*args)
    except services.BookingError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success)
    return redirect(back)


def _my_visit(request, kind, visit_id):
    return get_object_or_404(
        services.VISITS[kind], pk=visit_id, **{request.user.role: request.user.profile})


@require_POST
@role_required('patient', 'donor')
def my_visit_action(request, kind, visit_id, action):
    visit = _my_visit(request, kind, visit_id)
    if action == 'cancel':
        return _act(request, 'my_visits', services.cancel, visit, success='The visit is cancelled and your money is back.')
    if action == 'accept-time':
        return _act(request, 'my_visits', services.accept_new_time, visit, success='The new time is accepted.')
    if action == 'done':
        return _act(request, 'my_visits', services.mark_done, visit, 'patient_done', success='Thank you. You can now rate the visit.')
    if action == 'rate':
        return _act(request, 'my_visits', services.rate, visit, request.POST.get('stars'),
                    request.POST.get('feedback', ''), success='Your rating is saved.')
    raise Http404


@require_POST
@role_required('doctor', 'nurse')
def work_visit_action(request, visit_id, action):
    kind = request.user.role
    visit = get_object_or_404(services.VISITS[kind], pk=visit_id, **{kind: request.user.profile})
    if action == 'accept':
        return _act(request, 'work_visits', services.accept, visit, success='The visit is accepted.')
    if action == 'suggest':
        return _act(request, 'work_visits', services.suggest_time, visit, request.POST.get('time'), success='Your answer is sent.')
    if action == 'reject':
        return _act(request, 'work_visits', services.reject, visit, success='The visit is rejected and the money returned.')
    if action == 'done':
        return _act(request, 'work_visits', services.mark_done, visit, 'provider_done', success='Marked as done.')
    raise Http404


# ── Working hours and nurse services ─────────────────────────

@role_required('doctor', 'nurse')
def work_hours(request):
    me = request.user.profile
    saved = {}
    for slot in me.slots.all():
        saved.setdefault(slot.day, set()).add(slot.time)

    if request.method == 'POST':
        hours = {day: [*request.POST.getlist(day), request.POST.get(f'{day}-extra')] for day, _ in DAY}
        return _act(request, 'work_hours', services.set_hours, me, hours, success='Your working hours are saved.')

    usual = {time(hour) for hour in range(8, 23)}
    week = [(day, label, sorted(usual | saved.get(day, set())), saved.get(day, set())) for day, label in DAY]
    return render(request, 'bookings/hours.html', {'week': week})


@role_required('nurse')
def nurse_services(request, service_id=None):
    me = request.user.profile
    service = get_object_or_404(me.nurse_services, pk=service_id) if service_id else None
    form = ServiceForm(request.POST or None, instance=service)
    if request.method == 'POST' and form.is_valid():
        form.instance.nurse = me
        form.save()
        messages.success(request, 'The service is saved.')
        return redirect('nurse_services')
    return render(request, 'bookings/services.html', {
        'form': form, 'service': service, 'services': me.nurse_services.order_by('name'),
    })


@require_POST
@role_required('nurse')
def delete_nurse_service(request, service_id):
    get_object_or_404(request.user.profile.nurse_services, pk=service_id).delete()
    messages.success(request, 'The service is deleted.')
    return redirect('nurse_services')

"""Visit endpoints for the mobile app. The rules are in bookings/services.py."""
from datetime import time, timedelta
from functools import wraps

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.forms import first_error
from accounts.models import GOVERNORATES, SPECIFICATIONS, get_provider_days_with_dates
from bookings import services
from bookings.forms import PlaceForm, ServiceForm
from bookings.models import ACCEPTED, COMPLETED, EDITED, PENDING
from donor.services import BloodError
from pharmacy.services import OrderError


def _error(message, status=400):
    return Response({'error': str(message)}, status=status)


def endpoint(methods, *roles):
    """An endpoint for these roles only. A broken rule becomes a 400 with its message."""
    def decorator(view):
        @api_view(methods)
        @permission_classes([IsAuthenticated])
        @wraps(view)
        def checked(request, *args, **kwargs):
            if request.user.role not in roles:
                return _error('This is not available for your account.', 403)
            if request.user.profile is None:
                return _error('Fill in your profile first.', 404)
            try:
                return view(request, *args, **kwargs)
            except (services.BookingError, BloodError, OrderError) as error:
                return _error(error)
        return checked
    return decorator


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_user_role(request):
    return Response({'role': request.user.role})


# ── How things look in JSON ──────────────────────────────────

def _picture(profile):
    return profile.profile_pic.url if profile.profile_pic else None


def _name(provider):
    prefix = 'Dr. ' if provider.user.role == 'doctor' else ''
    return prefix + provider.user.get_full_name()


def _service(service):
    return {'id': service.id, 'name': service.name, 'description': service.description, 'price': str(service.price)}


def _provider(provider, kind):
    """`provider` comes from visible_doctors() or visible_nurses(), which add the stars."""
    data = {
        'id': provider.id,
        'name': _name(provider),
        'governorate': provider.get_governorate_display(),
        'address': provider.address,
        'avg_rating': round(provider.stars or 0),
        'profile_pic': _picture(provider),
        'brief': provider.brief,
    }
    if kind == 'doctor':
        data |= {'specification': provider.get_specification_display(), 'price': str(provider.price)}
    else:
        offered = list(provider.nurse_services.all())
        data |= {
            'services': [_service(service) for service in offered],
            'min_price': str(min(service.price for service in offered)),
        }
    return data


def _visit(visit, for_provider):
    data = {
        'id': visit.id,
        'status': visit.status,
        'date': str(visit.date),
        'time': str(visit.time),
        'disease_description': visit.disease_description,
        'address': visit.address,
        'governorate': visit.governorate,
        'total_price': str(visit.total_price),
        'net_income': str(visit.net_income),
        'payment': visit.payment,
    }
    if visit.kind == 'nurse':
        data['services'] = [_service(service) for service in visit.service.all()]
    if for_provider:
        data |= {
            'requester_name': visit.requester_name,
            # The phone number is shared once the visit is accepted.
            'requester_phone': visit.requester_phone if visit.status in (ACCEPTED, COMPLETED) else '',
            'is_donor': visit.is_donor,
            'patient_done': visit.patient_done,
        }
    elif visit.provider:
        provider = {'id': visit.provider.id, 'name': _name(visit.provider), 'profile_pic': _picture(visit.provider)}
        if visit.kind == 'doctor':
            provider['specification'] = visit.provider.get_specification_display()
        data[visit.kind] = provider
    return data


def _slots(profile, day):
    """The hours of one weekday. Doctors' screens read two lists, nurses' screens read one."""
    slots = [
        {'id': slot.id, 'time': slot.time.strftime('%H:%M'), 'day': slot.day}
        for slot in profile.slots.filter(day=day).order_by('time')
    ]
    return {
        'slots': slots,
        'morning_slots': [slot for slot in slots if slot['time'] < '12:00'],
        'evening_slots': [slot for slot in slots if slot['time'] >= '12:00'],
    }


def _counts(visits):
    statuses = list(visits.values_list('status', flat=True))
    return {
        'total': len(statuses),
        'pending': sum(status in (PENDING, EDITED) for status in statuses),
        'accepted': statuses.count(ACCEPTED),
        'completed': statuses.count(COMPLETED),
    }


def _visit_lists(visits, tab, for_provider, done_name):
    """{'pending': [...], 'edited': [...]} or {'accepted': [...]} or {'completed': [...]}"""
    names = {'pending': [PENDING, EDITED], 'edited': [PENDING, EDITED], 'accepted': [ACCEPTED], done_name: [COMPLETED]}
    if tab not in names:
        return _error('Invalid request type')
    services.close_unanswered(visits)
    result = {}
    for status in names[tab]:
        result[status] = []
        for visit in visits.filter(status=status):
            item = _visit(visit, for_provider)
            if for_provider and tab in ('pending', 'edited'):
                free = dict(services.free_times(visit.provider, visit.kind)).get(visit.date, [])
                item['available_slots'] = [slot.strftime('%H:%M') for slot in sorted({*free, visit.time})]
            result[status].append(item)
    return Response(result)


# ── Doctors and nurses ───────────────────────────────────────

@endpoint(['GET'], 'doctor', 'nurse')
def provider_dashboard(request, role):
    if request.user.role != role:
        return _error('This is not available for your account.', 403)
    me = request.user.profile
    visits = services.VISITS[role].objects.filter(**{role: me})
    counts = _counts(visits)
    days = get_provider_days_with_dates(me.slots.values_list('day', flat=True).distinct())
    selected_day = request.GET.get('day', '').lower() or (days[0]['day'] if days else None)
    ratings = [rate.rate for rate in me.rates.all()]
    data = {
        'name': _name(me),
        'governorate': me.get_governorate_display(),
        'address': me.address,
        'phone_number': me.phone_number,
        'email': request.user.email,
        'average_rating': round(sum(ratings) / len(ratings)) if ratings else 0,
        'brief': me.brief,
        'profile_pic': _picture(me),
        'pending': counts['pending'],
        'completed': counts['completed'],
        'wallet_balance': str(request.user.wallet.balance),
        'days': [{'day': day['day'], 'date': str(day['date'])} for day in days],
        'selected_day': selected_day,
        **_slots(me, selected_day),
    }
    if role == 'doctor':
        data |= {'specification': me.get_specification_display(), 'price': me.price}
    else:
        data['services'] = [_service(service) for service in me.nurse_services.all()]
    return Response(data)


@endpoint(['GET'], 'doctor', 'nurse')
def work_visits(request, type):
    kind = request.user.role
    visits = services.VISITS[kind].objects.filter(**{kind: request.user.profile})
    return _visit_lists(visits, type, for_provider=True, done_name='completed')


def _work_visit(request, request_id):
    kind = request.user.role
    return get_object_or_404(services.VISITS[kind], pk=request_id, **{kind: request.user.profile})


@endpoint(['POST'], 'doctor', 'nurse')
def answer_visit(request, request_id):
    visit = _work_visit(request, request_id)
    action = request.data.get('action')
    if action == 'accept':
        services.accept(visit)
    elif action == 'reject':
        services.reject(visit)
    elif action == 'reschedule':
        services.suggest_time(visit, request.data.get('new_time'))
    else:
        return _error("Invalid action. Use 'accept', 'reject', or 'reschedule'.")
    return Response({'message': f'Request {visit.status}'})


@endpoint(['POST'], 'doctor', 'nurse')
def work_visit_done(request, request_id):
    visit = _work_visit(request, request_id)
    services.mark_done(visit, 'provider_done')
    return Response({'message': 'Marked as done', 'status': visit.status})


@endpoint(['GET'], 'doctor', 'nurse')
def work_hours(request):
    today = timezone.localdate()
    week = [today + timedelta(days=n) for n in range(7)]
    days = [{'day': day.strftime('%A').lower(), 'date': str(day)} for day in week]
    selected_day = request.GET.get('day', '').lower() or days[0]['day']
    return Response({'days': days, 'selected_day': selected_day, **_slots(request.user.profile, selected_day)})


@endpoint(['POST'], 'doctor', 'nurse')
def save_work_hours(request):
    """Accepts {"day": "monday", "times": ["09:00"]} or {"days": {"monday": ["09:00"]}}."""
    hours = request.data.get('days') or {str(request.data.get('day')).lower(): request.data.get('times', [])}
    if not isinstance(hours, dict) or not all(isinstance(times, list) for times in hours.values()):
        return _error('Send the times of each day as a list.')
    services.set_hours(request.user.profile, hours)
    return Response({'message': 'Time slots saved successfully', 'saved': hours})


@endpoint(['DELETE'], 'doctor', 'nurse')
def delete_work_hour(request, slot_id):
    get_object_or_404(request.user.profile.slots, pk=slot_id).delete()
    return Response({'message': 'Time slot deleted successfully'})


@endpoint(['POST', 'PUT'], 'nurse')
def save_service(request, service_id=None):
    me = request.user.profile
    service = get_object_or_404(me.nurse_services, pk=service_id) if service_id else None
    form = ServiceForm(request.data, instance=service)
    if not form.is_valid():
        return _error(first_error(form))
    form.instance.nurse = me
    saved = form.save()
    return Response({
        'message': 'Service updated successfully' if service_id else 'Service added successfully',
        'service': _service(saved),
    }, status=200 if service_id else 201)


@endpoint(['DELETE'], 'nurse')
def delete_service(request, service_id):
    get_object_or_404(request.user.profile.nurse_services, pk=service_id).delete()
    return Response({'message': 'Service deleted successfully'})


# ── Patients and donors ──────────────────────────────────────

@endpoint(['GET'], 'patient', 'donor')
def patient_dashboard(request):
    me = request.user.profile
    doctor, nurse = _counts(me.doctor_requests), _counts(me.nurse_requests)
    return Response({
        'name': request.user.get_full_name(),
        'profile_pic': _picture(me),
        'email': request.user.email,
        'phone_number': me.phone_number,
        'governorate': me.get_governorate_display(),
        'address': me.address,
        'doctor': doctor,
        'nurse': nurse,
        'combined': {name: doctor[name] + nurse[name] for name in doctor},
    })


@endpoint(['GET'], 'patient', 'donor')
def my_visits(request, category, type):
    if category not in services.VISITS:
        return _error('Invalid category or type.')
    if type == 'booking':
        data = {
            f'{category}s': [_provider(found, category) for found in services.VISIBLE[category]()],
            'governorates': GOVERNORATES,
        }
        if category == 'doctor':
            data['specializations'] = SPECIFICATIONS
        return Response(data)
    visits = services.VISITS[category].objects.filter(**{request.user.role: request.user.profile})
    return _visit_lists(visits, type, for_provider=False, done_name='done')


@endpoint(['GET', 'POST'], 'patient', 'donor')
def book(request, kind, provider_id):
    provider = get_object_or_404(services.VISIBLE[kind](), pk=provider_id)
    if request.method == 'POST':
        form = PlaceForm(request.data)
        if not form.is_valid():
            return _error(first_error(form))
        chosen = request.data.get('services', [])
        if not isinstance(chosen, list) or not all(str(pk).isdigit() for pk in chosen):
            return _error('Choose at least one service.')
        visit = services.book(
            request.user.profile, provider.pk, kind,
            day=request.data.get('date'), slot=request.data.get('time'),
            description=form.cleaned_data['disease_description'],
            governorate=form.cleaned_data['governorate'], address=form.cleaned_data['address'],
            service_ids=chosen,
        )
        return Response({'message': 'Appointment booked successfully', 'id': visit.id}, status=201)

    days, all_slots = [], {}
    for day, times in services.free_times(provider, kind):
        name = day.strftime('%A').lower()
        days.append({'day': name, 'full_date': day.isoformat(), 'date_num': f'{day:%d}', 'month': f'{day:%b}'.upper()})
        all_slots[name] = {
            'morning': [f'{slot:%H:%M}' for slot in times if slot < time(12)],
            'evening': [f'{slot:%H:%M}' for slot in times if slot >= time(12)],
        }
    data = {kind: _provider(provider, kind), 'days': days, 'all_slots': all_slots, 'governorates': GOVERNORATES}
    if kind == 'nurse':
        data['services'] = data['nurse']['services']
    return Response(data)


@endpoint(['POST'], 'patient', 'donor')
def my_visit_action(request, kind, request_id, action):
    visit = get_object_or_404(
        services.VISITS[kind], pk=request_id, **{request.user.role: request.user.profile})
    if action == 'cancel':
        services.cancel(visit)
        return Response({'message': 'Request cancelled'})
    if action == 'reschedule':
        services.accept_new_time(visit)
        return Response({'message': 'Reschedule accepted'})
    if action == 'rate':
        services.rate(visit, request.data.get('stars'), str(request.data.get('feedback', '')))
        return Response({'message': 'Rating saved'})
    services.mark_done(visit, 'patient_done')
    return Response({'message': 'Marked as done', 'status': visit.status})

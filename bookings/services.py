"""The rules for booking a doctor or nurse visit. The website and the API both call these.

    pending ──accept──► accepted ──both sides confirm──► completed (provider is paid)
       │  ▲                │
       │  └─ edited ◄──────┼── provider suggests another time while pending
       └──reject/cancel/no answer──► rejected or cancelled (money goes back)
"""
from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.utils import dateformat, timezone

from accounts.models import DAY, Rate
from doctor.models import DoctorRequest
from nurse.models import NurseRequest
from wallet.services import hold_payment, provider_share, refund_payment, release_payment
from wallet.services.notification_service import notify
from wallet.services.provider_visibility_service import visible_doctors, visible_nurses

from .models import ACCEPTED, ACTIVE, CANCELLED, COMPLETED, EDITED, PENDING, REJECTED

VISITS = {'doctor': DoctorRequest, 'nurse': NurseRequest}
VISIBLE = {'doctor': visible_doctors, 'nurse': visible_nurses}

# An accepted visit can still be cancelled by the patient until this long before it starts.
FREE_CANCEL = timedelta(hours=2)


class BookingError(Exception):
    """The message is safe to show to the user."""


def free_times(provider, kind):
    """[(date, [time, ...]), ...] for the next seven days, without past or taken times."""
    now = timezone.localtime()
    days = [now.date() + timedelta(days=n) for n in range(7)]
    taken = set(
        VISITS[kind].objects
        .filter(**{kind: provider}, status__in=ACTIVE, date__in=days)
        .values_list('date', 'time')
    )
    slots = {}
    for day, slot in provider.slots.order_by('time').values_list('day', 'time').distinct():
        slots.setdefault(day, []).append(slot)

    result = []
    for day in days:
        times = [
            slot for slot in slots.get(day.strftime('%A').lower(), [])
            if (day, slot) not in taken and (day > now.date() or slot > now.time())
        ]
        if times:
            result.append((day, times))
    return result


def add_free_times(people, kind):
    """For a list page: each person gets `days`, up to three days with up to three free times."""
    people = list(people)
    for person in people:
        person.days = [(day, times[:3]) for day, times in free_times(person, kind)[:3]]
    return people


def _parse_time(value):
    try:
        return value if isinstance(value, time) else time.fromisoformat(str(value))
    except ValueError:
        raise BookingError('Choose a time from the list.') from None


def _parse_date(value):
    try:
        return datetime.fromisoformat(str(value)).date()
    except ValueError:
        raise BookingError('Choose a day from the list.') from None


def _check_free(provider, kind, day, slot):
    if slot not in dict(free_times(provider, kind)).get(day, []):
        raise BookingError('This time is not free. Choose another one.')


@transaction.atomic
def book(requester, provider_id, kind, *, day, slot, description, governorate, address, service_ids=()):
    """Ask for a visit and hold its price from the wallet of `requester` (a patient or donor)."""
    provider = VISIBLE[kind]().filter(pk=provider_id).first()
    if provider is None:
        raise BookingError('This provider is not taking visits now.')
    if not description.strip() or not address.strip():
        raise BookingError('Describe what you need and where to come.')

    day, slot = _parse_date(day), _parse_time(slot)
    _check_free(provider, kind, day, slot)

    if kind == 'doctor':
        services, total = [], provider.price
    else:
        services = list(provider.nurse_services.filter(pk__in=service_ids))
        if not services:
            raise BookingError('Choose at least one service.')
        total = sum(service.price for service in services)

    visit = VISITS[kind](
        **{requester.user.role: requester, kind: provider},
        date=day, time=slot, disease_description=description.strip(),
        governorate=governorate, address=address.strip(),
        total_price=total, net_income=provider_share(total),
    )
    try:
        with transaction.atomic():
            visit.save()
    except IntegrityError:  # someone else took it a moment ago
        raise BookingError('This time is not free. Choose another one.') from None
    if kind == 'nurse':
        visit.service.set(services)

    try:
        hold_payment(visit, f'{kind.capitalize()} visit with {provider.user.get_full_name()}')
    except ValueError as error:
        raise BookingError(str(error)) from None
    notify(visit.earner, 'New visit request', f'{visit.requester_name} asks for a visit on {_when(visit)}.')
    return visit


def _when(visit):
    return f"{dateformat.format(visit.date, 'l j F')} at {dateformat.time_format(visit.time, 'g:i A')}"


def _move(visit, allowed, to, **changes):
    """Change the status only if it is still one of `allowed`, so two clicks cannot both win."""
    changed = type(visit).objects.filter(pk=visit.pk, status__in=allowed).update(status=to, **changes)
    if not changed:
        raise BookingError('This visit has already changed. Reload the page to see it.')
    visit.refresh_from_db()


def _check_not_past(visit):
    if visit.starts_at < timezone.now():
        raise BookingError('The time of this visit has passed.')


@transaction.atomic
def accept(visit):
    _check_not_past(visit)
    _move(visit, [PENDING], ACCEPTED)
    notify(visit.payer, 'Visit accepted', f'{visit.provider.user.get_full_name()} will come on {_when(visit)}.')


@transaction.atomic
def suggest_time(visit, slot):
    """The provider answers with another free time on the same day."""
    slot = _parse_time(slot)
    if slot == visit.time:
        return accept(visit)
    _check_free(visit.provider, visit.kind, visit.date, slot)
    try:
        with transaction.atomic():
            _move(visit, [PENDING, EDITED], EDITED, time=slot)
    except IntegrityError:
        raise BookingError('This time is not free. Choose another one.') from None
    notify(visit.payer, 'Another time was suggested', f'{visit.provider.user.get_full_name()} suggests {_when(visit)}.')


@transaction.atomic
def accept_new_time(visit):
    _check_not_past(visit)
    _move(visit, [EDITED], ACCEPTED)
    notify(visit.earner, 'New time accepted', f'{visit.requester_name} accepted {_when(visit)}.')


@transaction.atomic
def reject(visit):
    """The provider can also call off a visit that was already accepted."""
    visit.refresh_from_db()
    if visit.provider_done or visit.patient_done:
        raise BookingError('This visit was already marked as done.')
    _move(visit, ACTIVE, REJECTED)
    refund_payment(visit)
    notify(visit.payer, 'Visit rejected', f'The visit on {_when(visit)} will not happen. Your money is back in your wallet.')


def can_cancel(visit):
    if visit.status == ACCEPTED:
        return timezone.now() < visit.starts_at - FREE_CANCEL
    return visit.status in (PENDING, EDITED)


@transaction.atomic
def cancel(visit):
    if not can_cancel(visit):
        raise BookingError('It is too late to cancel this visit.')
    _move(visit, ACTIVE, CANCELLED)
    refund_payment(visit)
    notify(visit.earner, 'Visit cancelled', f'{visit.requester_name} cancelled the visit on {_when(visit)}.')


@transaction.atomic
def mark_done(visit, side):
    """`side` is 'patient_done' or 'provider_done'. The second one completes and pays the visit."""
    if timezone.now() < visit.starts_at:
        raise BookingError('You can confirm the visit after its time.')
    _move(visit, [ACCEPTED], ACCEPTED, **{side: True})
    if visit.patient_done and visit.provider_done:
        _move(visit, [ACCEPTED], COMPLETED)
        release_payment(visit)


@transaction.atomic
def rate(visit, stars, feedback=''):
    if str(stars) not in ('1', '2', '3', '4', '5'):
        raise BookingError('Choose from 1 to 5 stars.')
    first_time = type(visit).objects.filter(
        pk=visit.pk, status__in=[ACCEPTED, COMPLETED], patient_done=True, rated=False,
    ).update(rated=True)
    if not first_time:
        raise BookingError('You can rate a visit once, after it is done.')
    Rate.objects.create(rate=int(stars), feedback=feedback.strip(), **{visit.kind: visit.provider})


def close_unanswered(visits):
    """Refund requests whose time passed without an answer. Called when a list is opened."""
    now = timezone.localtime()
    for visit in visits.filter(status__in=[PENDING, EDITED], date__lte=now.date()):
        if visit.starts_at < now:
            with transaction.atomic():
                try:
                    _move(visit, [PENDING, EDITED], REJECTED)
                except BookingError:
                    continue
                refund_payment(visit)


@transaction.atomic
def set_hours(provider, hours):
    """Replace the hours of the given days. `hours` is {'monday': ['09:00', ...], ...}."""
    known_days = dict(DAY)
    for day, times in hours.items():
        if day not in known_days:
            raise BookingError('This day does not exist.')
        times = {_parse_time(value) for value in times if value}
        provider.slots.filter(day=day).delete()
        for slot in sorted(times):
            provider.slots.create(day=day, time=slot)

"""The rules for asking for blood and offering to donate."""
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.utils import timezone

from wallet.services.notification_service import notify

from .models import BloodDonationRequest, DonorOffer

REST_AFTER_DONATION = relativedelta(months=3)
NO_OFFERS_LIMIT = timedelta(hours=1)
NOT_ACCEPTED_LIMIT = timedelta(hours=3)


class BloodError(Exception):
    """The message is safe to show to the user."""


def blocking_request(user):
    """The request that stops `user` from making a new one, or None.

    An open request stops blocking after one hour without offers, or three
    hours if there were offers and none was accepted.
    """
    latest = user.blood_requests.filter(status__in=['open', 'matched']).order_by('-created_at').first()
    if latest is None or latest.status == 'matched':
        return latest
    limit = NOT_ACCEPTED_LIMIT if latest.offers.exists() else NO_OFFERS_LIMIT
    return latest if timezone.now() - latest.created_at < limit else None


@transaction.atomic
def ask(blood_request, user):
    """Save a new request. An older one that nobody answered is closed first."""
    if blocking_request(user):
        raise BloodError('You already have a request open. Close it before asking again.')
    for old in user.blood_requests.filter(status='open'):
        cancel(old)
    blood_request.requester = user
    blood_request.save()
    for donor in matching_donors(blood_request):
        notify(donor.user, f'{blood_request.blood_type} blood is needed',
               f'Someone in {blood_request.get_governorate_display()} needs your blood type.')
    return blood_request


def can_donate_from(donor):
    """The first day this donor can give blood again."""
    if donor.last_donation_date is None:
        return timezone.localdate()
    return donor.last_donation_date + REST_AFTER_DONATION


def matching_donors(blood_request):
    from accounts.models import Donor
    return Donor.objects.filter(
        blood_type=blood_request.blood_type, governorate=blood_request.governorate,
        user__is_active=True, user__is_Blocked=False,
    ).exclude(user=blood_request.requester).select_related('user')


def requests_for(donor):
    """Open requests this donor's blood type and governorate match, most urgent first."""
    urgency = {'critical': 0, 'urgent': 1, 'normal': 2}
    found = BloodDonationRequest.objects.filter(
        blood_type=donor.blood_type, governorate=donor.governorate, status='open',
    ).exclude(requester=donor.user).order_by('-created_at')
    return sorted(found, key=lambda item: urgency[item.condition])


@transaction.atomic
def offer(donor, blood_request):
    if can_donate_from(donor) > timezone.localdate():
        raise BloodError(f'You can donate again from {can_donate_from(donor):%d %B %Y}.')
    if blood_request not in requests_for(donor):
        raise BloodError('This request does not match you or is no longer open.')
    if donor.donation_offers.filter(status='accepted').exists():
        raise BloodError('Finish the donation you already agreed to first.')
    _, created = DonorOffer.objects.get_or_create(donor=donor, request=blood_request)
    if created:
        notify(blood_request.requester, 'A donor offered to help', f'{donor.user.get_full_name()} can donate {donor.blood_type}.')


@transaction.atomic
def accept_offer(chosen):
    """Choose one donor. Other offers for this request, and other offers of this donor, end."""
    taken = BloodDonationRequest.objects.filter(pk=chosen.request_id, status='open').update(status='matched')
    if not taken or not DonorOffer.objects.filter(pk=chosen.pk, status='offered').update(status='accepted'):
        raise BloodError('This offer is no longer open.')
    DonorOffer.objects.filter(status='offered', request=chosen.request_id).update(status='rejected')
    DonorOffer.objects.filter(status='offered', donor=chosen.donor_id).update(status='rejected')
    notify(chosen.donor.user, 'Your offer was accepted',
           f'Call {chosen.request.requester.get_full_name()} to agree on the hospital and the time.')


@transaction.atomic
def confirm(offer, by_donor):
    """Both sides confirm. The second one completes the donation and starts the donor's rest."""
    offer.refresh_from_db()
    if offer.status != 'accepted':
        raise BloodError('This donation is already closed.')
    if by_donor:
        offer.donor_done = True
        offer.save(update_fields=['donor_done'])
    else:
        offer.request.requester_done = True
        offer.request.save(update_fields=['requester_done'])
    if offer.donor_done and offer.request.requester_done:
        offer.status = offer.request.status = 'completed'
        offer.save(update_fields=['status'])
        offer.request.save(update_fields=['status'])
        offer.donor.last_donation_date = timezone.localdate()
        offer.donor.save(update_fields=['last_donation_date'])


@transaction.atomic
def cancel(blood_request):
    if not BloodDonationRequest.objects.filter(
            pk=blood_request.pk, status__in=['open', 'matched']).update(status='cancelled'):
        raise BloodError('This request is already closed.')
    for item in blood_request.offers.filter(status__in=['offered', 'accepted']).select_related('donor__user'):
        notify(item.donor.user, 'Blood is no longer needed', 'The person closed the request. Thank you for offering.')
    blood_request.offers.filter(status__in=['offered', 'accepted']).update(status='rejected')

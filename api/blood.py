"""Blood donation endpoints for the mobile app. The rules are in donor/services.py."""
from django.shortcuts import get_object_or_404
from rest_framework.response import Response

from accounts.forms import first_error
from accounts.models import ROLES
from donor import services
from donor.forms import BloodRequestForm
from donor.models import BloodDonationRequest, DonorOffer

from .visits import _picture, endpoint

EVERY_ROLE = [role for role, _ in ROLES]


# ── How things look in JSON ──────────────────────────────────

def _need(item):
    """What a donor may read before the requester accepts them: no name, phone or address."""
    return {
        'id': item.id,
        'blood_type': item.blood_type,
        'condition': item.condition,
        'governorate': item.get_governorate_display(),
        'medical_condition': item.medical_condition,
        'status': item.status,
        'created_at': item.created_at,
    }


def _my_request(item):
    return {**_need(item), 'address': item.address, 'requester_done': item.requester_done}


def _offer_for_requester(offer):
    return {
        'id': offer.id,
        'status': offer.status,
        'donor_name': offer.donor.user.get_full_name(),
        'donor_pic': _picture(offer.donor),
        'donor_phone': offer.donor.phone_number if offer.status == 'accepted' else '',
        'donor_done': offer.donor_done,
    }


def _offer_for_donor(offer):
    data = {'id': offer.id, 'status': offer.status, 'donor_done': offer.donor_done, 'request': _need(offer.request)}
    accepted = offer.status == 'accepted'
    data['requester_name'] = offer.request.requester.get_full_name() if accepted else ''
    data['requester_phone'] = offer.request.requester_phone if accepted else ''
    data['address'] = offer.request.address if accepted else ''
    return data


# ── Asking for blood ─────────────────────────────────────────

def _find_mine(request, request_id):
    return get_object_or_404(BloodDonationRequest, pk=request_id, requester=request.user)


@endpoint(['GET', 'POST'], *EVERY_ROLE)
def my_requests(request):
    if request.method == 'POST':
        form = BloodRequestForm(request.data)
        if not form.is_valid():
            raise services.BloodError(first_error(form))
        item = services.ask(form.save(commit=False), request.user)
        return Response({'message': 'Your request is open. Matching donors were told.', 'id': item.id}, status=201)
    mine = request.user.blood_requests.order_by('-created_at')
    return Response({'requests': [_my_request(item) for item in mine]})


@endpoint(['GET'], *EVERY_ROLE)
def my_request(request, request_id):
    item = _find_mine(request, request_id)
    offers = item.offers.exclude(status='rejected').select_related('donor__user')
    return Response({**_my_request(item), 'offers': [_offer_for_requester(offer) for offer in offers]})


@endpoint(['POST'], *EVERY_ROLE)
def cancel(request, request_id):
    services.cancel(_find_mine(request, request_id))
    return Response({'message': 'Request closed'})


@endpoint(['POST'], *EVERY_ROLE)
def accept_offer(request, request_id, offer_id):
    item = _find_mine(request, request_id)
    services.accept_offer(get_object_or_404(item.offers, pk=offer_id))
    return Response({'message': 'Offer accepted'})


@endpoint(['POST'], *EVERY_ROLE)
def requester_done(request, request_id):
    item = _find_mine(request, request_id)
    offer = get_object_or_404(item.offers, status='accepted')
    services.confirm(offer, by_donor=False)
    return Response({'message': 'Marked as done', 'status': offer.request.status})


# ── Donating ─────────────────────────────────────────────────

@endpoint(['GET'], 'donor')
def needed(request):
    """Open requests that match this donor, and the offers they already made."""
    me = request.user.profile
    offered = set(me.donation_offers.values_list('request_id', flat=True))
    my_offers = me.donation_offers.exclude(status='rejected').select_related('request__requester')
    return Response({
        'can_donate_from': services.can_donate_from(me),
        'needed': [{**_need(item), 'offered': item.id in offered} for item in services.requests_for(me)],
        'my_offers': [_offer_for_donor(offer) for offer in my_offers.order_by('-created_at')],
    })


@endpoint(['POST'], 'donor')
def offer(request, request_id):
    services.offer(request.user.profile, get_object_or_404(BloodDonationRequest, pk=request_id))
    return Response({'message': 'Thank you. We told the person who asked.'})


@endpoint(['POST'], 'donor')
def donor_done(request, request_id):
    offer = get_object_or_404(DonorOffer, request=request_id, donor=request.user.profile)
    services.confirm(offer, by_donor=True)
    return Response({'message': 'Marked as done', 'status': offer.request.status})

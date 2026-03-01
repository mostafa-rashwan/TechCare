from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import ROLES

from . import services
from .forms import BloodRequestForm
from .models import BloodDonationRequest, DonorOffer

EVERY_ROLE = [role for role, _ in ROLES]


@role_required(*EVERY_ROLE)
def blood(request):
    """My requests, and for a donor also the people who need their blood type."""
    context = {'my_requests': request.user.blood_requests.order_by('-created_at').prefetch_related('offers')}
    if request.user.role == 'donor':
        donor = request.user.profile
        free_from = services.can_donate_from(donor)
        context |= {
            'donor': donor,
            'resting_until': free_from if free_from > timezone.localdate() else None,
            'needed': services.requests_for(donor),
            'offered': set(donor.donation_offers.values_list('request_id', flat=True)),
            'my_offers': donor.donation_offers.exclude(status='rejected').select_related('request__requester').order_by('-created_at'),
        }
    return render(request, 'donor/blood.html', context)


@role_required(*EVERY_ROLE)
def new_request(request):
    form = BloodRequestForm(request.POST or None, initial={'governorate': request.user.profile.governorate})
    if request.method == 'POST' and form.is_valid():
        try:
            blood_request = services.ask(form.save(commit=False), request.user)
        except services.BloodError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, 'Your request is open. Matching donors were told.')
            return redirect('blood_request', blood_request.pk)
    return render(request, 'donor/new_request.html', {'form': form})


@role_required(*EVERY_ROLE)
def blood_request(request, request_id):
    item = get_object_or_404(BloodDonationRequest, pk=request_id, requester=request.user)
    return render(request, 'donor/request.html', {
        'item': item, 'offers': item.offers.exclude(status='rejected').select_related('donor__user'),
    })


@require_POST
@role_required(*EVERY_ROLE)
def request_action(request, request_id, action):
    item = get_object_or_404(BloodDonationRequest, pk=request_id, requester=request.user)
    try:
        if action == 'cancel':
            services.cancel(item)
        elif action == 'accept':
            services.accept_offer(get_object_or_404(item.offers, pk=request.POST.get('offer')))
        elif action == 'done':
            services.confirm(get_object_or_404(item.offers, status='accepted'), by_donor=False)
        else:
            raise Http404
    except services.BloodError as error:
        messages.error(request, str(error))
    return redirect('blood_request', item.pk)


@require_POST
@role_required('donor')
def donor_action(request, request_id, action):
    donor = request.user.profile
    try:
        if action == 'offer':
            services.offer(donor, get_object_or_404(BloodDonationRequest, pk=request_id))
            messages.success(request, 'Thank you. We told the person who asked.')
        elif action == 'done':
            services.confirm(get_object_or_404(DonorOffer, request=request_id, donor=donor), by_donor=True)
        else:
            raise Http404
    except services.BloodError as error:
        messages.error(request, str(error))
    return redirect('blood')

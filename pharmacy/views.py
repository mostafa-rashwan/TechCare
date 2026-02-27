from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required

from . import services
from .forms import DeliveryForm, MedicineForm, PharmacySearchForm
from .models import ACCEPTED, CANCELLED, COMPLETED, DELIVERED, PENDING, REJECTED, Order

TABS = (
    ('open', 'Open', (PENDING, ACCEPTED, DELIVERED)),
    ('completed', 'Received', (COMPLETED,)),
    ('closed', 'Closed', (REJECTED, CANCELLED)),
)
BUYERS = ('patient', 'donor')


# ── Buying ───────────────────────────────────────────────────

def pharmacies(request):
    form = PharmacySearchForm(request.GET)
    found = services.search_pharmacies(**form.cleaned_data) if form.is_valid() else services.visible_pharmacies()
    return render(request, 'pharmacy/pharmacies.html', {'form': form, 'pharmacies': found})


def pharmacy(request, pharmacist_id):
    """Everyone can look at the shelf. A patient or donor can order from it."""
    shop = get_object_or_404(services.visible_pharmacies(), pk=pharmacist_id)
    medicines = list(shop.medicines.filter(stock__gt=0))
    can_order = request.user.is_authenticated and request.user.role in BUYERS and request.user.profile is not None
    form = None
    if can_order:
        me = request.user.profile
        form = DeliveryForm(request.POST or None, initial={
            'phone_number': me.phone_number, 'governorate': me.governorate, 'address': me.address})
        for medicine in medicines:
            medicine.chosen = request.POST.get(f'medicine-{medicine.pk}', '')
        if request.method == 'POST' and form.is_valid():
            quantities = {item.pk: int(item.chosen) for item in medicines if item.chosen.isdecimal()}
            try:
                services.order(request.user, shop, quantities, **form.cleaned_data)
            except services.OrderError as error:
                form.add_error(None, str(error))
            else:
                messages.success(request, 'Your order is sent. The price is held from your wallet.')
                return redirect('my_orders')
    return render(request, 'pharmacy/pharmacy.html', {'shop': shop, 'medicines': medicines, 'form': form})


# ── Orders ───────────────────────────────────────────────────

def _order_list(request, template, orders):
    services.close_unanswered(orders)
    tab = request.GET.get('show', 'open')
    statuses = {name: allowed for name, _, allowed in TABS}.get(tab)
    if statuses is None:
        raise Http404
    return render(request, template, {
        'orders': orders.filter(status__in=statuses).prefetch_related('items'),
        'tab': tab, 'tabs': [(name, label) for name, label, _ in TABS],
    })


@role_required(*BUYERS)
def my_orders(request):
    return _order_list(request, 'pharmacy/my_orders.html', request.user.orders.select_related('pharmacist'))


@role_required('pharmacist')
def work_orders(request):
    return _order_list(request, 'pharmacy/work_orders.html', request.user.profile.orders.select_related('buyer'))


def _act(request, back, action, *args, success):
    try:
        action(*args)
    except services.OrderError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success)
    return redirect(back)


@require_POST
@role_required(*BUYERS)
def my_order_action(request, order_id, action):
    order = get_object_or_404(Order, pk=order_id, buyer=request.user)
    if action == 'cancel':
        return _act(request, 'my_orders', services.cancel, order, success='The order is cancelled and your money is back.')
    if action == 'received':
        return _act(request, 'my_orders', services.confirm, order, success='Thank you. The pharmacy is paid.')
    if action == 'rate':
        return _act(request, 'my_orders', services.rate, order, request.POST.get('stars'),
                    request.POST.get('feedback', ''), success='Your rating is saved.')
    raise Http404


@require_POST
@role_required('pharmacist')
def work_order_action(request, order_id, action):
    order = get_object_or_404(Order, pk=order_id, pharmacist=request.user.profile)
    if action == 'accept':
        return _act(request, 'work_orders', services.accept, order, success='The order is accepted.')
    if action == 'deliver':
        return _act(request, 'work_orders', services.deliver, order, success='Marked as delivered.')
    if action == 'reject':
        return _act(request, 'work_orders', services.reject, order, success='The order is rejected and the money returned.')
    raise Http404


# ── The pharmacist's shelf ───────────────────────────────────

@role_required('pharmacist')
def medicines(request, medicine_id=None):
    me = request.user.profile
    medicine = get_object_or_404(me.medicines, pk=medicine_id) if medicine_id else None
    form = MedicineForm(request.POST or None, request.FILES or None, instance=medicine)
    if request.method == 'POST' and form.is_valid():
        form.instance.pharmacist = me
        form.save()
        messages.success(request, 'The medicine is saved.')
        return redirect('medicines')
    return render(request, 'pharmacy/medicines.html', {
        'form': form, 'medicine': medicine, 'medicines': me.medicines.all(),
    })


@require_POST
@role_required('pharmacist')
def delete_medicine(request, medicine_id):
    get_object_or_404(request.user.profile.medicines, pk=medicine_id).delete()
    messages.success(request, 'The medicine is deleted.')
    return redirect('medicines')

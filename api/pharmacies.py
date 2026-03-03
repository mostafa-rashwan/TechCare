"""Pharmacy endpoints for the mobile app. The rules are in pharmacy/services.py."""
from django.shortcuts import get_object_or_404
from rest_framework.response import Response

from accounts.forms import first_error
from pharmacy import services
from pharmacy.forms import DeliveryForm, PharmacySearchForm
from pharmacy.models import ACCEPTED, DELIVERED, Order
from pharmacy.views import BUYERS, TABS

from .visits import _picture, endpoint


# ── How things look in JSON ──────────────────────────────────

def _pharmacy(shop):
    """`shop` comes from visible_pharmacies(), which adds the stars."""
    return {
        'id': shop.id,
        'name': shop.pharmacy_name,
        'governorate': shop.get_governorate_display(),
        'address': shop.pharmacy_address,
        'avg_rating': round(shop.stars or 0),
        'profile_pic': _picture(shop),
    }


def _medicine(medicine):
    return {
        'id': medicine.id,
        'name': medicine.name,
        'description': medicine.description,
        'price': str(medicine.price),
        'stock': medicine.stock,
        'picture': medicine.picture.url if medicine.picture else None,
    }


def _order(order):
    shop = order.pharmacist
    return {
        'id': order.id,
        'status': order.status,
        'payment': order.payment,
        'total_price': str(order.total_price),
        'created_at': order.created_at,
        'address': order.address,
        'governorate': order.get_governorate_display(),
        'pharmacy_name': shop.pharmacy_name if shop else 'Closed pharmacy',
        # The phone number is shared while the pharmacy is working on the order.
        'pharmacy_phone': shop.phone_number if shop and order.status in (ACCEPTED, DELIVERED) else '',
        'items': [{'name': item.name, 'price': str(item.price), 'quantity': item.quantity} for item in order.items.all()],
        'rated': order.rated,
    }


# ── Buying ───────────────────────────────────────────────────

@endpoint(['GET'], *BUYERS)
def pharmacies(request):
    form = PharmacySearchForm(request.GET)
    if not form.is_valid():
        raise services.OrderError(first_error(form))
    return Response({'pharmacies': [_pharmacy(shop) for shop in services.search_pharmacies(**form.cleaned_data)]})


@endpoint(['GET'], *BUYERS)
def pharmacy(request, pharmacist_id):
    shop = get_object_or_404(services.visible_pharmacies(), pk=pharmacist_id)
    medicines = shop.medicines.filter(stock__gt=0)
    return Response({'pharmacy': _pharmacy(shop), 'medicines': [_medicine(medicine) for medicine in medicines]})


@endpoint(['POST'], *BUYERS)
def order(request, pharmacist_id):
    """Accepts {"medicines": {"5": 2}, "phone_number": ..., "governorate": ..., "address": ...}: two of medicine 5."""
    shop = get_object_or_404(services.visible_pharmacies(), pk=pharmacist_id)
    form = DeliveryForm(request.data)
    if not form.is_valid():
        raise services.OrderError(first_error(form))
    chosen = request.data.get('medicines')
    if not isinstance(chosen, dict) or not all(
            str(pk).isdecimal() and str(count).isdecimal() for pk, count in chosen.items()):
        raise services.OrderError('Send how many you want of each medicine as whole numbers.')
    quantities = {int(pk): int(count) for pk, count in chosen.items()}
    new = services.order(request.user, shop, quantities, **form.cleaned_data)
    return Response({'message': 'Your order is sent. The price is held from your wallet.', 'id': new.id}, status=201)


# ── My orders ────────────────────────────────────────────────

@endpoint(['GET'], *BUYERS)
def my_orders(request):
    """?show=open, completed or closed, like the tabs on the website."""
    statuses = {name: allowed for name, _, allowed in TABS}.get(request.GET.get('show', 'open'))
    if statuses is None:
        raise services.OrderError("Use 'open', 'completed' or 'closed'.")
    mine = request.user.orders.select_related('pharmacist').prefetch_related('items')
    services.close_unanswered(mine)
    return Response({'orders': [_order(item) for item in mine.filter(status__in=statuses)]})


@endpoint(['POST'], *BUYERS)
def my_order_action(request, order_id, action):
    item = get_object_or_404(Order, pk=order_id, buyer=request.user)
    if action == 'cancel':
        services.cancel(item)
    elif action == 'received':
        services.confirm(item)
    else:
        services.rate(item, request.data.get('stars'), str(request.data.get('feedback', '')))
    return Response({'message': 'Saved', 'status': item.status})

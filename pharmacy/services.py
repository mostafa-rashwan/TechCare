"""The rules for ordering medicines.

    pending ──accept──► accepted ──deliver──► delivered ──buyer confirms──► completed (pharmacy is paid)
       └── reject, cancel or no answer in two days ──► stock and money go back
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Avg, Count, Exists, F, OuterRef, Prefetch
from django.utils import timezone

from accounts.models import Pharmacist, Rate
from wallet.services import hold_payment, provider_share, refund_payment, release_payment
from wallet.services.notification_service import notify

from .models import ACCEPTED, CANCELLED, COMPLETED, DELIVERED, PENDING, REJECTED, Medicine, Order

ANSWER_WITHIN = timedelta(days=2)


class OrderError(Exception):
    """The message is safe to show to the user."""


def visible_pharmacies():
    """Approved pharmacies that have something to sell."""
    in_stock = Medicine.objects.filter(pharmacist=OuterRef('pk'), stock__gt=0)
    return (
        Pharmacist.objects
        .filter(Exists(in_stock), user__is_verified=True, user__is_active=True, user__is_Blocked=False)
        .annotate(stars=Avg('rates__rate'), ratings=Count('rates', distinct=True))
        .select_related('user')
        .order_by(F('stars').desc(nulls_last=True), 'pharmacy_name')
    )


def search_pharmacies(governorate='', medicine=''):
    found = visible_pharmacies()
    if governorate:
        found = found.filter(governorate=governorate)
    if medicine:
        found = found.filter(
            pk__in=Medicine.objects.filter(name__icontains=medicine, stock__gt=0).values('pharmacist'))
    return found.prefetch_related(Prefetch('medicines', Medicine.objects.filter(stock__gt=0), to_attr='in_stock'))


def listing_problems(pharmacist):
    problems = []
    if not pharmacist.user.is_verified:
        problems.append('An admin is still checking your documents.')
    if not pharmacist.medicines.filter(stock__gt=0).exists():
        problems.append('Add at least one medicine that is in stock.')
    return problems


@transaction.atomic
def order(buyer, pharmacist, quantities, *, phone_number, governorate, address):
    """`quantities` is {medicine id: how many}. Takes the stock and holds the price."""
    if not visible_pharmacies().filter(pk=pharmacist.pk).exists():
        raise OrderError('This pharmacy is not taking orders now.')
    quantities = {pk: count for pk, count in quantities.items() if count > 0}
    medicines = [medicine for medicine in pharmacist.medicines.all() if medicine.pk in quantities]
    if not medicines or len(medicines) != len(quantities):
        raise OrderError('Choose how many you want of at least one medicine.')

    for medicine in medicines:
        wanted = quantities[medicine.pk]
        # The check and the change are one query, so two buyers cannot take the last box.
        if not Medicine.objects.filter(pk=medicine.pk, stock__gte=wanted).update(stock=F('stock') - wanted):
            raise OrderError(f'There are only {medicine.stock} of {medicine.name} left.')

    total = sum(medicine.price * quantities[medicine.pk] for medicine in medicines)
    new = Order.objects.create(
        buyer=buyer, pharmacist=pharmacist, phone_number=phone_number, governorate=governorate,
        address=address, total_price=total, net_income=provider_share(total),
    )
    for medicine in medicines:
        new.items.create(medicine=medicine, name=medicine.name, price=medicine.price, quantity=quantities[medicine.pk])
    try:
        hold_payment(new, f'Medicines from {pharmacist.pharmacy_name}')
    except ValueError as error:
        raise OrderError(str(error)) from None
    notify(pharmacist.user, 'New order', f'{buyer.get_full_name()} ordered for {total} EGP.')
    return new


def _move(order, allowed, to):
    """Change the status only if it is still one of `allowed`, so two clicks cannot both win."""
    if not Order.objects.filter(pk=order.pk, status__in=allowed).update(status=to):
        raise OrderError('This order has already changed. Reload the page to see it.')
    order.refresh_from_db()


def return_everything(order):
    for item in order.items.exclude(medicine=None):
        Medicine.objects.filter(pk=item.medicine_id).update(stock=F('stock') + item.quantity)
    refund_payment(order)


@transaction.atomic
def accept(order):
    _move(order, [PENDING], ACCEPTED)
    notify(order.buyer, 'Order accepted', f'{order.pharmacist.pharmacy_name} is preparing your order.')


@transaction.atomic
def deliver(order):
    _move(order, [ACCEPTED], DELIVERED)
    notify(order.buyer, 'Order delivered', 'Confirm that you received it, so the pharmacy is paid.')


@transaction.atomic
def reject(order):
    _move(order, [PENDING, ACCEPTED], REJECTED)
    return_everything(order)
    notify(order.buyer, 'Order rejected', f'{order} was rejected. Your money is back in your wallet.')


@transaction.atomic
def cancel(order):
    _move(order, [PENDING], CANCELLED)
    return_everything(order)
    notify(order.earner, 'Order cancelled', f'{order.buyer.get_full_name()} cancelled order {order.pk}.')


@transaction.atomic
def confirm(order):
    _move(order, [DELIVERED], COMPLETED)
    release_payment(order)


@transaction.atomic
def rate(order, stars, feedback=''):
    if str(stars) not in ('1', '2', '3', '4', '5'):
        raise OrderError('Choose from 1 to 5 stars.')
    if not Order.objects.filter(pk=order.pk, status=COMPLETED, rated=False).update(rated=True):
        raise OrderError('You can rate an order once, after you receive it.')
    Rate.objects.create(rate=int(stars), feedback=feedback.strip(), pharmacist=order.pharmacist)


def close_unanswered(orders):
    """Give back what was ordered from a pharmacy that did not answer. Called when a list is opened."""
    for late in orders.filter(status=PENDING, created_at__lt=timezone.now() - ANSWER_WITHIN):
        with transaction.atomic():
            try:
                _move(late, [PENDING], REJECTED)
            except OrderError:
                continue
            return_everything(late)

"""Which doctors and nurses patients can see.

They need an admin's approval, working hours, a price, and at least 20% of that
price in their wallet. For a nurse the price is the most expensive service.
"""
from decimal import Decimal

from django.db.models import Avg, Count, DecimalField, Exists, ExpressionWrapper, F, Max, Min, OuterRef

from accounts.models import Doctor, Nurse, TimeSlots
from wallet.constants import VISIBILITY_PERCENT


def _visible(model, slot_field, price):
    needed = ExpressionWrapper(
        F('top_price') * VISIBILITY_PERCENT / Decimal(100), output_field=DecimalField(max_digits=12, decimal_places=2))
    return (
        model.objects
        .filter(user__is_verified=True, user__is_active=True, user__is_Blocked=False)
        .filter(Exists(TimeSlots.objects.filter(**{slot_field: OuterRef('pk')})))
        .annotate(top_price=Max(price), lowest_price=Min(price), stars=Avg('rates__rate'), ratings=Count('rates', distinct=True))
        .filter(top_price__gt=0, user__wallet__balance__gte=needed)
        .select_related('user')
        .order_by(F('stars').desc(nulls_last=True), 'pk')
    )


def visible_doctors():
    return _visible(Doctor, 'doctor', 'price')


def visible_nurses():
    return _visible(Nurse, 'nurse', 'nurse_services__price').prefetch_related('nurse_services')


def visibility_problems(profile):
    """What a doctor or nurse still has to do before patients can see them."""
    problems = []
    if not profile.user.is_verified:
        problems.append('An admin is still checking your documents.')
    if not profile.slots.exists():
        problems.append('Add your working hours.')

    is_doctor = profile.user.role == 'doctor'
    price = profile.price if is_doctor else profile.nurse_services.aggregate(top=Max('price'))['top']
    if not price:
        problems.append('Set the price of a visit.' if is_doctor else 'Add at least one service with a price.')
    else:
        needed = (price * VISIBILITY_PERCENT / 100).quantize(Decimal('0.01'))
        balance = profile.user.wallet.balance
        if balance < needed:
            problems.append(f'Keep at least {needed} EGP in your wallet. It has {balance} EGP now.')
    return problems

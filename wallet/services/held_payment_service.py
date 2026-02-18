"""Paying for a visit or an order.

The payer pays when they ask. TechCare holds the amount, then either gives it
back or pays the provider. `item.payment` records which of these happened, and
each step checks it first, so nothing is paid or refunded twice.
"""
from decimal import Decimal

from wallet.constants import PLATFORM_FEE_PERCENT
from wallet.models import Wallet

from .wallet_service import charge_wallet, pay_provider, refund_wallet


def provider_share(total):
    """What the provider receives after the TechCare fee."""
    fee = (total * PLATFORM_FEE_PERCENT / 100).quantize(Decimal('0.01'))
    return total - fee


def _wallet(user):
    return Wallet.objects.get_or_create(user=user)[0]


def _move(item, expected, to):
    changed = type(item).objects.filter(pk=item.pk, payment=expected).update(payment=to)
    item.payment = to if changed else item.payment
    return bool(changed)


def hold_payment(item, description):
    if _move(item, 'none', 'held'):
        charge_wallet(_wallet(item.payer), item.total_price, description, item.reference)


def refund_payment(item):
    if item.payer and _move(item, 'held', 'refunded'):
        refund_wallet(_wallet(item.payer), item.total_price, f'Refund: {item}', item.reference)


def release_payment(item):
    if item.earner and _move(item, 'held', 'released'):
        pay_provider(_wallet(item.earner), item.total_price, item.net_income, str(item), item.reference)

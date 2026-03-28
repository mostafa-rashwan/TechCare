"""
wallet/services/notification_service.py
────────────────────────────────────────
Centralized notification creation for all wallet events.

All wallet operations that affect balance call these functions
so notifications are consistent and easy to extend (e.g. push
notifications, email, SMS) in one place.
"""
from decimal import Decimal
from wallet.models import Notification, Wallet


# ─────────────────────────────────────────────
#  Core creator
# ─────────────────────────────────────────────

def create_notification(
    wallet: Wallet,
    notif_type: str,
    title: str,
    message: str,
) -> Notification:
    """
    Persist a notification for the given wallet.
    This is the single entry point — all other helpers call this.
    """
    return Notification.objects.create(
        wallet=wallet,
        notif_type=notif_type,
        title=title,
        message=message,
    )


def send_wallet_notification(wallet: Wallet, notif_type: str, title: str, message: str) -> Notification:
    return create_notification(wallet, notif_type, title, message)


# ─────────────────────────────────────────────
#  Event-specific helpers
# ─────────────────────────────────────────────

def notify_deposit_success(wallet: Wallet, amount: Decimal, new_balance: Decimal) -> Notification:
    return send_wallet_notification(
        wallet,
        notif_type='deposit',
        title='Money added',
        message=(
            f"{amount:,.2f} EGP was added to your wallet. "
            f"You now have {new_balance:,.2f} EGP."
        ),
    )


def notify_withdraw_success(wallet: Wallet, amount: Decimal, new_balance: Decimal) -> Notification:
    return send_wallet_notification(
        wallet,
        notif_type='withdraw',
        title='Money withdrawn',
        message=(
            f"{amount:,.2f} EGP left your wallet. "
            f"You now have {new_balance:,.2f} EGP."
        ),
    )


def notify_payment_deducted(wallet: Wallet, amount: Decimal, description: str) -> Notification:
    return send_wallet_notification(
        wallet,
        notif_type='payment',
        title='Paid from your wallet',
        message=f"{amount:,.2f} EGP: {description}.",
    )


def notify_refund_received(wallet: Wallet, amount: Decimal) -> Notification:
    return send_wallet_notification(
        wallet,
        notif_type='deposit',
        title='Money returned',
        message=f"{amount:,.2f} EGP is back in your wallet.",
    )


def notify_earning(wallet: Wallet, amount: Decimal, description: str) -> Notification:
    return send_wallet_notification(
        wallet, 'deposit', 'You were paid', f"{amount:,.2f} EGP: {description}.",
    )


def notify_deposit_rejected(wallet: Wallet, amount: Decimal, reason: str = '') -> Notification:
    msg = f"Your deposit request of {amount:.2f} EGP was rejected."
    if reason:
        msg += f" Reason: {reason}"
    return send_wallet_notification(wallet, 'info', 'Deposit rejected', msg)


def notify_withdraw_rejected(wallet: Wallet, amount: Decimal, reason: str = '') -> Notification:
    msg = f"Your withdrawal request of {amount:.2f} EGP was rejected."
    if reason:
        msg += f" Reason: {reason}"
    return send_wallet_notification(wallet, 'info', 'Withdrawal rejected', msg)


def notify_welcome(wallet: Wallet) -> Notification:
    return send_wallet_notification(
        wallet,
        notif_type='info',
        title='Your wallet is ready',
        message=(
            'Add test money, then pay for visits and medicines from it.'
        ),
    )


def notify(user, title: str, message: str) -> None:
    """A message about a visit, an order or a blood request."""
    if user:
        wallet, _ = Wallet.objects.get_or_create(user=user)
        create_notification(wallet, 'info', title, message)

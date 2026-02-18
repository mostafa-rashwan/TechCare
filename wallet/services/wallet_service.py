"""Every change to a wallet balance, and the deposit and withdrawal requests."""
from decimal import Decimal
from django.db import transaction as db_transaction
from django.db.models import Sum
from django.utils import timezone

from wallet.models import (
    Wallet, Transaction, LedgerEntry,
    DepositRequest, WithdrawRequest,
)
from wallet.constants import (
    MIN_DEPOSIT_AMOUNT, MAX_DEPOSIT_AMOUNT,
    MIN_WITHDRAW_AMOUNT, MAX_WITHDRAW_AMOUNT,
    DAILY_WITHDRAW_LIMIT,
    TXN_TO_LEDGER,
)
from wallet.services.notification_service import (
    notify_deposit_success,
    notify_withdraw_success,
    notify_payment_deducted,
    notify_refund_received,
    notify_earning,
    notify_deposit_rejected,
    notify_withdraw_rejected,
)


# ─────────────────────────────────────────────
#  Internal helpers
# ─────────────────────────────────────────────

def _validate_amount(amount: Decimal, min_val: Decimal, max_val: Decimal, label: str = 'Amount') -> None:
    """Raise ValueError if amount is outside allowed range."""
    if not isinstance(amount, Decimal):
        amount = Decimal(str(amount))
    if amount <= 0:
        raise ValueError(f"{label} must be positive.")
    if amount < min_val:
        raise ValueError(f"{label} must be at least {min_val:.2f} EGP.")
    if amount > max_val:
        raise ValueError(f"{label} cannot exceed {max_val:.2f} EGP.")


def _check_daily_withdraw_limit(wallet: Wallet, amount: Decimal) -> None:
    """Raise ValueError if today's withdrawals would exceed the daily limit."""
    today = timezone.now().date()
    today_total = (
        wallet.transactions
        .filter(
            transaction_type='withdraw',
            status='completed',
            created_at__date=today,
        )
        .aggregate(total=Sum('amount'))['total']
        or Decimal('0.00')
    )
    if today_total + amount > DAILY_WITHDRAW_LIMIT:
        remaining = DAILY_WITHDRAW_LIMIT - today_total
        raise ValueError(
            f"Daily withdrawal limit of {DAILY_WITHDRAW_LIMIT:.2f} EGP exceeded. "
            f"You can withdraw up to {max(remaining, Decimal('0.00')):.2f} EGP more today."
        )


# ─────────────────────────────────────────────
#  Balance changes
# ─────────────────────────────────────────────

@db_transaction.atomic
def _change_balance(wallet, transaction_type, amount, description, reference=''):
    """The only place that changes a balance. Writes the transaction and its ledger entry."""
    if amount <= 0:
        raise ValueError('The amount must be more than zero.')

    # Lock the row, so two payments at the same moment cannot use the same money.
    wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
    if not wallet.is_active:
        raise ValueError('This wallet is closed.')

    before = wallet.balance
    after = before + amount if transaction_type in Transaction.CREDITS else before - amount
    if after < 0:
        raise ValueError(f'Your wallet has {before:.2f} EGP and this needs {amount:.2f} EGP.')
    wallet.balance = after
    wallet.save(update_fields=['balance', 'updated_at'])

    txn = Transaction.objects.create(
        wallet=wallet, transaction_type=transaction_type, amount=amount,
        description=description, reference=reference, status='completed',
    )
    LedgerEntry.objects.create(
        wallet=wallet, transaction=txn, entry_type=TXN_TO_LEDGER[transaction_type], amount=amount,
        balance_before=before, balance_after=after, description=description, reference=reference,
    )
    return txn


def process_deposit(wallet, amount, description='', reference='', skip_validation=False):
    if not skip_validation:
        _validate_amount(amount, MIN_DEPOSIT_AMOUNT, MAX_DEPOSIT_AMOUNT, 'Deposit amount')
    txn = _change_balance(wallet, 'deposit', amount, description or 'Test money added', reference)
    notify_deposit_success(txn.wallet, amount, txn.wallet.balance)
    return txn


@db_transaction.atomic
def process_withdraw(wallet, amount, description='', reference='', skip_validation=False):
    if not skip_validation:
        _validate_amount(amount, MIN_WITHDRAW_AMOUNT, MAX_WITHDRAW_AMOUNT, 'Withdrawal amount')
        _check_daily_withdraw_limit(wallet, amount)
    txn = _change_balance(wallet, 'withdraw', amount, description or 'Withdrawal', reference)
    notify_withdraw_success(txn.wallet, amount, txn.wallet.balance)
    return txn


def charge_wallet(wallet, amount, description='', reference=''):
    txn = _change_balance(wallet, 'payment', amount, description, reference)
    notify_payment_deducted(txn.wallet, amount, description)
    return txn


def refund_wallet(wallet, amount, description='', reference=''):
    txn = _change_balance(wallet, 'refund', amount, description or 'Refund', reference)
    notify_refund_received(txn.wallet, amount)
    return txn


@db_transaction.atomic
def pay_provider(wallet, total, net_income, description='', reference=''):
    """Add the full price, then take the TechCare fee, so both show in the history."""
    txn = _change_balance(wallet, 'earning', total, description, reference)
    fee = total - net_income
    if fee > 0:
        _change_balance(wallet, 'deduction', fee, f'TechCare fee: {description}', reference)
    notify_earning(txn.wallet, net_income, description)
    return txn


# ─────────────────────────────────────────────
#  Deposit Request lifecycle
# ─────────────────────────────────────────────

def create_deposit_request(
    wallet: Wallet,
    amount: Decimal,
    cardholder_name: str = '',
    card_last4: str = '',
    card_type: str = 'visa',
    idempotency_key: str = '',
) -> DepositRequest:
    """
    Create a pending deposit request.
    If idempotency_key is provided and a request with it exists, return that one,
    so sending the same request twice adds the money once.
    """
    _validate_amount(amount, MIN_DEPOSIT_AMOUNT, MAX_DEPOSIT_AMOUNT, 'Deposit amount')

    # Idempotency check — prevent double-submit
    if idempotency_key:
        existing = DepositRequest.objects.filter(
            wallet=wallet,
            idempotency_key=idempotency_key,
        ).first()
        if existing:
            return existing

    return DepositRequest.objects.create(
        wallet=wallet,
        amount=amount,
        cardholder_name=cardholder_name,
        card_last4=card_last4,
        card_type=card_type,
        idempotency_key=idempotency_key,
        status='pending',
    )


@db_transaction.atomic
def approve_deposit_request(deposit_request: DepositRequest) -> Transaction:
    """Approve a pending deposit request and credit the wallet."""
    deposit_request = DepositRequest.objects.select_for_update().get(pk=deposit_request.pk)

    if deposit_request.status != 'pending':
        raise ValueError(
            f"Cannot approve a deposit request with status '{deposit_request.status}'. "
            "Only pending requests can be approved."
        )

    deposit_request.status = 'approved'
    deposit_request.processed_at = timezone.now()
    deposit_request.save(update_fields=['status', 'processed_at'])

    return process_deposit(
        deposit_request.wallet,
        deposit_request.amount,
        description='Test money added',
        skip_validation=True,  # already validated at creation
    )


def reject_deposit_request(deposit_request: DepositRequest, notes: str = '') -> None:
    """Reject a pending deposit request."""
    if deposit_request.status != 'pending':
        raise ValueError("Only pending deposit requests can be rejected.")

    deposit_request.status = 'rejected'
    deposit_request.notes = notes
    deposit_request.processed_at = timezone.now()
    deposit_request.save(update_fields=['status', 'notes', 'processed_at'])

    notify_deposit_rejected(deposit_request.wallet, deposit_request.amount, notes)


# ─────────────────────────────────────────────
#  Withdraw Request lifecycle
# ─────────────────────────────────────────────

def create_withdraw_request(
    wallet: Wallet,
    amount: Decimal,
    bank_name: str = '',
    account_number: str = '',
    account_holder: str = '',
    idempotency_key: str = '',
) -> WithdrawRequest:
    """
    Create a pending withdrawal request.
    Validates balance and daily limit upfront.
    """
    _validate_amount(amount, MIN_WITHDRAW_AMOUNT, MAX_WITHDRAW_AMOUNT, 'Withdrawal amount')

    # Re-read balance inside a fresh query (not locked — just a pre-check)
    current_balance = Wallet.objects.values_list('balance', flat=True).get(pk=wallet.pk)
    if current_balance < amount:
        raise ValueError(
            f"Insufficient balance. Available: {current_balance:.2f} EGP, "
            f"Requested: {amount:.2f} EGP."
        )

    _check_daily_withdraw_limit(wallet, amount)

    # Idempotency check
    if idempotency_key:
        existing = WithdrawRequest.objects.filter(
            wallet=wallet,
            idempotency_key=idempotency_key,
        ).first()
        if existing:
            return existing

    return WithdrawRequest.objects.create(
        wallet=wallet,
        amount=amount,
        bank_name=bank_name,
        account_number=account_number,
        account_holder=account_holder,
        idempotency_key=idempotency_key,
        status='pending',
    )


@db_transaction.atomic
def approve_withdraw_request(withdraw_request: WithdrawRequest) -> Transaction:
    """Approve a pending withdrawal request and debit the wallet."""
    withdraw_request = WithdrawRequest.objects.select_for_update().get(pk=withdraw_request.pk)

    if withdraw_request.status != 'pending':
        raise ValueError(
            f"Cannot approve a withdrawal request with status '{withdraw_request.status}'."
        )

    withdraw_request.status = 'approved'
    withdraw_request.processed_at = timezone.now()
    withdraw_request.save(update_fields=['status', 'processed_at'])

    return process_withdraw(
        withdraw_request.wallet,
        withdraw_request.amount,
        description=(
            f'Withdrawal to {withdraw_request.bank_name}, {withdraw_request.account_holder}'
        ),
        skip_validation=True,  # already validated at creation
    )


def reject_withdraw_request(withdraw_request: WithdrawRequest, notes: str = '') -> None:
    """Reject a pending withdrawal request."""
    if withdraw_request.status != 'pending':
        raise ValueError("Only pending withdrawal requests can be rejected.")

    withdraw_request.status = 'rejected'
    withdraw_request.notes = notes
    withdraw_request.processed_at = timezone.now()
    withdraw_request.save(update_fields=['status', 'notes', 'processed_at'])

    notify_withdraw_rejected(withdraw_request.wallet, withdraw_request.amount, notes)


# ─────────────────────────────────────────────
#  Ledger reconciliation utility
# ─────────────────────────────────────────────

def reconcile_wallet_balance(wallet: Wallet) -> dict:
    """
    Verify that Wallet.balance matches the sum of all ledger entries.
    Returns a dict with reconciliation result.
    Used for auditing and debugging.
    """
    credits = (
        wallet.ledger_entries
        .filter(entry_type__in=['credit', 'refund'])
        .aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    )
    debits = (
        wallet.ledger_entries
        .filter(entry_type__in=['debit', 'fee'])
        .aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    )
    ledger_balance = credits - debits

    return {
        'wallet_balance':  wallet.balance,
        'ledger_balance':  ledger_balance,
        'credits':         credits,
        'debits':          debits,
        'is_reconciled':   wallet.balance == ledger_balance,
        'discrepancy':     wallet.balance - ledger_balance,
    }

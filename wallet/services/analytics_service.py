"""
wallet/services/analytics_service.py
──────────────────────────────────────
Backend analytics for wallet dashboard cards, charts, and Flutter API.

All methods return plain dicts — easy to serialize for both
Django templates and DRF JSON responses.
"""
from decimal import Decimal
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from django.db.models import Sum
from django.utils import timezone

from wallet.constants import PLATFORM_FEE_PERCENT
from wallet.models import Transaction, Wallet


# ─────────────────────────────────────────────
#  Monthly stats
# ─────────────────────────────────────────────

def get_monthly_summary(wallet: Wallet, year: int = None, month: int = None) -> dict:
    """
    Return deposit, withdrawal, payment, and net totals for a given month.
    Defaults to the current month.
    """
    now = timezone.localtime()
    year  = year  or now.year
    month = month or now.month

    qs = wallet.transactions.filter(
        status='completed',
        created_at__year=year,
        created_at__month=month,
    )

    def _sum(txn_type):
        return qs.filter(transaction_type=txn_type).aggregate(
            total=Sum('amount')
        )['total'] or Decimal('0.00')

    deposits     = _sum('deposit')
    withdrawals  = _sum('withdraw')
    payments     = _sum('payment')
    refunds      = _sum('refund')
    earnings     = _sum('earning')
    fees         = _sum('deduction')
    net_flow     = deposits + refunds + earnings - withdrawals - payments - fees

    return {
        'year':        year,
        'month':       month,
        'deposits':    deposits,
        'withdrawals': withdrawals,
        'payments':    payments,
        'refunds':     refunds,
        'fees':        fees,
        'net_flow':    net_flow,
        'tx_count':    qs.count(),
    }


def _monthly_totals(wallet: Wallet, transaction_type: str, months: int) -> list:
    """Totals of one transaction type for the last `months` months, oldest first."""
    results = []
    first_day = timezone.localdate().replace(day=1)
    for back in range(months - 1, -1, -1):
        month = first_day - relativedelta(months=back)
        total = wallet.transactions.filter(
            transaction_type=transaction_type, status='completed',
            created_at__year=month.year, created_at__month=month.month,
        ).aggregate(total=Sum('amount'))['total']
        results.append({
            'year': month.year, 'month': month.month,
            'label': month.strftime('%b %Y'), 'amount': total or Decimal('0.00'),
        })
    return results


def get_monthly_deposits(wallet: Wallet, months: int = 6) -> list:
    return _monthly_totals(wallet, 'deposit', months)


def get_monthly_spending(wallet: Wallet, months: int = 6) -> list:
    return _monthly_totals(wallet, 'payment', months)


# ─────────────────────────────────────────────
#  Weekly stats
# ─────────────────────────────────────────────

def get_weekly_stats(wallet: Wallet) -> dict:
    """
    Return transaction stats for the current week (Mon–Sun).
    """
    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())  # Monday
    week_end   = week_start + timedelta(days=6)           # Sunday

    qs = wallet.transactions.filter(
        status='completed',
        created_at__date__gte=week_start,
        created_at__date__lte=week_end,
    )

    daily = []
    for i in range(7):
        day = week_start + timedelta(days=i)
        day_qs = qs.filter(created_at__date=day)
        daily.append({
            'date':       day.isoformat(),
            'day_name':   day.strftime('%a'),
            'deposits':   day_qs.filter(transaction_type='deposit').aggregate(t=Sum('amount'))['t'] or Decimal('0.00'),
            'payments':   day_qs.filter(transaction_type='payment').aggregate(t=Sum('amount'))['t'] or Decimal('0.00'),
            'tx_count':   day_qs.count(),
        })

    return {
        'week_start': week_start.isoformat(),
        'week_end':   week_end.isoformat(),
        'daily':      daily,
        'total_in':   qs.filter(transaction_type__in=Transaction.CREDITS).aggregate(t=Sum('amount'))['t'] or Decimal('0.00'),
        'total_out':  qs.filter(transaction_type__in=['withdraw', 'payment', 'deduction']).aggregate(t=Sum('amount'))['t'] or Decimal('0.00'),
    }


# ─────────────────────────────────────────────
#  Recent activity summary
# ─────────────────────────────────────────────

def get_recent_activity(wallet: Wallet, limit: int = 10) -> list:
    """
    Return the most recent transactions formatted for dashboard cards.
    """
    txns = wallet.transactions.filter(status='completed').order_by('-created_at')[:limit]
    return [
        {
            'id':          str(t.id),
            'type':        t.transaction_type,
            'amount':      t.amount,
            'signed':      t.signed_amount,
            'description': t.description,
            'reference':   t.reference,
            'date':        t.created_at.isoformat(),
            'is_credit':   t.is_credit,
        }
        for t in txns
    ]


# ─────────────────────────────────────────────
#  Dashboard summary card data
# ─────────────────────────────────────────────

def get_dashboard_summary(wallet: Wallet) -> dict:
    """
    Single call that returns all data needed for the wallet dashboard.
    Used by both Django views and the Flutter API endpoint.
    """
    now = timezone.localtime()

    # Current month
    monthly = get_monthly_summary(wallet)

    # Last 30 days
    thirty_days_ago = now - timedelta(days=30)
    recent_qs = wallet.transactions.filter(
        status='completed',
        created_at__gte=thirty_days_ago,
    )

    return {
        'balance':          wallet.balance,
        'total_deposits':   wallet.total_deposits,
        'total_withdrawals':wallet.total_withdrawals,
        'total_spent':      wallet.total_spent,
        # This month
        'month_deposits':   monthly['deposits'],
        'month_payments':   monthly['payments'],
        'month_net':        monthly['net_flow'],
        # Last 30 days
        'last_30_tx_count': recent_qs.count(),
        'last_30_spent':    recent_qs.filter(transaction_type='payment').aggregate(t=Sum('amount'))['t'] or Decimal('0.00'),
        # Charts
        'monthly_deposits': get_monthly_deposits(wallet, months=6),
        'monthly_spending': get_monthly_spending(wallet, months=6),
        'weekly_stats':     get_weekly_stats(wallet),
        'recent_activity':  get_recent_activity(wallet, limit=5),
    }


# ─────────────────────────────────────────────
#  Provider-specific (Doctor / Nurse)
# ─────────────────────────────────────────────

def get_provider_earnings(wallet: Wallet) -> dict:
    """Income, fee and net of a provider, summed from what was really paid."""
    paid = wallet.transactions.filter(status='completed')

    def total(transactions, transaction_type):
        rows = transactions.filter(transaction_type=transaction_type)
        return rows.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    now = timezone.localtime()
    this_month = paid.filter(created_at__year=now.year, created_at__month=now.month)
    income, fees = total(paid, 'earning'), total(paid, 'deduction')
    month_income, month_fees = total(this_month, 'earning'), total(this_month, 'deduction')
    return {
        'total_income': income,
        'platform_fees': fees,
        'net_profit': income - fees,
        'fee_percent': PLATFORM_FEE_PERCENT,
        'month_income': month_income,
        'month_fees': month_fees,
        'month_net': month_income - month_fees,
        'monthly_chart': _monthly_totals(wallet, 'earning', months=6),
        'recent_activity': get_recent_activity(wallet, limit=5),
    }

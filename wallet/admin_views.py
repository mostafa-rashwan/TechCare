from decimal import Decimal
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Sum, Count, Q
from django.shortcuts import render, get_object_or_404
from django.contrib.auth import get_user_model

from accounts.models import Doctor, Nurse

from .models import Wallet, Transaction
from .services import reconcile_wallet_balance
from .services.provider_visibility_service import visibility_problems

User = get_user_model()


# ─────────────────────────────────────────────
#  Main admin dashboard
# ─────────────────────────────────────────────

@staff_member_required
def admin_wallet_dashboard(request):
    # ── System totals ──
    wallet_stats = Wallet.objects.aggregate(
        total_balance=Sum('balance'),
        active_count=Count('id', filter=Q(is_active=True)),
        total_count=Count('id'),
    )

    txn_stats = Transaction.objects.filter(status='completed').aggregate(
        total_deposits=Sum('amount', filter=Q(transaction_type='deposit')),
        total_withdrawals=Sum('amount', filter=Q(transaction_type='withdraw')),
        total_payments=Sum('amount', filter=Q(transaction_type='payment')),
        total_refunds=Sum('amount', filter=Q(transaction_type='refund')),
        total_fees=Sum('amount', filter=Q(transaction_type='deduction')),
    )

    # ── Recent transactions (last 20) ──
    recent_txns = Transaction.objects.select_related('wallet__user').order_by('-created_at')[:20]

    # ── Top wallets by balance ──
    top_wallets = Wallet.objects.select_related('user').order_by('-balance')[:10]

    context = {
        # System totals
        'total_system_balance': wallet_stats['total_balance'] or Decimal('0.00'),
        'active_wallets':       wallet_stats['active_count'] or 0,
        'total_wallets':        wallet_stats['total_count'] or 0,
        'total_deposits':       txn_stats['total_deposits']    or Decimal('0.00'),
        'total_withdrawals':    txn_stats['total_withdrawals'] or Decimal('0.00'),
        'total_payments':       txn_stats['total_payments']    or Decimal('0.00'),
        'total_refunds':        txn_stats['total_refunds']     or Decimal('0.00'),
        'total_fees':           txn_stats['total_fees']        or Decimal('0.00'),
        # Recent activity
        'recent_transactions':  recent_txns,
        # Top wallets
        'top_wallets': top_wallets,
    }
    return render(request, 'wallet/admin/dashboard.html', context)


# ─────────────────────────────────────────────
#  Per-user wallet detail
# ─────────────────────────────────────────────

@staff_member_required
def admin_wallet_detail(request, user_id):
    user   = get_object_or_404(User, pk=user_id)
    wallet = get_object_or_404(Wallet, user=user)

    transactions = wallet.transactions.order_by('-created_at')[:50]
    ledger       = wallet.ledger_entries.order_by('-created_at')[:50]

    reconciliation = reconcile_wallet_balance(wallet)

    problems = visibility_problems(user.profile) if user.role in ('doctor', 'nurse') and user.profile else None

    context = {
        'target_user':      user,
        'wallet':           wallet,
        'transactions':     transactions,
        'ledger':           ledger,
        'reconciliation':   reconciliation,
        'problems':         problems,
    }
    return render(request, 'wallet/admin/wallet_detail.html', context)


# ─────────────────────────────────────────────
#  Provider visibility report
# ─────────────────────────────────────────────

@staff_member_required
def admin_provider_visibility(request):
    """Every doctor and nurse, and what keeps each one hidden from patients."""
    providers = [*Doctor.objects.select_related('user__wallet'), *Nurse.objects.select_related('user__wallet')]
    for provider in providers:
        provider.problems = visibility_problems(provider)
    providers.sort(key=lambda provider: (not provider.problems, provider.user.last_name))
    return render(request, 'wallet/admin/provider_visibility.html', {'providers': providers})

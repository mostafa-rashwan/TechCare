from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import redirect, render

from .forms import DepositForm, WithdrawForm
from .models import Transaction, Wallet
from .services import (
    approve_deposit_request,
    approve_withdraw_request,
    create_deposit_request,
    create_withdraw_request,
    get_provider_earnings,
)

EARNING_ROLES = ('doctor', 'nurse', 'pharmacist')


def _get_wallet(user):
    return Wallet.objects.get_or_create(user=user)[0]


def _page(request, rows):
    return Paginator(rows, 25).get_page(request.GET.get('page'))


@login_required
def wallet_dashboard(request):
    wallet = _get_wallet(request.user)
    context = {'wallet': wallet, 'transactions': wallet.transactions.all()[:8]}
    if request.user.role in EARNING_ROLES:
        context['earnings'] = get_provider_earnings(wallet)
    return render(request, 'wallet/dashboard.html', context)


@login_required
def transaction_list(request):
    rows = _get_wallet(request.user).transactions.all()
    kind = request.GET.get('type', '')
    if kind:
        rows = rows.filter(transaction_type=kind)
    return render(request, 'wallet/transactions.html', {
        'page': _page(request, rows), 'kind': kind, 'kinds': Transaction.TRANSACTION_TYPES,
    })


def _money_form(request, form_class, template, move_money, message):
    form = form_class(request.POST or None)
    wallet = _get_wallet(request.user)
    if request.method == 'POST' and form.is_valid():
        try:
            move_money(wallet, form.cleaned_data)
        except ValueError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, message.format(form.cleaned_data['amount']))
            return redirect('wallet:dashboard')
    return render(request, template, {'form': form, 'wallet': wallet})


@login_required
def deposit_view(request):
    """Adds test money. No payment company is connected, so no card is asked for."""
    def deposit(wallet, data):
        approve_deposit_request(create_deposit_request(wallet, data['amount'], card_type='test'))
    return _money_form(request, DepositForm, 'wallet/deposit.html', deposit, '{} EGP of test money was added.')


@login_required
def withdraw_view(request):
    def withdraw(wallet, data):
        approve_withdraw_request(create_withdraw_request(
            wallet, data['amount'], bank_name=data['bank_name'], account_holder=data['account_holder']))
    return _money_form(request, WithdrawForm, 'wallet/withdraw.html', withdraw, '{} EGP was taken out of your wallet.')


@login_required
def notifications_view(request):
    wallet = _get_wallet(request.user)
    page = _page(request, wallet.notifications.all())
    page.object_list = list(page.object_list)  # read them first, so new ones still show as new
    wallet.notifications.filter(is_read=False).update(is_read=True)
    return render(request, 'wallet/notifications.html', {'page': page})

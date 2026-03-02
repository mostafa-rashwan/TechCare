from django import forms

from .constants import MAX_DEPOSIT_AMOUNT, MAX_WITHDRAW_AMOUNT, MIN_DEPOSIT_AMOUNT, MIN_WITHDRAW_AMOUNT


class DepositForm(forms.Form):
    amount = forms.DecimalField(
        label='Amount (EGP)', min_value=MIN_DEPOSIT_AMOUNT, max_value=MAX_DEPOSIT_AMOUNT, decimal_places=2)


class WithdrawForm(forms.Form):
    amount = forms.DecimalField(
        label='Amount (EGP)', min_value=MIN_WITHDRAW_AMOUNT, max_value=MAX_WITHDRAW_AMOUNT, decimal_places=2)
    bank_name = forms.CharField(max_length=100)
    account_holder = forms.CharField(label='Name on the account', max_length=100)

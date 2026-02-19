from django.contrib import admin, messages
from django.db import transaction

from wallet.services import refund_payment, release_payment

from .models import ACCEPTED, ACTIVE, COMPLETED, REJECTED


class SettleAdmin(admin.ModelAdmin):
    """An admin settles a visit or an order when one side never confirms or the two disagree."""
    list_filter = ('status', 'payment')
    readonly_fields = ('status', 'payment', 'total_price', 'net_income')
    actions = ('pay_provider', 'return_money')

    payable, returnable = (ACCEPTED,), ACTIVE  # statuses each action accepts
    done, closed = COMPLETED, REJECTED         # and the status it sets

    def give_back(self, item):
        refund_payment(item)

    def _settle(self, request, items, allowed, status, move_money):
        settled = 0
        for item in items:
            with transaction.atomic():
                if type(item).objects.filter(pk=item.pk, status__in=allowed).update(status=status):
                    move_money(item)
                    settled += 1
        self.message_user(request, f'{settled} settled.', messages.SUCCESS)

    @admin.action(description='It happened: complete it and pay the provider')
    def pay_provider(self, request, items):
        self._settle(request, items, self.payable, self.done, release_payment)

    @admin.action(description='It did not happen: close it and return the money')
    def return_money(self, request, items):
        self._settle(request, items, self.returnable, self.closed, self.give_back)


class VisitAdmin(SettleAdmin):
    list_display = ('id', 'date', 'time', 'requester_name', 'provider', 'total_price', 'status', 'payment')
    search_fields = ('patient__user__username', 'donor__user__username', 'address')

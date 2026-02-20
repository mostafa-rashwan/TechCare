from django.contrib import admin

from bookings.admin import SettleAdmin

from .models import ACCEPTED, COMPLETED, DELIVERED, PENDING, REJECTED, Medicine, Order, OrderItem
from .services import return_everything


@admin.register(Medicine)
class MedicineAdmin(admin.ModelAdmin):
    list_display = ('name', 'pharmacist', 'price', 'stock')
    search_fields = ('name', 'pharmacist__pharmacy_name')


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = ('medicine', 'name', 'price', 'quantity')


@admin.register(Order)
class OrderAdmin(SettleAdmin):
    list_display = ('id', 'created_at', 'buyer', 'pharmacist', 'total_price', 'status', 'payment')
    search_fields = ('buyer__username', 'pharmacist__pharmacy_name')
    inlines = [OrderItemInline]
    payable, returnable = (DELIVERED,), (PENDING, ACCEPTED, DELIVERED)
    done, closed = COMPLETED, REJECTED

    def give_back(self, order):
        return_everything(order)

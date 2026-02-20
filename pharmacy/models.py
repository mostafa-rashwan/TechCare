from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from accounts.models import GOVERNORATES, PICTURE_RULES, Pharmacist
from bookings.models import HeldPayment

PENDING, ACCEPTED, DELIVERED = 'pending', 'accepted', 'delivered'
COMPLETED, REJECTED, CANCELLED = 'completed', 'rejected', 'cancelled'


class Medicine(models.Model):
    pharmacist = models.ForeignKey(Pharmacist, on_delete=models.CASCADE, related_name='medicines')
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, max_length=600)
    price = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(1)])
    stock = models.PositiveIntegerField(default=0)
    picture = models.ImageField(upload_to='medicines/', blank=True, validators=PICTURE_RULES)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Order(HeldPayment):
    STATUS = (
        (PENDING, 'Waiting for the pharmacy'),
        (ACCEPTED, 'Being prepared'),
        (DELIVERED, 'Delivered'),
        (COMPLETED, 'Received'),
        (REJECTED, 'Rejected'),
        (CANCELLED, 'Cancelled'),
    )
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='orders')
    pharmacist = models.ForeignKey(Pharmacist, on_delete=models.SET_NULL, null=True, related_name='orders')
    phone_number = models.CharField(max_length=11)
    governorate = models.CharField(max_length=50, choices=GOVERNORATES)
    address = models.TextField(max_length=300)
    status = models.CharField(max_length=10, choices=STATUS, default=PENDING)
    rated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    # Used by the wallet
    @property
    def payer(self):
        return self.buyer

    @property
    def earner(self):
        return self.pharmacist and self.pharmacist.user

    @property
    def reference(self):
        return f'order-{self.pk}'

    def __str__(self):
        return f'Order {self.pk} from {self.pharmacist.pharmacy_name if self.pharmacist else "a closed pharmacy"}'


class OrderItem(models.Model):
    """The name and price are copied, so a later change to the medicine does not change the order."""
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    medicine = models.ForeignKey(Medicine, on_delete=models.SET_NULL, null=True)
    name = models.CharField(max_length=120)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    quantity = models.PositiveIntegerField()

    @property
    def total(self):
        return self.price * self.quantity

    def __str__(self):
        return f'{self.quantity} x {self.name}'

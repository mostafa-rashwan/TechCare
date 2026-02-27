from django import forms

from accounts.models import GOVERNORATES
from accounts.validations import phone_rule

from .models import Medicine


class PharmacySearchForm(forms.Form):
    governorate = forms.ChoiceField(required=False, choices=[('', 'All of Egypt'), *GOVERNORATES])
    medicine = forms.CharField(required=False, max_length=120)


class DeliveryForm(forms.Form):
    phone_number = forms.CharField(max_length=11, validators=[phone_rule])
    governorate = forms.ChoiceField(choices=GOVERNORATES)
    address = forms.CharField(max_length=300, widget=forms.Textarea(attrs={'rows': 2}))


class MedicineForm(forms.ModelForm):
    class Meta:
        model = Medicine
        fields = ('name', 'price', 'stock', 'description', 'picture')
        labels = {'price': 'Price (EGP)', 'stock': 'How many you have'}
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}

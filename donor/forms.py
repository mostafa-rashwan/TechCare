from django import forms

from .models import BloodDonationRequest


class BloodRequestForm(forms.ModelForm):
    class Meta:
        model = BloodDonationRequest
        fields = ('blood_type', 'condition', 'governorate', 'address', 'medical_condition')
        labels = {
            'condition': 'How urgent is it?', 'address': 'Hospital or address',
            'medical_condition': 'Why is the blood needed?',
        }
        widgets = {
            'address': forms.Textarea(attrs={'rows': 2}),
            'medical_condition': forms.Textarea(attrs={'rows': 3}),
        }

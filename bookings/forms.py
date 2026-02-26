from django import forms

from accounts.models import GOVERNORATES, SPECIFICATIONS
from nurse.models import Service


def _choices(first, choices):
    return [('', first), *choices]


class SearchForm(forms.Form):
    governorate = forms.ChoiceField(required=False, choices=_choices('All of Egypt', GOVERNORATES))
    specialty = forms.ChoiceField(required=False, choices=_choices('Any specialty', SPECIFICATIONS))
    name = forms.CharField(required=False, max_length=60)

    def __init__(self, *args, kind, **kwargs):
        super().__init__(*args, **kwargs)
        if kind != 'doctor':
            del self.fields['specialty']


class PlaceForm(forms.Form):
    """Where to come and why. The day, time and services are chosen on the page itself."""
    disease_description = forms.CharField(
        label='What do you need?', max_length=1000, widget=forms.Textarea(attrs={'rows': 4}))
    governorate = forms.ChoiceField(choices=GOVERNORATES)
    address = forms.CharField(max_length=300, widget=forms.Textarea(attrs={'rows': 2}))


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ('name', 'price', 'description')
        labels = {'price': 'Price (EGP)'}
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}

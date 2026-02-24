from datetime import date

from dateutil.relativedelta import relativedelta
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password

from .models import Doctor, Donor, Nurse, Patient, PendingUser, Pharmacist
from .validations import password_rule, username_rule

User = get_user_model()

DATE = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
SHORT_TEXT = forms.Textarea(attrs={'rows': 3})


def first_error(form):
    """One readable sentence for the API, which shows a single error."""
    name, errors = next(iter(form.errors.items()))
    label = form.fields[name].label or name.replace('_', ' ').capitalize() if name in form.fields else ''
    return f'{label}: {errors[0]}' if label else errors[0]


class RegisterForm(forms.ModelForm):
    password = forms.CharField(
        validators=[password_rule],
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
        help_text='At least 8 characters, with uppercase, lowercase, a number and a symbol.',
    )

    class Meta:
        model = PendingUser
        fields = ('role', 'first_name', 'last_name', 'username', 'email', 'password')
        labels = {'role': 'I am a'}

    def clean_username(self):
        username = self.cleaned_data['username']
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('This username is taken.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def save(self, commit=True):
        self.instance.password = make_password(self.cleaned_data['password'])
        return super().save(commit)


class ProfileForm(forms.ModelForm):
    """The details asked for once, right after signing up."""
    min_age = None

    def clean_date_of_birth(self):
        born = self.cleaned_data['date_of_birth']
        if born > date.today() - relativedelta(years=self.min_age):
            raise forms.ValidationError(f'You must be at least {self.min_age} years old.')
        return born


CONTACT = ('gender', 'phone_number', 'governorate', 'address', 'profile_pic')
IDENTITY = ('national_id_pic_front', 'national_id_pic_back')
CERTIFICATES = ('syndicate_card', 'practice_permit', 'graduation_certificate')
LABELS = {
    'profile_pic': 'Profile picture',
    'national_id_pic_front': 'National ID, front',
    'national_id_pic_back': 'National ID, back',
    'specification': 'Specialty',
    'price': 'Price of a visit (EGP)',
    'excellence_certificate': 'Other certificate (optional)',
}
WIDGETS = {'address': SHORT_TEXT, 'pharmacy_address': SHORT_TEXT, 'brief': SHORT_TEXT,
           'date_of_birth': DATE, 'last_donation_date': DATE}


class PatientForm(ProfileForm):
    class Meta:
        model = Patient
        fields = CONTACT + IDENTITY
        labels, widgets = LABELS, WIDGETS


class DoctorForm(ProfileForm):
    min_age = 22

    class Meta:
        model = Doctor
        fields = (*CONTACT, 'date_of_birth', 'specification', 'university', 'price',
                  *IDENTITY, *CERTIFICATES, 'excellence_certificate')
        labels, widgets = LABELS, WIDGETS


class NurseForm(ProfileForm):
    min_age = 20

    class Meta:
        model = Nurse
        fields = (*CONTACT, 'date_of_birth', *IDENTITY, *CERTIFICATES, 'excellence_certificate')
        labels, widgets = LABELS, WIDGETS


class PharmacistForm(ProfileForm):
    min_age = 21

    class Meta:
        model = Pharmacist
        fields = ('pharmacy_name', 'governorate', 'pharmacy_address', 'phone_number', 'gender',
                  'date_of_birth', 'university', 'profile_pic', *IDENTITY, *CERTIFICATES)
        labels, widgets = LABELS, WIDGETS


class DonorForm(ProfileForm):
    min_age = 18

    class Meta:
        model = Donor
        fields = ('blood_type', 'phone_number', 'governorate', 'address', 'date_of_birth',
                  'last_donation_date', 'profile_pic', *IDENTITY)
        labels = {**LABELS, 'last_donation_date': 'Last blood donation (leave empty if never)'}
        widgets = WIDGETS

    def clean_last_donation_date(self):
        donated = self.cleaned_data['last_donation_date']
        born = self.cleaned_data.get('date_of_birth')
        if donated and donated > date.today():
            raise forms.ValidationError('This date is in the future.')
        if donated and born and donated < born + relativedelta(years=16):
            raise forms.ValidationError('This date is before you turned 16.')
        return donated


PROFILE_FORMS = {
    'patient': PatientForm,
    'doctor': DoctorForm,
    'nurse': NurseForm,
    'pharmacist': PharmacistForm,
    'donor': DonorForm,
}


class EditProfileForm(forms.ModelForm):
    """The details a person may change later. Documents stay as the admin approved them."""
    username = forms.CharField(validators=[username_rule], max_length=20)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].initial = self.instance.user.username

    def clean_username(self):
        username = self.cleaned_data['username']
        if User.objects.filter(username__iexact=username).exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError('This username is taken.')
        return username

    def save(self, commit=True):
        self.instance.user.username = self.cleaned_data['username']
        self.instance.user.save()
        return super().save(commit)


EDITABLE = {
    'patient': ('phone_number', 'governorate', 'address', 'profile_pic'),
    'donor': ('phone_number', 'governorate', 'address', 'last_donation_date', 'profile_pic'),
    'doctor': ('phone_number', 'governorate', 'address', 'price', 'brief', 'profile_pic'),
    'nurse': ('phone_number', 'governorate', 'address', 'brief', 'profile_pic'),
    'pharmacist': ('pharmacy_name', 'phone_number', 'governorate', 'pharmacy_address', 'profile_pic'),
}


def edit_form_for(role):
    # The public demo ignores uploads, so it does not ask for a picture.
    fields = [name for name in EDITABLE[role] if not (settings.DEMO and name == 'profile_pic')]
    return forms.modelform_factory(
        PROFILE_FORMS[role].Meta.model, form=EditProfileForm, fields=fields,
        labels={**LABELS, 'brief': 'About you'}, widgets=WIDGETS,
    )

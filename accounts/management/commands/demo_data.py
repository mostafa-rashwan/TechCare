"""Fills an empty development or demo database with invented people, so every page has something to show."""
from datetime import date, time, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files import File
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import DAY, Doctor, Donor, Nurse, Patient, Pharmacist
from bookings import services as visits
from donor import services as blood
from donor.models import BloodDonationRequest
from pharmacy import services as pharmacy
from wallet.services import process_deposit

User = get_user_model()
PASSWORD = 'Demo-pass1'

DOCTORS = [
    ('youssef', 'Youssef', 'Adel', 'cardiology', 'cairo', 450, 'Heart check-ups and blood pressure follow-up at home.'),
    ('salma', 'Salma', 'Nabil', 'pediatrics', 'giza', 350, 'Children from birth to 14: fever, cough and growth checks.'),
    ('hany', 'Hany', 'Fathy', 'orthopedic_surgery', 'alexandria', 400, 'Joint and back pain, and follow-up after a fracture.'),
]
NURSES = [
    ('huda', 'Huda', 'Samir', 'cairo', 'Ten years of home care after surgery.',
     [('Injection', 60), ('Wound dressing', 150), ('IV drip', 200)]),
    ('karim', 'Karim', 'Lotfy', 'giza', 'Care for older people and people who cannot leave bed.',
     [('Blood pressure and sugar check', 80), ('Catheter change', 250)]),
]
MEDICINES = [
    ('Paracetamol 500 mg', 'Box of 20 tablets', 30, 40, 'tablets'), ('Oral rehydration salts', '10 sachets', 25, 60, 'salts'),
    ('Sterile gauze', 'Pack of 10', 20, 35, 'gauze'), ('Digital thermometer', 'Reads in 60 seconds', 120, 8, 'thermometer'),
]


class Command(BaseCommand):
    help = __doc__

    @transaction.atomic
    def handle(self, *args, **options):
        if not (settings.DEBUG or settings.DEMO):
            raise CommandError('This is only for development and the demo. Set DEBUG=true or DEMO=true first.')
        if User.objects.exists():
            raise CommandError('The database already has users. Delete db.sqlite3 and run migrate first.')

        # The public demo has no admin, and its people have no password: visitors enter with a button.
        self.password = None if settings.DEMO else PASSWORD
        if not settings.DEMO:
            User.objects.create_superuser('admin', 'admin@example.com', PASSWORD, first_name='Admin', last_name='Demo')
        doctors = [
            self.person(Doctor, name, first, last, brief=brief, specification=specialty, governorate=place, price=price,
                        address='12 Example St', date_of_birth=date(1980, 5, 1))
            for name, first, last, specialty, place, price, brief in DOCTORS]
        nurses = []
        for name, first, last, place, brief, offered in NURSES:
            nurse = self.person(Nurse, name, first, last, brief=brief, governorate=place,
                                address='8 Example St', date_of_birth=date(1990, 3, 1))
            for service, price in offered:
                nurse.nurse_services.create(name=service, price=price)
            nurses.append(nurse)
        for provider in (*doctors, *nurses):
            for day, _ in DAY:
                for hour in (10, 12, 17, 19):
                    provider.slots.create(day=day, time=time(hour))

        shop = self.person(Pharmacist, 'nour', 'Nour', 'Hassan', pharmacy_name='Example Pharmacy', governorate='cairo',
                           pharmacy_address='20 Example St', slogan='Delivery in the same neighbourhood',
                           date_of_birth=date(1985, 7, 1))
        shelf = [shop.medicines.create(name=name, description=text, price=price, stock=stock, picture=self.picture(photo))
                 for name, text, price, stock, photo in MEDICINES]
        patient = self.person(Patient, 'mariam', 'Mariam', 'Tarek', governorate='cairo', address='5 Example St')
        donor = self.person(Donor, 'omar', 'Omar', 'Khaled', blood_type='A+', governorate='cairo',
                            address='3 Example St', date_of_birth=date(1996, 2, 1))

        self.finished_visit(patient, doctors[0], 5, 'On time, and explained every reading.')
        self.finished_visit(donor, doctors[1], 4, 'Patient with my son.')
        self.visit(patient, doctors[0], days=2, hour=12)
        visits.accept(self.visit(patient, nurses[0], days=1, hour=10))

        delivery = {'phone_number': patient.phone_number, 'governorate': 'cairo', 'address': patient.address}
        pharmacy.order(patient.user, shop, {shelf[0].pk: 2, shelf[3].pk: 1}, **delivery)
        pharmacy.accept(pharmacy.order(donor.user, shop, {shelf[1].pk: 3}, **delivery))

        request = blood.ask(BloodDonationRequest(
            blood_type='A+', governorate='cairo', address='Example Hospital, second floor',
            medical_condition='Planned surgery on Sunday', condition='urgent'), patient.user)
        blood.offer(donor, request)

        self.stdout.write('Done. The README explains how to log in.')

    def person(self, model, username, first_name, last_name, **profile):
        user = User.objects.create_user(
            username, f'{username}@example.com', self.password, first_name=first_name, last_name=last_name,
            role=model.__name__.lower(), is_verified=True)
        process_deposit(user.wallet, 3000, skip_validation=True)
        return model.objects.create(user=user, phone_number='01000000000', **profile)

    def picture(self, photo):
        """Copy one of the site's photos to the uploads. The daily reset finds it there and does not copy it again."""
        name = f'medicines/example-{photo}.webp'
        if not default_storage.exists(name):
            with open(settings.BASE_DIR / 'static/img/photos' / f'{photo}.webp', 'rb') as file:
                default_storage.save(name, File(file))
        return name

    def visit(self, requester, provider, days, hour):
        kind = provider.user.role
        services = [provider.nurse_services.first().pk] if kind == 'nurse' else []
        return visits.book(
            requester, provider.pk, kind, day=timezone.localdate() + timedelta(days=days), slot=time(hour),
            description='Dizzy in the morning, and blood pressure was high twice this week.',
            governorate=requester.governorate, address=requester.address, service_ids=services)

    def finished_visit(self, requester, provider, stars, feedback):
        visit = self.visit(requester, provider, days=3, hour=17)
        visits.accept(visit)
        visit.date = timezone.localdate() - timedelta(days=4)
        visit.save(update_fields=['date'])
        visits.mark_done(visit, 'provider_done')
        visits.mark_done(visit, 'patient_done')
        visits.rate(visit, stars, feedback)

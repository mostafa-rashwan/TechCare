from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from project.testing import call_api, make_profile

from . import services
from .models import BloodDonationRequest, DonorOffer


class BloodTests(TestCase):
    def setUp(self):
        self.patient = make_profile('patient', 'mona')
        self.donor = make_profile('donor', 'samy', blood_type='A+')
        self.item = self.ask(self.patient)

    def ask(self, profile, **changes):
        values = {'blood_type': 'A+', 'governorate': 'cairo', 'address': 'Hospital', 'medical_condition': 'Surgery', **changes}
        return services.ask(BloodDonationRequest(**values), profile.user)

    def test_one_open_request_until_nobody_answers(self):
        with self.assertRaises(services.BloodError):
            self.ask(self.patient)

        BloodDonationRequest.objects.update(created_at=timezone.now() - timedelta(minutes=61))
        self.ask(self.patient)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, 'cancelled')

    def test_only_matching_donors_can_offer(self):
        for donor in (make_profile('donor', 'wrongtype', blood_type='O-'), make_profile('donor', 'far', governorate='giza')):
            with self.subTest(donor), self.assertRaises(services.BloodError):
                services.offer(donor, self.item)
        own = self.ask(self.donor)
        with self.assertRaises(services.BloodError):
            services.offer(self.donor, own)

    def test_donor_rests_three_months(self):
        self.donor.last_donation_date = timezone.localdate() - timedelta(days=60)
        with self.assertRaises(services.BloodError):
            services.offer(self.donor, self.item)
        self.donor.last_donation_date = timezone.localdate() - timedelta(days=95)
        services.offer(self.donor, self.item)

    def test_accepting_one_offer_rejects_the_others(self):
        other = make_profile('donor', 'karim')
        services.offer(self.donor, self.item)
        services.offer(other, self.item)

        services.accept_offer(DonorOffer.objects.get(donor=self.donor))

        self.assertEqual(DonorOffer.objects.get(donor=other).status, 'rejected')
        with self.assertRaises(services.BloodError):
            services.accept_offer(DonorOffer.objects.get(donor=other))

    def test_donation_date_is_saved_whoever_confirms_last(self):
        for donor_first in (True, False):
            with self.subTest(donor_first=donor_first):
                DonorOffer.objects.all().delete()
                BloodDonationRequest.objects.all().delete()
                self.donor.last_donation_date = None
                self.donor.save()
                services.offer(self.donor, self.ask(self.patient))
                offer = DonorOffer.objects.get()
                services.accept_offer(offer)
                services.confirm(offer, by_donor=donor_first)
                services.confirm(offer, by_donor=not donor_first)
                self.donor.refresh_from_db()
                self.assertEqual(self.donor.last_donation_date, timezone.localdate())

    def test_the_pages_from_request_to_donation(self):
        self.client.force_login(self.donor.user)
        self.assertContains(self.client.get('/blood/'), 'I can donate')
        self.client.post(f'/blood/donate/{self.item.pk}/offer/')
        offer = DonorOffer.objects.get()

        self.client.force_login(make_profile('patient', 'eve').user)
        self.assertEqual(self.client.post(f'/blood/{self.item.pk}/accept/', {'offer': offer.pk}).status_code, 404)

        self.client.force_login(self.patient.user)
        self.assertNotContains(self.client.get(f'/blood/{self.item.pk}/'), self.donor.phone_number)
        self.client.post(f'/blood/{self.item.pk}/accept/', {'offer': offer.pk})
        self.assertContains(self.client.get(f'/blood/{self.item.pk}/'), self.donor.phone_number)
        self.client.post(f'/blood/{self.item.pk}/done/')
        self.client.force_login(self.donor.user)
        self.client.post(f'/blood/donate/{self.item.pk}/done/')
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, 'completed')


class BloodApiTests(TestCase):
    NEED = {'blood_type': 'A+', 'condition': 'urgent', 'governorate': 'cairo',
            'address': 'Hospital', 'medical_condition': 'Surgery'}

    def setUp(self):
        self.patient = make_profile('patient', 'mona', phone_number='01011111111')
        self.donor = make_profile('donor', 'samy', phone_number='01022222222')

    def ask(self, profile=None):
        return call_api(profile or self.patient, 'post', 'blood/', self.NEED)

    def test_from_request_to_donation(self):
        asked = self.ask()
        self.assertEqual(asked.status_code, 201, asked.content)
        page = f'blood/{asked.json()["id"]}/'

        needed = call_api(self.donor, 'get', 'blood/needed/')
        self.assertEqual([item['offered'] for item in needed.json()['needed']], [False])
        for private in ('01011111111', 'Mona', 'Hospital'):
            self.assertNotContains(needed, private)
        self.assertEqual(call_api(self.donor, 'post', f'{page}offer/').status_code, 200)
        needed = call_api(self.donor, 'get', 'blood/needed/')
        self.assertEqual([item['offered'] for item in needed.json()['needed']], [True])
        self.assertNotContains(needed, '01011111111')

        waiting = call_api(self.patient, 'get', page).json()['offers'][0]
        self.assertEqual((waiting['donor_name'], waiting['donor_phone']), ('Samy Test', ''))
        accepted = call_api(self.patient, 'post', f'{page}offers/{waiting["id"]}/accept/')
        self.assertEqual(accepted.status_code, 200, accepted.content)
        self.assertEqual(call_api(self.patient, 'get', page).json()['offers'][0]['donor_phone'], '01022222222')
        mine = call_api(self.donor, 'get', 'blood/needed/').json()['my_offers'][0]
        self.assertEqual((mine['requester_phone'], mine['address']), ('01011111111', 'Hospital'))

        self.assertEqual(call_api(self.patient, 'post', f'{page}done/').json()['status'], 'matched')
        self.assertEqual(call_api(self.donor, 'post', f'{page}donated/').json()['status'], 'completed')
        self.assertEqual(call_api(self.patient, 'get', 'blood/').json()['requests'][0]['status'], 'completed')
        self.assertGreater(call_api(self.donor, 'get', 'blood/needed/').json()['can_donate_from'],
                           timezone.localdate().isoformat())

    def test_a_second_user_cannot_see_or_change_a_request(self):
        page = f'blood/{self.ask().json()["id"]}/'
        call_api(self.donor, 'post', f'{page}offer/')
        offer = DonorOffer.objects.get()
        nurse = make_profile('nurse', 'huda')
        nurse_page = f'blood/{self.ask(nurse).json()["id"]}/'
        stranger = make_profile('patient', 'eve')
        other_donor = make_profile('donor', 'karim')

        self.assertEqual(call_api(stranger, 'get', page).status_code, 404)
        for action in ('cancel/', f'offers/{offer.pk}/accept/', 'done/'):
            with self.subTest(action):
                self.assertEqual(call_api(stranger, 'post', page + action).status_code, 404)
        self.assertEqual(call_api(other_donor, 'post', f'{page}donated/').status_code, 404)
        self.assertEqual(call_api(nurse, 'post', f'{nurse_page}offers/{offer.pk}/accept/').status_code, 404)
        self.assertEqual(call_api(stranger, 'get', 'blood/').json()['requests'], [])
        offer.refresh_from_db()
        self.assertEqual((offer.status, offer.request.status), ('offered', 'open'))

    def test_broken_rules_are_400_with_the_message(self):
        page = f'blood/{self.ask().json()["id"]}/'
        again = self.ask()
        self.assertEqual(again.status_code, 400)
        self.assertIn('already have a request open', again.json()['error'])
        self.assertEqual(call_api(self.donor, 'post', 'blood/', {**self.NEED, 'blood_type': 'Z'}).status_code, 400)

        self.assertEqual(call_api(self.patient, 'post', f'{page}cancel/').status_code, 200)
        self.assertEqual(call_api(self.patient, 'post', f'{page}cancel/').status_code, 400)
        self.assertEqual(call_api(self.donor, 'post', f'{page}offer/').status_code, 400)

    def test_every_role_can_ask_but_only_donors_can_offer(self):
        for role in ('doctor', 'nurse', 'pharmacist', 'donor'):
            with self.subTest(role):
                self.assertEqual(self.ask(make_profile(role, f'the{role}')).status_code, 201)
        self.assertEqual(call_api(self.patient, 'get', 'blood/needed/').status_code, 403)
        self.assertEqual(call_api(self.patient, 'post', 'blood/1/offer/').status_code, 403)
        self.assertEqual(self.client.get('/api/blood/').status_code, 401)

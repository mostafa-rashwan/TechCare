from datetime import time, timedelta

from django.test import TestCase
from django.utils import timezone

from accounts.models import Rate
from project.testing import add_daily_slots, balance, call_api, make_profile, money
from wallet.models import Wallet

from . import services
from .models import ACCEPTED, CANCELLED, COMPLETED, EDITED, PENDING, REJECTED


class VisitTestCase(TestCase):
    def setUp(self):
        self.patient = make_profile('patient', 'mona', money=1000)
        self.doctor = make_profile('doctor', 'ali', money=100, price=200)
        add_daily_slots(self.doctor, 10, 11)
        self.day = timezone.localdate() + timedelta(days=2)

    def book(self, requester=None, hour=10, **changes):
        details = {
            'day': self.day.isoformat(), 'slot': f'{hour}:00',
            'description': 'Fever', 'governorate': 'cairo', 'address': '5 Nile St', **changes,
        }
        return services.book(requester or self.patient, self.doctor.pk, 'doctor', **details)

    def in_the_past(self, visit):
        """Move an accepted visit to yesterday, so both sides can confirm it."""
        type(visit).objects.filter(pk=visit.pk).update(date=timezone.localdate() - timedelta(days=1))
        visit.refresh_from_db()
        return visit


class BookingTests(VisitTestCase):
    def test_booking_holds_the_price(self):
        visit = self.book()

        self.assertEqual((visit.status, visit.payment), (PENDING, 'held'))
        self.assertEqual(balance(self.patient), money(800))
        self.assertEqual(balance(self.doctor), money(100))

    def test_a_taken_time_cannot_be_booked_again(self):
        self.book()
        other = make_profile('donor', 'samy')

        with self.assertRaises(services.BookingError):
            self.book(other)
        self.assertEqual(balance(other), money(1000))

    def test_only_working_hours_in_the_next_week_are_accepted(self):
        for changes in ({'hour': 13}, {'day': '2020-01-01'}, {'day': 'x'}, {'slot': 'x'},
                        {'day': (self.day + timedelta(days=30)).isoformat()}):
            with self.subTest(changes), self.assertRaises(services.BookingError):
                self.book(**changes)

    def test_not_enough_money_leaves_no_booking(self):
        Wallet.objects.filter(user=self.patient.user).update(balance=199)

        with self.assertRaisesMessage(services.BookingError, 'Your wallet has 199.00 EGP'):
            self.book()
        self.assertEqual(self.patient.doctor_requests.count(), 0)

    def test_hidden_doctors_cannot_be_booked(self):
        user = self.doctor.user
        for field, value in (('is_verified', False), ('is_Blocked', True)):
            with self.subTest(field):
                type(user).objects.filter(pk=user.pk).update(**{field: value})
                with self.assertRaises(services.BookingError):
                    self.book()
                type(user).objects.filter(pk=user.pk).update(is_verified=True, is_Blocked=False)

    def test_doctor_needs_a_fifth_of_the_price_to_be_listed(self):
        self.assertIn(self.doctor, services.VISIBLE['doctor']())
        Wallet.objects.filter(user=self.doctor.user).update(balance=39)
        self.assertNotIn(self.doctor, services.VISIBLE['doctor']())

    def test_nurse_price_is_the_sum_of_her_own_services(self):
        nurse, other = make_profile('nurse', 'huda'), make_profile('nurse', 'rana')
        add_daily_slots(nurse, 10)
        first = nurse.nurse_services.create(name='Injection', price=50)
        second = nurse.nurse_services.create(name='Wound care', price=120)
        foreign = other.nurse_services.create(name='Injection', price=1)
        details = dict(day=self.day.isoformat(), slot='10:00', description='Care', governorate='cairo', address='Home')

        with self.assertRaises(services.BookingError):
            services.book(self.patient, nurse.pk, 'nurse', service_ids=[foreign.pk], **details)
        visit = services.book(self.patient, nurse.pk, 'nurse', service_ids=[first.pk, second.pk], **details)

        self.assertEqual(visit.total_price, money(170))
        self.assertEqual(visit.net_income, money('144.50'))


class AnswerTests(VisitTestCase):
    def test_reject_and_cancel_return_the_money_once(self):
        for action, status in ((services.reject, REJECTED), (services.cancel, CANCELLED)):
            with self.subTest(status):
                visit = self.book()
                action(visit)
                with self.assertRaises(services.BookingError):
                    action(visit)
                self.assertEqual((visit.status, visit.payment), (status, 'refunded'))
                self.assertEqual(balance(self.patient), money(1000))

    def test_suggested_time_needs_the_patients_answer(self):
        visit = self.book()

        services.suggest_time(visit, '11:00')
        self.assertEqual((visit.status, visit.time), (EDITED, time(11)))
        with self.assertRaises(services.BookingError):
            services.accept(visit)

        services.accept_new_time(visit)
        self.assertEqual(visit.status, ACCEPTED)

    def test_suggested_time_must_be_free(self):
        visit = self.book()
        self.book(hour=11)
        for slot in ('11:00', '15:00', 'x', None):
            with self.subTest(slot), self.assertRaises(services.BookingError):
                services.suggest_time(visit, slot)

    def test_accepted_visit_cannot_be_cancelled_just_before_it_starts(self):
        visit = self.book()
        services.accept(visit)
        soon = timezone.localtime() + timedelta(minutes=30)
        type(visit).objects.filter(pk=visit.pk).update(date=soon.date(), time=soon.time())
        visit.refresh_from_db()

        with self.assertRaises(services.BookingError):
            services.cancel(visit)

    def test_unanswered_request_is_refunded_after_its_time(self):
        visit = self.in_the_past(self.book())

        services.close_unanswered(self.patient.doctor_requests.all())
        services.close_unanswered(self.patient.doctor_requests.all())

        visit.refresh_from_db()
        self.assertEqual((visit.status, visit.payment), (REJECTED, 'refunded'))
        self.assertEqual(balance(self.patient), money(1000))


class CompletionTests(VisitTestCase):
    def accepted_visit(self):
        visit = self.book()
        services.accept(visit)
        return visit

    def test_doctor_is_paid_after_both_confirm_minus_the_fee(self):
        visit = self.in_the_past(self.accepted_visit())

        services.mark_done(visit, 'provider_done')
        self.assertEqual(balance(self.doctor), money(100))
        services.mark_done(visit, 'patient_done')

        self.assertEqual((visit.status, visit.payment), (COMPLETED, 'released'))
        self.assertEqual(balance(self.doctor), money(270))  # 100 + 200 - 15%
        kinds = self.doctor.user.wallet.transactions.values_list('transaction_type', 'amount')
        self.assertCountEqual(kinds, [('earning', money(200)), ('deduction', money(30))])
        with self.assertRaises(services.BookingError):
            services.mark_done(visit, 'patient_done')
        self.assertEqual(balance(self.doctor), money(270))

    def test_visit_cannot_be_confirmed_before_its_time(self):
        with self.assertRaises(services.BookingError):
            services.mark_done(self.accepted_visit(), 'provider_done')

    def test_no_refund_after_one_side_confirmed(self):
        visit = self.in_the_past(self.accepted_visit())
        services.mark_done(visit, 'patient_done')
        with self.assertRaises(services.BookingError):
            services.reject(visit)

    def test_rating_once_and_only_after_the_visit(self):
        visit = self.accepted_visit()
        with self.assertRaises(services.BookingError):
            services.rate(visit, 5)
        self.in_the_past(visit)
        services.mark_done(visit, 'patient_done')
        with self.assertRaises(services.BookingError):
            services.rate(visit, 9)

        services.rate(visit, 4, 'Kind')
        with self.assertRaises(services.BookingError):
            services.rate(visit, 1)
        self.assertEqual([rate.rate for rate in Rate.objects.filter(doctor=self.doctor)], [4])


class PageTests(VisitTestCase):
    def test_visitors_can_look_but_not_book(self):
        self.assertContains(self.client.get('/doctors/'), 'Ali Test')
        self.assertEqual(self.client.get(f'/doctors/{self.doctor.pk}/book/').status_code, 302)

    def test_search_filters_the_list(self):
        make_profile('doctor', 'omar', governorate='giza')
        self.assertNotContains(self.client.get('/doctors/?governorate=giza'), 'Ali Test')
        self.assertContains(self.client.get('/doctors/?governorate=cairo&specialty=cardiology&name=ali'), 'Ali Test')

    def test_book_and_answer_on_the_site(self):
        self.client.force_login(self.patient.user)
        page = self.client.get(f'/doctors/{self.doctor.pk}/book/')
        when = f'{self.day.isoformat()} 10:00:00'
        self.assertContains(page, f'value="{when}"')
        self.assertNotContains(page, 'checked')
        self.assertContains(self.client.get(f'/doctors/{self.doctor.pk}/book/', {'when': when}), 'checked', count=1)
        response = self.client.post(f'/doctors/{self.doctor.pk}/book/', {
            'when': when, 'disease_description': 'Fever', 'governorate': 'cairo', 'address': 'Home'})
        self.assertRedirects(response, '/visits/')
        visit = self.patient.doctor_requests.get()

        self.client.force_login(self.doctor.user)
        self.assertNotContains(self.client.get('/work/visits/'), self.patient.phone_number)
        self.client.post(f'/work/visits/{visit.pk}/accept/')
        self.assertContains(self.client.get('/work/visits/?show=accepted'), self.patient.phone_number)

    def test_nobody_can_touch_someone_elses_visit(self):
        visit = self.book()
        stranger, other_doctor = make_profile('patient', 'eve'), make_profile('doctor', 'zed')

        self.client.force_login(stranger.user)
        self.assertEqual(self.client.post(f'/visits/doctor/{visit.pk}/cancel/').status_code, 404)
        self.assertEqual(self.client.post(f'/work/visits/{visit.pk}/accept/').status_code, 403)
        self.client.force_login(other_doctor.user)
        self.assertEqual(self.client.post(f'/work/visits/{visit.pk}/accept/').status_code, 404)
        self.client.force_login(self.doctor.user)
        self.assertEqual(self.client.get(f'/work/visits/{visit.pk}/accept/').status_code, 405)

        visit.refresh_from_db()
        self.assertEqual(visit.status, PENDING)

    def test_every_list_opens(self):
        visit = self.book()
        services.accept(visit)
        for profile, page in ((self.patient, '/visits/'), (self.doctor, '/work/visits/')):
            self.client.force_login(profile.user)
            for tab in ('waiting', 'accepted', 'completed', 'closed'):
                with self.subTest(page, tab=tab):
                    self.assertEqual(self.client.get(f'{page}?show={tab}').status_code, 200)
        self.assertEqual(self.client.get('/work/visits/?show=x').status_code, 404)

    def test_working_hours_are_replaced(self):
        self.client.force_login(self.doctor.user)
        self.client.post('/work/hours/', {'monday': ['09:00', '09:30'], 'tuesday-extra': '18:15'})
        hours = {(slot.day, slot.time) for slot in self.doctor.slots.all()}
        self.assertEqual(hours, {('monday', time(9)), ('monday', time(9, 30)), ('tuesday', time(18, 15))})
        self.assertContains(self.client.get('/work/hours/'), '6:15 PM')

    def test_nurse_manages_only_her_services(self):
        nurse, other = make_profile('nurse', 'huda'), make_profile('nurse', 'rana')
        foreign = other.nurse_services.create(name='Injection', price=50)
        self.client.force_login(nurse.user)

        self.client.post('/work/services/', {'name': 'Wound care', 'price': '120'})
        self.client.post('/work/services/', {'name': 'Free', 'price': '-5'})
        self.assertEqual([service.name for service in nurse.nurse_services.all()], ['Wound care'])
        self.assertEqual(self.client.post(f'/work/services/{foreign.pk}/delete/').status_code, 404)


class ApiTests(VisitTestCase):
    call = staticmethod(call_api)

    def test_the_whole_visit_through_the_api(self):
        page = self.call(self.patient, 'get', f'doctor/{self.doctor.pk}/book/').json()
        self.assertEqual(page['all_slots'][self.day.strftime('%A').lower()]['morning'], ['10:00', '11:00'])
        booked = self.call(self.patient, 'post', f'doctor/{self.doctor.pk}/book/', {
            'date': self.day.isoformat(), 'time': '10:00', 'disease_description': 'Fever',
            'governorate': 'cairo', 'address': 'Home'})
        self.assertEqual(booked.status_code, 201, booked.content)
        visit = self.patient.doctor_requests.get()

        waiting = self.call(self.doctor, 'get', 'doctor/requests/pending/').json()['pending'][0]
        self.assertEqual(waiting['requester_phone'], '')
        self.assertIn('11:00', waiting['available_slots'])
        self.call(self.doctor, 'post', f'doctor/requests/action/{visit.pk}/', {'action': 'accept'})
        self.in_the_past(visit)
        self.call(self.doctor, 'post', f'doctor/requests/done/{visit.pk}/')
        done = self.call(self.patient, 'post', f'doctor/done/{visit.pk}/').json()
        self.assertEqual(done['status'], COMPLETED)
        self.assertEqual(len(self.call(self.patient, 'get', 'patient/requests/doctor/done/').json()['completed']), 1)

    def test_rules_become_errors_not_crashes(self):
        visit = self.book()
        self.assertEqual(self.call(self.doctor, 'post', f'doctor/requests/done/{visit.pk}/').status_code, 400)
        self.assertEqual(self.call(self.patient, 'post', f'doctor/requests/action/{visit.pk}/', {'action': 'accept'}).status_code, 403)
        stranger = make_profile('patient', 'eve')
        self.assertEqual(self.call(stranger, 'post', f'doctor/cancel/{visit.pk}/').status_code, 404)
        self.assertEqual(self.call(self.doctor, 'post', 'doctor/slots/save/', {'day': 'x', 'times': ['09:00']}).status_code, 400)
        self.assertEqual(self.call(self.doctor, 'post', 'doctor/slots/save/', {'days': {'monday': 'x'}}).status_code, 400)

    def test_dashboards_and_lists_answer(self):
        nurse = make_profile('nurse', 'huda')
        nurse.nurse_services.create(name='Injection', price=50)
        add_daily_slots(nurse, 9)
        for profile, path in (
            (self.doctor, 'dashboard/doctor/'), (nurse, 'dashboard/nurse/'), (self.patient, 'dashboard/patient/'),
            (nurse, 'nurse/slots/'), (nurse, 'nurse/requests/accepted/'),
            (self.patient, 'patient/requests/nurse/booking/'), (self.patient, 'patient/requests/doctor/booking/'),
        ):
            with self.subTest(path):
                self.assertEqual(self.call(profile, 'get', path).status_code, 200)

    def test_nurse_screens_get_the_names_they_read(self):
        """The mobile screens for nurses ask for "Monday" and read one list called slots."""
        nurse = make_profile('nurse', 'huda', money=75)
        self.call(nurse, 'post', 'nurse/slots/save/', {'day': 'Monday', 'times': ['09:00', '18:00']})
        answer = self.call(nurse, 'get', 'nurse/slots/?day=Monday').json()
        self.assertEqual([slot['time'] for slot in answer['slots']], ['09:00', '18:00'])
        self.assertEqual(self.call(nurse, 'get', 'dashboard/nurse/').json()['wallet_balance'], '75.00')

    def test_doctor_sees_that_the_patient_confirmed(self):
        visit = self.book()
        services.accept(visit)
        self.in_the_past(visit)
        services.mark_done(visit, 'patient_done')
        listed = self.call(self.doctor, 'get', 'doctor/requests/accepted/').json()['accepted'][0]
        self.assertTrue(listed['patient_done'])

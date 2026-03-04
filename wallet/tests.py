from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from bookings import services as visits
from project.testing import add_daily_slots, balance, make_profile, money

from .models import Wallet
from .services import (
    approve_withdraw_request, charge_wallet, create_withdraw_request, get_provider_earnings,
    process_deposit, reconcile_wallet_balance, refund_payment, release_payment,
)


class WalletTests(TestCase):
    def setUp(self):
        self.patient = make_profile('patient', 'mona', money=0)
        self.wallet = self.patient.user.wallet
        process_deposit(self.wallet, money(1000))

    def test_a_wallet_never_goes_below_zero(self):
        with self.assertRaises(ValueError):
            charge_wallet(self.wallet, money('1000.01'), 'Visit')
        self.assertEqual(balance(self.patient), money(1000))

    def test_every_change_is_in_the_ledger(self):
        charge_wallet(self.wallet, money(300), 'Visit')
        approve_withdraw_request(create_withdraw_request(self.wallet, money(100), bank_name='Bank'))

        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, money(600))
        self.assertTrue(reconcile_wallet_balance(self.wallet)['is_reconciled'])

    def test_pages_open_and_refuse_bad_amounts(self):
        self.client.force_login(self.patient.user)
        for page in ('', 'transactions/', 'transactions/?type=deposit', 'deposit/', 'withdraw/', 'notifications/'):
            with self.subTest(page):
                self.assertEqual(self.client.get(f'/wallet/{page}').status_code, 200)
        for amount in ('-5', 'x', '0', '99999999', 'NaN'):
            with self.subTest(amount):
                self.client.post('/wallet/deposit/', {'amount': amount})
                self.assertEqual(balance(self.patient), money(1000))
        self.client.post('/wallet/deposit/', {'amount': '50'})
        self.assertEqual(balance(self.patient), money(1050))
        self.client.post('/wallet/withdraw/', {'amount': '2000', 'bank_name': 'B', 'account_holder': 'M'})
        self.assertEqual(balance(self.patient), money(1050))

    def test_same_deposit_sent_twice_adds_money_once(self):
        client = APIClient()
        client.force_authenticate(self.patient.user)
        data = {'amount': '50.00', 'cardholder_name': 'Mona', 'card_last4': '4242', 'card_type': 'visa'}
        first = client.post('/wallet/api/deposit/', data, headers={'X-Idempotency-Key': 'abc'})
        self.assertEqual(first.status_code, 201, first.content)
        client.post('/wallet/api/deposit/', data, headers={'X-Idempotency-Key': 'abc'})
        self.assertEqual(balance(self.patient), money(1050))

    def test_admin_pages_are_for_staff(self):
        pages = ('', f'user/{self.patient.user.pk}/', 'providers/')
        make_profile('doctor', 'ali')
        self.client.force_login(self.patient.user)
        for page in pages:
            self.assertEqual(self.client.get(f'/wallet/admin-dashboard/{page}').status_code, 302)
        self.patient.user.is_staff = True
        self.patient.user.save()
        for page in pages:
            with self.subTest(page):
                self.assertEqual(self.client.get(f'/wallet/admin-dashboard/{page}').status_code, 200)


class HeldPaymentTests(TestCase):
    def setUp(self):
        self.patient, self.doctor = make_profile('patient', 'mona'), make_profile('doctor', 'ali')
        add_daily_slots(self.doctor, 10)
        self.visit = visits.book(
            self.patient, self.doctor.pk, 'doctor', day=timezone.localdate() + timedelta(days=1), slot='10:00',
            description='Fever', governorate='cairo', address='Home')

    def test_money_is_returned_or_paid_only_once(self):
        stale = type(self.visit).objects.get(pk=self.visit.pk)

        refund_payment(self.visit)
        refund_payment(stale)
        release_payment(stale)

        self.assertEqual(balance(self.patient), money(1000))
        self.assertEqual(balance(self.doctor), money(1000))

    def test_a_failed_payout_changes_nothing(self):
        type(self.visit).objects.update(status='accepted', date=timezone.localdate() - timedelta(days=1), patient_done=True)
        self.visit.refresh_from_db()
        with mock.patch('wallet.services.wallet_service.notify_earning', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                visits.mark_done(self.visit, 'provider_done')

        self.visit.refresh_from_db()
        self.assertEqual((self.visit.status, self.visit.payment), ('accepted', 'held'))
        self.assertEqual(balance(self.doctor), money(1000))

    def test_adding_money_is_not_income(self):
        process_deposit(self.doctor.user.wallet, money(500))
        release_payment(self.visit)
        earnings = get_provider_earnings(Wallet.objects.get(user=self.doctor.user))
        self.assertEqual((earnings['total_income'], earnings['net_profit']), (money(200), money(170)))

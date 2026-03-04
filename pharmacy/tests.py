from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from project.testing import balance, call_api, make_profile, money

from . import services
from .models import Order

PLACE = {'phone_number': '01012345678', 'governorate': 'cairo', 'address': 'Home'}


class OrderTests(TestCase):
    def setUp(self):
        self.patient = make_profile('patient', 'mona', money=1000)
        self.shop = make_profile('pharmacist', 'nabil', money=0)
        self.medicine = self.shop.medicines.create(name='Paracetamol', price=30, stock=5)

    def order(self, count=2, buyer=None):
        return services.order((buyer or self.patient).user, self.shop, {self.medicine.pk: count}, **PLACE)

    def stock(self):
        self.medicine.refresh_from_db()
        return self.medicine.stock

    def test_ordering_takes_stock_and_holds_money(self):
        order = self.order()
        self.assertEqual((order.total_price, order.payment, self.stock()), (money(60), 'held', 3))
        self.assertEqual(balance(self.patient), money(940))

    def test_impossible_orders_change_nothing(self):
        poor = make_profile('patient', 'eve', money=10)
        foreign = make_profile('pharmacist', 'other').medicines.create(name='X', price=1, stock=9)
        attempts = (
            lambda: self.order(6), lambda: self.order(0), lambda: self.order(1, poor),
            lambda: services.order(self.patient.user, self.shop, {foreign.pk: 1}, **PLACE),
        )
        for number, attempt in enumerate(attempts):
            with self.subTest(number), self.assertRaises(services.OrderError):
                attempt()
        self.assertEqual((self.stock(), Order.objects.count()), (5, 0))
        self.assertEqual((balance(self.patient), balance(poor)), (money(1000), money(10)))

    def test_reject_and_cancel_return_stock_and_money_once(self):
        for action in (services.reject, services.cancel):
            with self.subTest(action.__name__):
                order = self.order()
                action(order)
                with self.assertRaises(services.OrderError):
                    action(order)
                self.assertEqual((self.stock(), balance(self.patient)), (5, money(1000)))

    def test_pharmacy_is_paid_when_the_buyer_confirms(self):
        order = self.order()
        services.accept(order)
        with self.assertRaises(services.OrderError):
            services.confirm(order)
        services.deliver(order)
        with self.assertRaises(services.OrderError):
            services.reject(order)
        self.assertEqual(balance(self.shop), 0)

        services.confirm(order)
        self.assertEqual(balance(self.shop), money(51))  # 60 - 15%
        services.rate(order, 5)
        with self.assertRaises(services.OrderError):
            services.rate(order, 5)

    def test_unanswered_order_is_returned_after_two_days(self):
        order = self.order()
        services.close_unanswered(Order.objects.all())
        self.assertEqual(self.stock(), 3)
        Order.objects.update(created_at=timezone.now() - timedelta(days=2, minutes=1))
        services.close_unanswered(Order.objects.all())
        order.refresh_from_db()
        self.assertEqual((order.status, self.stock(), balance(self.patient)), ('rejected', 5, money(1000)))

    def test_unapproved_or_empty_pharmacies_are_hidden(self):
        self.assertContains(self.client.get('/pharmacies/?medicine=para'), 'Nile Pharmacy')
        self.assertNotContains(self.client.get('/pharmacies/?medicine=zzz'), 'Nile Pharmacy')
        self.medicine.stock = 0
        self.medicine.save()
        self.assertEqual(self.client.get(f'/pharmacies/{self.shop.pk}/').status_code, 404)

    def test_the_pages_from_order_to_payment(self):
        page = f'/pharmacies/{self.shop.pk}/'
        self.assertContains(self.client.get(page), 'log in')
        self.client.force_login(self.patient.user)
        self.assertRedirects(self.client.post(page, {f'medicine-{self.medicine.pk}': '2', **PLACE}), '/orders/')
        order = Order.objects.get()

        self.client.force_login(self.shop.user)
        for action in ('accept', 'deliver'):
            self.client.post(f'/work/orders/{order.pk}/{action}/')
            self.assertEqual(self.client.get('/work/orders/').status_code, 200)
        self.client.force_login(self.patient.user)
        self.assertContains(self.client.get('/orders/'), 'I received it')
        self.client.post(f'/orders/{order.pk}/received/')
        self.assertContains(self.client.get('/orders/?show=completed'), 'Rate this pharmacy')
        self.assertEqual(balance(self.shop), money(51))

    def test_nobody_can_touch_someone_elses_order_or_medicine(self):
        order = self.order()
        other = make_profile('pharmacist', 'other')
        self.client.force_login(other.user)
        self.assertEqual(self.client.post(f'/work/orders/{order.pk}/accept/').status_code, 404)
        self.assertEqual(self.client.post(f'/work/medicines/{self.medicine.pk}/delete/').status_code, 404)
        self.assertEqual(self.client.get(f'/work/medicines/{self.medicine.pk}/').status_code, 404)
        self.client.force_login(make_profile('patient', 'eve').user)
        self.assertEqual(self.client.post(f'/orders/{order.pk}/cancel/').status_code, 404)

    def test_pharmacist_edits_the_shelf(self):
        self.client.force_login(self.shop.user)
        self.client.post('/work/medicines/', {'name': 'Vitamin C', 'price': '45', 'stock': '10'})
        self.client.post('/work/medicines/', {'name': 'Bad', 'price': '-1', 'stock': '10'})
        self.assertEqual([item.name for item in self.shop.medicines.all()], ['Paracetamol', 'Vitamin C'])
        self.assertContains(self.client.get('/work/medicines/'), 'Vitamin C')

    def test_admin_settles_an_order_nobody_confirmed(self):
        admin = make_profile('patient', 'boss').user
        admin.is_staff = admin.is_superuser = True
        admin.save()
        self.client.force_login(admin)
        for action, status, stock in (('return_money', 'rejected', 5), ('pay_provider', 'completed', 3)):
            with self.subTest(action):
                order = self.order()
                services.accept(order)
                services.deliver(order)
                for _ in range(2):
                    self.client.post('/admin/pharmacy/order/', {'action': action, '_selected_action': order.pk})
                order.refresh_from_db()
                self.assertEqual((order.status, self.stock()), (status, stock))
        self.assertEqual(balance(self.shop), money(51))
        self.assertEqual(balance(self.patient), money(940))


class PharmacyApiTests(TestCase):
    def setUp(self):
        self.patient = make_profile('patient', 'mona', money=1000)
        self.shop = make_profile('pharmacist', 'nabil', money=0, phone_number='01033333333')
        self.medicine = self.shop.medicines.create(name='Paracetamol', price=30, stock=5)

    def order(self, medicines):
        return call_api(self.patient, 'post', f'pharmacies/{self.shop.pk}/order/', {'medicines': medicines, **PLACE})

    def test_from_search_to_rating(self):
        found = call_api(self.patient, 'get', 'pharmacies/?medicine=para').json()['pharmacies']
        self.assertEqual([shop['name'] for shop in found], ['Nile Pharmacy'])
        self.assertEqual(call_api(self.patient, 'get', 'pharmacies/?governorate=giza').json()['pharmacies'], [])
        shelf = call_api(self.patient, 'get', f'pharmacies/{self.shop.pk}/').json()['medicines']
        self.assertEqual([(item['id'], item['price'], item['stock']) for item in shelf], [(self.medicine.pk, '30.00', 5)])

        ordered = self.order({self.medicine.pk: 2})
        self.assertEqual(ordered.status_code, 201, ordered.content)
        self.assertEqual(balance(self.patient), money(940))
        order = Order.objects.get(pk=ordered.json()['id'])
        waiting = call_api(self.patient, 'get', 'orders/').json()['orders'][0]
        self.assertEqual((waiting['total_price'], waiting['pharmacy_phone']), ('60.00', ''))
        self.assertEqual(waiting['items'], [{'name': 'Paracetamol', 'price': '30.00', 'quantity': 2}])

        services.accept(order)
        self.assertEqual(call_api(self.patient, 'get', 'orders/').json()['orders'][0]['pharmacy_phone'], '01033333333')
        services.deliver(order)
        received = call_api(self.patient, 'post', f'orders/{order.pk}/received/')
        self.assertEqual(received.json()['status'], 'completed')
        self.assertEqual(balance(self.shop), money(51))
        self.assertEqual(call_api(self.patient, 'post', f'orders/{order.pk}/rate/', {'stars': 5}).status_code, 200)
        self.assertEqual(call_api(self.patient, 'post', f'orders/{order.pk}/rate/', {'stars': 5}).status_code, 400)
        self.assertTrue(call_api(self.patient, 'get', 'orders/?show=completed').json()['orders'][0]['rated'])

    def test_cancelling_returns_the_money_once(self):
        page = f'orders/{self.order({self.medicine.pk: 2}).json()["id"]}/cancel/'
        self.assertEqual(call_api(self.patient, 'post', page).json()['status'], 'cancelled')
        self.assertEqual(call_api(self.patient, 'post', page).status_code, 400)
        self.assertEqual(balance(self.patient), money(1000))

    def test_impossible_orders_are_400_and_change_nothing(self):
        pk = self.medicine.pk
        for medicines in (None, [], [pk], {}, {'x': 1}, {pk: -1}, {pk: 1.5}, {pk: 0}, {pk: 6}, {pk: 10 ** 30}, {10 ** 30: 1}):
            with self.subTest(medicines):
                self.assertEqual(self.order(medicines).status_code, 400)
        self.assertEqual(call_api(self.patient, 'get', 'orders/?show=wrong').status_code, 400)
        self.assertEqual((Order.objects.count(), balance(self.patient)), (0, money(1000)))

    def test_a_second_user_cannot_see_or_change_an_order(self):
        order_id = self.order({self.medicine.pk: 1}).json()['id']
        stranger = make_profile('patient', 'eve')
        self.assertEqual(call_api(stranger, 'get', 'orders/').json()['orders'], [])
        for action in ('cancel', 'received', 'rate'):
            with self.subTest(action):
                self.assertEqual(call_api(stranger, 'post', f'orders/{order_id}/{action}/', {'stars': 1}).status_code, 404)
        self.assertEqual(call_api(self.shop, 'get', 'orders/').status_code, 403)
        self.assertEqual(Order.objects.get().status, 'pending')

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from .testing import TemporaryMediaMixin, add_daily_slots, make_profile

User = get_user_model()


class HomeTests(TestCase):
    def test_search_opens_the_right_list(self):
        for query, target in (
            ('need=doctor&governorate=giza', '/doctors/?governorate=giza'),
            ('need=pharmacy&governorate=', '/pharmacies/'),
            ('need=nurse&governorate=//evil.example', '/nurses/'),
        ):
            with self.subTest(query):
                self.assertEqual(self.client.get(f'/?{query}')['Location'], target)

    def test_only_people_with_free_times_are_shown(self):
        busy, free = make_profile('doctor', 'busy'), make_profile('doctor', 'free')
        add_daily_slots(free, 10)
        page = self.client.get('/')
        self.assertContains(page, 'Free Test')
        self.assertNotContains(page, 'Busy Test')


@override_settings(DEMO=True)
class DailyDemoResetTests(TemporaryMediaMixin, TransactionTestCase):
    def test_first_visit_of_a_day_starts_the_demo_again(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(User.objects.filter(role='patient').count(), 1)

        make_profile('patient', 'visitor')
        self.client.get('/')
        self.assertTrue(User.objects.filter(username='visitor').exists())

        User.objects.update(date_joined=timezone.now() - timedelta(days=1))
        self.client.post('/auth/login/demo/', {'role': 'patient'})
        self.assertFalse(User.objects.filter(username='visitor').exists())
        self.assertEqual(self.client.get('/').wsgi_request.user.role, 'patient')

    @override_settings(DEMO=False)
    def test_a_normal_site_is_never_erased(self):
        make_profile('patient', 'visitor')
        User.objects.update(date_joined=timezone.now() - timedelta(days=30))
        self.client.get('/')
        self.assertTrue(User.objects.filter(username='visitor').exists())

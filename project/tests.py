from django.test import TestCase

from .testing import add_daily_slots, make_profile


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

import io
import re
import tempfile
from datetime import date
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from PIL import Image
from rest_framework_simplejwt.tokens import RefreshToken

from pharmacy.models import Medicine
from project.testing import PROFILES, TemporaryMediaMixin, call_api, make_profile

from .models import Doctor, PendingUser

User = get_user_model()

OLD_PASSWORD = 'OldPass123!'
NEW_PASSWORD = 'NewPass456!'


def last_code():
    """The six-digit code in the newest email."""
    return re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)


def wrong_code():
    return '000000' if last_code() != '000000' else '111111'


class AccountTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            'mona', 'mona@example.com', OLD_PASSWORD, role='patient',
        )

    def password_is(self, password):
        self.user.refresh_from_db()
        return self.user.check_password(password)


class PasswordResetTests(AccountTestCase):
    def test_web_reset_needs_the_emailed_code(self):
        self.client.post('/auth/forget/password', {'email': self.user.email})

        self.client.post('/auth/reset/password/', {'password': NEW_PASSWORD, 'confirm': NEW_PASSWORD})

        self.assertTrue(self.password_is(OLD_PASSWORD))

    def test_web_reset_works_with_the_code(self):
        self.client.post('/auth/forget/password', {'email': self.user.email})
        self.client.post('/auth/verify/otp/forget', {'code': last_code()})

        self.client.post('/auth/reset/password/', {'password': NEW_PASSWORD, 'confirm': NEW_PASSWORD})

        self.assertTrue(self.password_is(NEW_PASSWORD))

    def test_login_password_step_does_not_open_password_reset(self):
        self.client.post('/auth/login/', {'username': 'mona', 'password': OLD_PASSWORD})

        self.client.post('/auth/reset/password/', {'password': NEW_PASSWORD, 'confirm': NEW_PASSWORD})

        self.assertTrue(self.password_is(OLD_PASSWORD))

    def api_reset(self, **extra):
        return self.client.post('/api/auth/reset-password/', {
            'email': self.user.email, 'password': NEW_PASSWORD, 'confirm': NEW_PASSWORD, **extra,
        })

    def test_api_reset_needs_a_reset_token(self):
        self.assertEqual(self.api_reset().status_code, 400)
        self.assertEqual(self.api_reset(reset_token='made-up').status_code, 400)
        self.assertTrue(self.password_is(OLD_PASSWORD))

    def test_api_reset_token_works_once(self):
        self.client.post('/api/auth/forget-password/', {'email': self.user.email})
        reply = self.client.post('/api/auth/verify-otp-forget-password/', {
            'email': self.user.email, 'otp': last_code(),
        })
        token = reply.json()['reset_token']

        self.assertEqual(self.api_reset(reset_token=token).status_code, 200)
        self.assertTrue(self.password_is(NEW_PASSWORD))
        self.assertEqual(self.api_reset(reset_token=token).status_code, 400)

    def test_unknown_email_gets_the_same_answer(self):
        known = self.client.post('/api/auth/forget-password/', {'email': self.user.email})
        unknown = self.client.post('/api/auth/forget-password/', {'email': 'nobody@example.com'})

        self.assertEqual((known.status_code, known.json()), (unknown.status_code, unknown.json()))


class LoginCodeTests(AccountTestCase):
    def api_login(self):
        return self.client.post('/api/auth/login/', {'username': 'mona', 'password': OLD_PASSWORD})

    def api_verify(self, code):
        return self.client.post('/api/auth/verify-otp-login/', {'username': 'mona', 'otp': code})

    def test_web_login_needs_password_and_code(self):
        self.client.post('/auth/login/', {'username': 'mona', 'password': OLD_PASSWORD})
        self.assertNotIn('_auth_user_id', self.client.session)

        self.client.post('/auth/verify/otp/login/', {'code': last_code()})
        self.assertEqual(self.client.session['_auth_user_id'], str(self.user.pk))

    def test_code_is_locked_after_three_wrong_tries(self):
        self.api_login()
        code, wrong = last_code(), wrong_code()
        for _ in range(3):
            self.assertEqual(self.api_verify(wrong).status_code, 400)

        self.assertEqual(self.api_verify(code).status_code, 400)

    def test_resend_does_not_start_a_login_without_a_password(self):
        self.client.post('/api/auth/resend-otp/', {'source': 'login', 'username': 'mona'})

        self.assertEqual(len(mail.outbox), 0)

    def test_code_for_one_purpose_does_not_work_for_another(self):
        self.client.post('/api/auth/forget-password/', {'email': self.user.email})

        self.assertEqual(self.api_verify(last_code()).status_code, 400)

    def test_pending_user_with_the_same_id_does_not_share_codes(self):
        PendingUser.objects.create(
            id=self.user.id, username='omar', email='omar@example.com',
            password=make_password(OLD_PASSWORD), first_name='Omar', last_name='Ali', role='patient',
        )
        self.api_login()

        self.client.post(f'/api/auth/verify-otp-register/{self.user.id}/', {'otp': last_code()})

        self.assertFalse(User.objects.filter(username='omar').exists())


class BlockedUserTests(AccountTestCase):
    def block(self):
        User.objects.filter(pk=self.user.pk).update(is_Blocked=True)

    def test_blocked_user_cannot_start_a_login(self):
        self.block()
        self.client.post('/auth/login/', {'username': 'mona', 'password': OLD_PASSWORD})
        self.assertEqual(len(mail.outbox), 0)

    def test_blocking_ends_an_open_session(self):
        self.client.force_login(self.user)
        self.assertNotIn('/auth/login/', self.client.get('/auth/').url)
        self.block()
        self.assertIn('/auth/login/', self.client.get('/auth/').url)

    def test_blocking_ends_an_api_token(self):
        self.client.post('/api/auth/login/', {'username': 'mona', 'password': OLD_PASSWORD})
        tokens = self.client.post('/api/auth/verify-otp-login/', {'username': 'mona', 'otp': last_code()}).json()
        header = {'Authorization': f'Bearer {tokens["access"]}'}
        self.assertEqual(self.client.get('/api/auth/user-role/', headers=header).status_code, 200)
        self.block()
        self.assertEqual(self.client.get('/api/auth/user-role/', headers=header).status_code, 401)


class UploadedFileTests(TemporaryMediaMixin, AccountTestCase):
    def setUp(self):
        super().setUp()
        for name in ('patients/profile/me.txt', 'patients/national_id_pic/front/id.txt'):
            path = self.media / name
            path.parent.mkdir(parents=True)
            path.write_text('file')

    def status(self, path):
        response = self.client.get(path)
        response.close()
        return response.status_code

    def test_profile_pictures_are_public(self):
        self.assertEqual(self.status('/media/patients/profile/me.txt'), 200)

    def test_identity_documents_are_for_admins_only(self):
        document = '/media/patients/national_id_pic/front/id.txt'
        sneaky = '/media/patients/profile/../national_id_pic/front/id.txt'
        self.client.force_login(self.user)
        self.assertEqual(self.status(document), 404)
        self.assertIn(self.status(sneaky), (400, 404))

        self.client.force_login(User.objects.create_superuser('boss', 'boss@example.com', OLD_PASSWORD))
        self.assertEqual(self.status(document), 200)


def picture(name='me.png'):
    data = io.BytesIO()
    Image.new('RGB', (2, 2)).save(data, 'PNG')
    return SimpleUploadedFile(name, data.getvalue(), 'image/png')


def pdf(name='card.pdf', content=b'%PDF-1.4 sample'):
    return SimpleUploadedFile(name, content, 'application/pdf')


def doctor_data(**changes):
    return {
        'gender': 'female', 'phone_number': '01012345678', 'governorate': 'giza',
        'address': '12 Test Street, near the base', 'profile_pic': picture(),
        'date_of_birth': '1985-04-01', 'specification': 'cardiology',
        'university': 'cairo_university', 'price': '400',
        'national_id_pic_front': picture(), 'national_id_pic_back': picture(),
        'syndicate_card': pdf(), 'practice_permit': pdf(), 'graduation_certificate': pdf(),
        **changes,
    }


class SignupTests(TemporaryMediaMixin, TestCase):
    signup = {'role': 'patient', 'first_name': 'Basem', 'last_name': "Abu-Test", 'username': 'basem',
              'email': 'basem@example.com', 'password': NEW_PASSWORD}

    def setUp(self):
        super().setUp()
        cache.clear()

    def test_signup_creates_the_account_after_the_code(self):
        self.client.post('/auth/register/', self.signup)
        self.assertFalse(User.objects.exists())

        reply = self.client.post('/auth/verify/otp/signup/', {'code': last_code()})

        self.assertRedirects(reply, '/auth/profile/new/')
        self.assertTrue(User.objects.get(username='basem').check_password(NEW_PASSWORD))

    def test_role_must_be_one_of_ours(self):
        for url in ('/auth/register/', '/api/auth/register/'):
            self.client.post(url, {**self.signup, 'role': 'admin'})
        self.assertFalse(PendingUser.objects.exists())

    def test_username_taken_during_signup(self):
        self.client.post('/auth/register/', self.signup)
        User.objects.create_user('basem', 'first@example.com', OLD_PASSWORD, role='patient')

        self.client.post('/auth/verify/otp/signup/', {'code': last_code()})

        self.assertEqual(User.objects.get().email, 'first@example.com')

    def new_doctor(self, **changes):
        user = User.objects.create_user('salma', 'salma@example.com', OLD_PASSWORD, role='doctor')
        self.client.force_login(user)
        reply = self.client.post('/auth/profile/new/', doctor_data(**changes))
        user.refresh_from_db()
        return user, reply

    def test_doctor_profile_waits_for_approval(self):
        user, _ = self.new_doctor()
        self.assertEqual(user.doctor.price, 400)
        self.assertTrue(user.needs_approval)

    def test_bad_details_are_refused(self):
        too_young = f'{date.today().year - 20}-01-01'
        for changes in (
            {'date_of_birth': too_young}, {'price': '-5'}, {'phone_number': '12345'},
            {'syndicate_card': pdf('card.pdf', b'<script>alert(1)</script>')},
            {'syndicate_card': pdf('card.html')},
            {'profile_pic': pdf('me.png')},
        ):
            with self.subTest(changes):
                User.objects.all().delete()
                _, reply = self.new_doctor(**changes)
                self.assertEqual(reply.status_code, 200)
                self.assertEqual(list(reply.context['form'].errors), list(changes))
                self.assertFalse(Doctor.objects.exists())

    def test_api_refuses_a_profile_for_another_role(self):
        user = User.objects.create_user('mona', 'mona@example.com', OLD_PASSWORD, role='patient')
        header = {'Authorization': f'Bearer {RefreshToken.for_user(user).access_token}'}

        reply = self.client.post('/api/auth/doctor/', doctor_data(), headers=header)

        self.assertEqual(reply.status_code, 403)
        self.assertFalse(Doctor.objects.exists())

    def test_profile_pages_need_a_login(self):
        for url in ('/auth/', '/auth/profile/new/', '/auth/profile/edit/'):
            self.assertIn('/auth/login/', self.client.get(url).url)


def load_demo_data():
    """The command copies pictures to the uploads folder, so give it a temporary one."""
    with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
        call_command('demo_data', stdout=io.StringIO())
        return sorted(path.name for path in Path(folder).rglob('*.webp'))


class ProfilePageTests(TestCase):
    def test_every_role_can_open_its_profile(self):
        for role in PROFILES:
            with self.subTest(role):
                self.client.force_login(make_profile(role, f'user{role}').user)
                self.assertContains(self.client.get('/auth/'), 'Edit profile')


class DemoDataTests(TestCase):
    def test_demo_people_only_use_choices_the_forms_accept(self):
        with self.settings(DEBUG=True):
            load_demo_data()
        for user in User.objects.exclude(username='admin'):
            with self.subTest(user.username):
                profile = user.profile
                uploads = [field.name for field in profile._meta.fields if hasattr(field, 'upload_to')]
                profile.clean_fields(exclude=[*uploads, 'gender', 'university'])


class DonorProfileApiTests(TemporaryMediaMixin, TestCase):
    PAGE = 'donor/profile/edit/'

    def test_donor_reads_and_changes_only_their_own_details(self):
        donor, other = make_profile('donor', 'samy', profile_pic=picture()), make_profile('donor', 'karim')
        shown = call_api(donor, 'get', self.PAGE)
        self.assertEqual(shown.status_code, 200)
        self.assertEqual((shown.json()['username'], shown.json()['address']), ('samy', '5 Nile St'))
        self.assertNotIn('national_id_pic_front', shown.json())

        changes = {**shown.json(), 'address': '7 Pyramids St'}
        changes.pop('profile_pic')
        saved = call_api(donor, 'post', self.PAGE, changes)
        self.assertEqual(saved.status_code, 200, saved.content)
        donor.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((donor.address, other.address), ('7 Pyramids St', '5 Nile St'))
        self.assertEqual(call_api(donor, 'post', self.PAGE, {**changes, 'username': 'karim'}).status_code, 400)

    def test_other_roles_have_no_donor_profile(self):
        self.assertEqual(call_api(make_profile('patient', 'mona'), 'get', self.PAGE).json(), {'error': 'Profile not found.'})


@override_settings(DEMO=True, FILE_UPLOAD_HANDLERS=['accounts.files.SkipUploads'])
class DemoTests(TemporaryMediaMixin, TestCase):
    """The public demo: ready accounts, no emails, no uploads, no admin."""

    @classmethod
    def setUpTestData(cls):
        cls.pictures = load_demo_data()

    def test_every_medicine_has_a_picture(self):
        names = sorted(Path(item.picture.name).name for item in Medicine.objects.all())
        self.assertEqual(names, self.pictures)
        self.assertEqual(len(names), 4)

    def test_visitor_enters_as_any_role_without_a_code(self):
        page = self.client.get(reverse('login'))
        for role in ('patient', 'donor', 'doctor', 'nurse', 'pharmacist'):
            with self.subTest(role):
                self.assertContains(page, f'value="{role}"')
                self.client.post(reverse('demo_login'), {'role': role})
                shown = self.client.get(reverse('user_profile'))
                self.assertEqual(shown.status_code, 200)
                self.assertEqual(shown.wsgi_request.user.role, role)

    def test_a_chosen_time_is_kept_after_entering(self):
        booking = reverse('book_doctor', args=[Doctor.objects.earliest('id').pk]) + '?when=2030-01-01+10:00:00'
        for role, asked, opened in (
            ('patient', booking, booking),
            ('doctor', booking, reverse('home')),
            ('patient', '//evil.example/', reverse('home')),
            ('patient', '', reverse('home')),
        ):
            with self.subTest(role=role, asked=asked):
                response = self.client.post(reverse('demo_login'), {'role': role, 'next': asked})
                self.assertEqual(response['Location'], opened)

    def test_unknown_role_is_not_found(self):
        self.assertEqual(self.client.post(reverse('demo_login'), {'role': 'admin'}).status_code, 404)

    def test_demo_has_no_admin_and_no_working_password(self):
        self.assertFalse(User.objects.filter(is_staff=True).exists())
        self.assertFalse(any(user.has_usable_password() for user in User.objects.all()))

    def test_nobody_can_sign_up_or_get_a_code(self):
        self.assertRedirects(self.client.get(reverse('register')), reverse('login'))
        self.client.post(reverse('forget_password'), {'email': 'mariam@example.com'})
        self.assertEqual(mail.outbox, [])

    def test_uploaded_files_are_dropped(self):
        self.client.post(reverse('demo_login'), {'role': 'patient'})
        form = self.client.get(reverse('edit_profile')).context['form']
        data = {name: form[name].value() or '' for name in form.fields if name != 'profile_pic'}
        saved = self.client.post(reverse('edit_profile'), {**data, 'address': '9 Nile St', 'profile_pic': picture()})
        self.assertEqual(saved.status_code, 302)
        patient = User.objects.get(role='patient').profile
        self.assertEqual((patient.address, bool(patient.profile_pic)), ('9 Nile St', False))


class DemoIsOffTests(TestCase):
    def test_demo_login_does_not_exist_on_a_normal_site(self):
        make_profile('patient', 'samy')
        self.assertEqual(self.client.post(reverse('demo_login'), {'role': 'patient'}).status_code, 404)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_demo_data_needs_debug_or_demo(self):
        with self.settings(DEBUG=False, DEMO=False), self.assertRaises(CommandError):
            call_command('demo_data', stdout=io.StringIO())


@override_settings(DEMO=True)
class BookingLinkTests(TestCase):
    def test_only_people_who_can_book_see_the_booking_links(self):
        load_demo_data()
        link = reverse('book_doctor', args=[Doctor.objects.earliest('id').pk])
        for page in (reverse('home'), reverse('doctors')):
            with self.subTest(page):
                self.client.logout()
                self.assertContains(self.client.get(page), link)
                self.client.force_login(User.objects.get(role='pharmacist'))
                self.assertNotContains(self.client.get(page), link)
                self.client.force_login(User.objects.get(role='patient'))
                self.assertContains(self.client.get(page), link)

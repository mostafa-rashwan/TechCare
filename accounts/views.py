from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from pharmacy.services import listing_problems
from wallet.services.provider_visibility_service import visibility_problems

from . import otp
from .forms import PROFILE_FORMS, RegisterForm, edit_form_for
from .models import PendingUser
from .validations import password_rule

User = get_user_model()

# Where each kind of code is typed, and where to go to start again.
OTP_PAGES = {
    otp.LOGIN: ('verify_otp_l', 'login'),
    otp.SIGNUP: ('verify_otp_s', 'register'),
    otp.RESET: ('verify_otp_forget_password', 'forget_password'),
}


def _wait_for_code(request, purpose, owner_id):
    """Remember who must type a code, and send them to the page for it."""
    request.session['otp'] = {'purpose': purpose, 'owner_id': owner_id}
    return redirect(OTP_PAGES[purpose][0])


def _code_owner_id(request, purpose):
    waiting = request.session.get('otp') or {}
    return waiting.get('owner_id') if waiting.get('purpose') == purpose else None


def _code_page(request, purpose, on_success):
    """Show the code form. Call on_success(owner_id) when the code is right."""
    start_page = OTP_PAGES[purpose][1]
    if (request.session.get('otp') or {}).get('purpose') != purpose:
        return redirect(start_page)

    errors = {}
    if request.method == 'POST':
        owner_id = _code_owner_id(request, purpose)
        code = request.POST.get('code', '').strip()
        try:
            otp.check_code(purpose, owner_id, code)
        except otp.TooManyTries:
            return redirect('verify_otp_faild')
        except otp.CodeError as error:
            errors['otp_invalid'] = str(error)
        else:
            del request.session['otp']
            return on_success(owner_id)

    return render(request, 'accounts/verify_otp.html', {
        'errors': errors, 'otp_type': purpose, 'url_back': start_page,
    })


def _resend(request, purpose, model):
    owner = model.objects.filter(id=_code_owner_id(request, purpose)).first()
    if owner:
        try:
            otp.resend_code(purpose, owner)
        except otp.CodeError:
            pass  # The page stays open, so the person can ask again.
    return redirect(OTP_PAGES[purpose][0])


def user_login(request):
    errors = {}
    if request.method == 'POST':
        user = authenticate(
            request,
            username=request.POST.get('username'),
            password=request.POST.get('password'),
        )
        if user is None:
            errors['login_error'] = 'Invalid username or password'
        else:
            try:
                otp.send_code(otp.LOGIN, user)
            except otp.CodeError as error:
                errors['login_error'] = str(error)
            else:
                return _wait_for_code(request, otp.LOGIN, user.id)
    return render(request, 'accounts/login.html', {'errors': errors, 'roles': DEMO_ROLES})


# What the demo's log in page says about each role.
DEMO_ROLES = (
    ('patient', 'Book a visit, order medicines or ask for blood'),
    ('doctor', 'Answer visit requests and set working hours'),
    ('nurse', 'Answer requests and list your services and prices'),
    ('pharmacist', 'Manage medicines and send out orders'),
    ('donor', 'See who needs your blood type and offer to help'),
)


@require_POST
def demo_login(request):
    """On the public demo only: enter as the first ready account of a role, with no password."""
    role = request.POST.get('role')
    if not settings.DEMO or role not in PROFILE_FORMS:
        raise Http404
    login(request, User.objects.filter(role=role).earliest('id'))
    # Someone who chose a time before entering goes on to the booking. Only addresses on this site count.
    next_page = request.POST.get('next', '')
    if role in ('patient', 'donor') and url_has_allowed_host_and_scheme(next_page, allowed_hosts=None):
        return redirect(next_page)
    return redirect('home')


def verify_otp_login(request):
    def log_in(user_id):
        login(request, get_object_or_404(User, id=user_id))
        return redirect('user_profile')

    return _code_page(request, otp.LOGIN, log_in)


@require_POST
def resend_otp_login(request):
    return _resend(request, otp.LOGIN, User)


def user_register(request):
    if settings.DEMO:
        return redirect('login')
    form = RegisterForm(request.POST or None, initial={'role': request.GET.get('role')})
    if request.method == 'POST' and form.is_valid():
        pending_user = form.save()
        try:
            otp.send_code(otp.SIGNUP, pending_user)
        except otp.CodeError as error:
            pending_user.delete()
            form.add_error(None, str(error))
        else:
            return _wait_for_code(request, otp.SIGNUP, pending_user.id)
    return render(request, 'accounts/register.html', {'form': form})


def verify_otp_signup(request):
    def create_account(pending_id):
        user = PendingUser.objects.get(id=pending_id).activate()
        if user is None:
            messages.error(request, 'This username or email was taken while you were signing up.')
            return redirect('register')
        login(request, user)
        return redirect('new_profile')

    return _code_page(request, otp.SIGNUP, create_account)


@require_POST
def resend_otp_signup(request):
    return _resend(request, otp.SIGNUP, PendingUser)


def verify_otp_faild(request):
    purpose = (request.session.pop('otp', None) or {}).get('purpose', otp.LOGIN)
    return render(request, 'accounts/verify_otp_faild.html', {'back_url': OTP_PAGES[purpose][1]})


@login_required
def new_profile(request):
    """The form a person fills in once, right after signing up."""
    role = request.user.role
    if role not in PROFILE_FORMS or request.user.profile:
        return redirect('user_profile')
    form = PROFILE_FORMS[role](request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        form.instance.user = request.user
        form.save()
        return redirect('user_profile')
    return render(request, 'accounts/profile_form.html', {
        'form': form, 'title': f'Your {request.user.get_role_display().lower()} details',
    })


@login_required
def edit_profile(request):
    profile = request.user.profile
    if profile is None:
        return redirect('user_profile')
    form = edit_form_for(request.user.role)(
        request.POST or None, request.FILES or None, instance=profile)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Your profile is updated.')
        return redirect('user_profile')
    return render(request, 'accounts/profile_form.html', {'form': form, 'title': 'Edit your profile'})


def forget_password(request):
    errors = {}
    if request.method == 'POST':
        # An unknown email gets the same page, so nobody can test who has an account.
        user = User.objects.filter(email__iexact=request.POST.get('email', '')).first()
        try:
            if user:
                otp.send_code(otp.RESET, user)
        except otp.CodeError as error:
            errors['exist_email'] = str(error)
        else:
            return _wait_for_code(request, otp.RESET, user.id if user else None)
    return render(request, 'accounts/forget_password.html', {'errors': errors})


def verify_otp_forget_password(request):
    def allow_reset(user_id):
        user = get_object_or_404(User, id=user_id)
        request.session['reset'] = {'email': user.email, 'token': otp.make_reset_token(user)}
        return redirect('reset_password')

    return _code_page(request, otp.RESET, allow_reset)


@require_POST
def resend_otp_forget_password(request):
    return _resend(request, otp.RESET, User)


def reset_password(request):
    allowed = request.session.get('reset') or {}
    user = otp.user_for_reset(allowed.get('email'), allowed.get('token'))
    if user is None:
        return redirect('forget_password')

    errors = {}
    if request.method == 'POST':
        password = request.POST.get('password', '')
        try:
            password_rule(password)
            if password != request.POST.get('confirm'):
                raise ValidationError('The passwords do not match.')
        except ValidationError as error:
            errors['password'] = error.message
        else:
            user.set_password(password)
            user.save()
            del request.session['reset']
            messages.success(request, 'Your password is changed. Log in with the new one.')
            return redirect('login')
    return render(request, 'accounts/reset_password.html', {'errors': errors})


@login_required
def user_profile(request):
    if request.user.role not in PROFILE_FORMS:
        return redirect('admin:index' if request.user.is_staff else 'home')
    if request.user.profile is None:
        return redirect('new_profile')
    profile = request.user.profile
    problems = []
    if request.user.role in ('doctor', 'nurse'):
        problems = visibility_problems(profile)
    elif request.user.role == 'pharmacist':
        problems = listing_problems(profile)
    return render(request, 'accounts/profile.html', {'profile': profile, 'problems': problems})


@require_POST
def user_logout(request):
    logout(request)
    return redirect('home')


def terms(request): 
    return render(request, 'accounts/terms.html')

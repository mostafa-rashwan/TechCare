from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from accounts import otp
from accounts.forms import PROFILE_FORMS, RegisterForm, edit_form_for, first_error
from accounts.models import PendingUser
from accounts.validations import password_rule

User = get_user_model()

CODE_SENT = 'If the details are right, a code is on its way to your email.'


class AuthThrottle(AnonRateThrottle):
    """Slows down guessing of passwords and codes from one address."""
    scope = 'auth'


def _error(message, status=400):
    return Response({'error': str(message)}, status=status)


def _tokens(user):
    refresh = RefreshToken.for_user(user)
    return {'access': str(refresh.access_token), 'refresh': str(refresh)}


@api_view(['POST'])
@throttle_classes([AuthThrottle])
def login(request):
    user = authenticate(
        username=request.data.get('username'), password=request.data.get('password'),
    )
    if user is None:
        return _error('Invalid credentials', 401)
    try:
        otp.send_code(otp.LOGIN, user)
    except otp.CodeError as error:
        return _error(error, 503)
    return Response({'message': 'OTP sent to your email'})


@api_view(['POST'])
@throttle_classes([AuthThrottle])
def Verify_OTP_login(request):
    user = User.objects.filter(username=request.data.get('username')).first()
    try:
        otp.check_code(otp.LOGIN, user.id if user else None, request.data.get('otp', ''))
    except otp.CodeError as error:
        return _error(error)
    return Response(_tokens(user))


@api_view(['POST'])
@throttle_classes([AuthThrottle])
def register(request):
    form = RegisterForm(request.data)
    if not form.is_valid():
        return _error(first_error(form))
    pending_user = form.save()
    try:
        otp.send_code(otp.SIGNUP, pending_user)
    except otp.CodeError as error:
        pending_user.delete()
        return _error(error, 503)
    return Response({'message': 'OTP sent to your email', 'pending_user_id': pending_user.id})


@api_view(['POST'])
@throttle_classes([AuthThrottle])
def verify_OTP_register(request, user_id):
    pending_user = PendingUser.objects.filter(id=user_id).first()
    try:
        otp.check_code(otp.SIGNUP, pending_user.id if pending_user else None, request.data.get('otp', ''))
    except otp.CodeError as error:
        return _error(error)
    user = pending_user.activate()
    if user is None:
        return _error('This username or email was taken while you were signing up.')
    return Response({**_tokens(user), 'message': 'Registration successful'})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def new_profile(request, role):
    if request.user.role != role:
        return _error('This is not the role of your account.', 403)
    if request.user.profile:
        return _error('Your profile already exists.')
    form = PROFILE_FORMS[role](request.data, request.FILES)
    if not form.is_valid():
        return _error(first_error(form))
    form.instance.user = request.user
    form.save()
    return Response({'message': f'{request.user.get_role_display()} profile created successfully'})


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def edit_profile(request, role):
    profile = request.user.profile
    if request.user.role != role or profile is None:
        return _error('Profile not found.', 404)

    form_class = edit_form_for(role)
    if request.method == 'POST':
        form = form_class(request.data, request.FILES, instance=profile)
        if not form.is_valid():
            return _error(first_error(form))
        form.save()
        return Response({'message': 'Profile updated successfully'})

    picture = profile.profile_pic
    data = {'name': request.user.get_full_name(), 'username': request.user.username}
    data |= {name: getattr(profile, name) for name in form_class._meta.fields if name != 'profile_pic'}
    data['profile_pic'] = picture.url if picture else None
    if role == 'doctor':
        data['specification'] = profile.get_specification_display()
    return Response(data)


@api_view(['POST'])
@throttle_classes([AuthThrottle])
def forget_password(request):
    user = User.objects.filter(email__iexact=request.data.get('email', '')).first()
    try:
        if user:
            otp.send_code(otp.RESET, user)
    except otp.CodeError as error:
        return _error(error, 503)
    return Response({'message': CODE_SENT})


@api_view(['POST'])
@throttle_classes([AuthThrottle])
def verify_OTP_forget_password(request):
    user = User.objects.filter(email__iexact=request.data.get('email', '')).first()
    try:
        otp.check_code(otp.RESET, user.id if user else None, request.data.get('otp', ''))
    except otp.CodeError as error:
        return _error(error)
    return Response({'message': 'OTP verified successfully', 'reset_token': otp.make_reset_token(user)})


@api_view(['POST'])
@throttle_classes([AuthThrottle])
def reset_password(request):
    user = otp.user_for_reset(request.data.get('email'), request.data.get('reset_token'))
    if user is None:
        return _error('Please ask for a new code and try again.')

    password = request.data.get('password', '')
    if password != request.data.get('confirm'):
        return _error('Passwords do not match')
    try:
        password_rule(password)
    except ValidationError as error:
        return _error(error.message)

    user.set_password(password)
    user.save()
    return Response({'message': 'Password reset successfully'})


@api_view(['POST'])
@throttle_classes([AuthThrottle])
def resend_otp(request):
    source = request.data.get('source')
    if source == 'login':
        purpose, owner = otp.LOGIN, User.objects.filter(username=request.data.get('username')).first()
    elif source == 'signup':
        purpose, owner = otp.SIGNUP, PendingUser.objects.filter(id=request.data.get('pending_user_id')).first()
    elif source == 'forget':
        purpose, owner = otp.RESET, User.objects.filter(email__iexact=request.data.get('email', '')).first()
    else:
        return _error('Invalid source')
    try:
        if owner:
            otp.resend_code(purpose, owner)
    except otp.CodeError as error:
        return _error(error, 503)
    return Response({'message': CODE_SENT})

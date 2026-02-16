from django.contrib.auth.backends import ModelBackend
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed


def may_sign_in(user):
    """Used by sessions and by JWT, so blocking someone ends both at once."""
    return user is not None and user.is_active and not user.is_Blocked


class BlockedUsersBackend(ModelBackend):
    def user_can_authenticate(self, user):
        return may_sign_in(user)


class ActiveUserJWTAuthentication(JWTAuthentication):
    """The library only checks is_active here, so a blocked user's token would keep working."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not may_sign_in(user):
            raise AuthenticationFailed('This account is blocked.')
        return user

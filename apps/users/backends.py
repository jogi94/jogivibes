from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q
from django.db.models import Q


class UsernameEmailOrPhoneBackend(ModelBackend):
    """Authenticate with username or email; retain phone login for existing users."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        identifier = username or kwargs.get("identifier")
        if not identifier or password is None:
            return None

        user_model = get_user_model()
        identifier = identifier.strip()
        matches = user_model._default_manager.filter(
            Q(username__iexact=identifier) | Q(email__iexact=identifier)
        )
        if not matches.exists():
            # Existing accounts used phone_number as USERNAME_FIELD. Keep those
            # credentials usable while staff move to username or email.
            matches = user_model._default_manager.filter(phone_number=identifier)

        user = matches.first() if matches.count() == 1 else None
        if user and user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

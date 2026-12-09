from django.db import models
from django.contrib.auth.base_user import BaseUserManager, AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower

from apps.leads.utils import normalize_phone_number

# Create your models here.

class CustomUserManager(BaseUserManager):

    def create_user(self, phone_number, password=None, **extra_fields):

        if not phone_number:
            raise ValueError("Phone number is required")
        phone_number = self.normalize_phone_number(phone_number)
        user = self.model(phone_number=phone_number, **extra_fields)

        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()

        user.save(using=self._db)
        return user

    def create_superuser(self, phone_number, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if not extra_fields["is_staff"]:
            raise ValueError("Superuser must have is_staff=True")

        if not extra_fields["is_superuser"]:
            raise ValueError("Superuser must have is_superuser=True")

        user = self.create_user(
            phone_number,
            password=password,
            **extra_fields,
        )

        return user

    @staticmethod
    def normalize_phone_number(phone_number):
        return normalize_phone_number(phone_number)

class CustomUser(AbstractBaseUser, PermissionsMixin):
    phone_number = models.CharField(max_length=15, unique=True)
    email = models.EmailField(blank=True, default="")
    phone_verified = models.BooleanField(default=False)
    first_name = models.CharField(max_length=150, null=True, blank=True)
    last_name = models.CharField(max_length=150, null=True, blank=True)
    username = models.CharField(max_length=150, unique=True, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)
    USERNAME_FIELD = "phone_number"
    REQUIRED_FIELDS = []
    objects = CustomUserManager()

    @classmethod
    def phone_number_in_use(cls, normalized_phone_number, exclude_pk=None):
        existing_numbers = cls.objects.all()
        if exclude_pk is not None:
            existing_numbers = existing_numbers.exclude(pk=exclude_pk)

        for existing_number in existing_numbers.values_list("phone_number", flat=True).iterator():
            try:
                existing_normalized = normalize_phone_number(existing_number)
            except ValidationError:
                # Leave malformed legacy rows intact; they cannot match a valid
                # number being registered.
                continue
            if existing_normalized == normalized_phone_number:
                return True
        return False

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "phone_number" not in update_fields:
            super().save(*args, **kwargs)
            return

        normalized_number = normalize_phone_number(self.phone_number)
        phone_changed = True
        if self.pk:
            existing_number = type(self).objects.filter(pk=self.pk).values_list("phone_number", flat=True).first()
            phone_changed = existing_number != normalized_number

        if phone_changed and type(self).phone_number_in_use(normalized_number, exclude_pk=self.pk):
            raise ValidationError({"phone_number": "An account with this phone number already exists."})

        self.phone_number = normalized_number
        super().save(*args, **kwargs)

    class Meta:
        db_table = "accounts_user"
        ordering = ["-created"]

        constraints = [
            models.CheckConstraint(
                condition=(
                    ~models.Q(first_name="")
                    | ~models.Q(last_name="")
                    | models.Q(username__isnull=False)
                ),
                name="user_has_name_or_username",
            ),
            models.UniqueConstraint(
                Lower("email"),
                condition=~models.Q(email=""),
                name="users_email_ci_unique",
            ),
            models.UniqueConstraint(
                Lower("username"),
                condition=~models.Q(username__isnull=True) & ~models.Q(username=""),
                name="users_username_ci_unique",
            ),
        ]

    def __str__(self):
        return (
            self.get_full_name()
            or self.username
            or self.phone_number
        )

    def get_full_name(self):
        return " ".join(part for part in [self.first_name, self.last_name] if part).strip()

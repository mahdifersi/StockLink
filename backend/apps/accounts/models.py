import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("email required")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("is_platform_admin", True)
        extra.setdefault("email_verified_at", timezone.now())
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    first_name = models.CharField(max_length=80, blank=True)
    last_name = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    preferred_language = models.CharField(max_length=2, default="fr", choices=[("fr", "fr"), ("ar", "ar")])
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    # Platform administrators are never created through public registration.
    is_platform_admin = models.BooleanField(default=False)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    # Second factor (TOTP) for platform administrators: secret set at enrolment, confirmed by a first valid code.
    totp_secret = models.CharField(max_length=64, blank=True)
    totp_confirmed_at = models.DateTimeField(null=True, blank=True)
    totp_last_step = models.BigIntegerField(null=True, blank=True)  # replay protection
    # Guided tours already finished or skipped, per profile ("RETAILER", "WHOLESALER", "PLATFORM").
    tutorials_seen = models.JSONField(default=list, blank=True)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip() or self.email

    def __str__(self):
        return self.email


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class OneTimeToken(models.Model):
    class Purpose(models.TextChoices):
        VERIFY_EMAIL = "VERIFY_EMAIL"
        RESET_PASSWORD = "RESET_PASSWORD"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tokens")
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def issue(cls, user, purpose, ttl_hours):
        raw = secrets.token_urlsafe(32)
        # Invalidate previous unused tokens of the same purpose.
        cls.objects.filter(user=user, purpose=purpose, used_at__isnull=True).update(used_at=timezone.now())
        cls.objects.create(
            user=user,
            purpose=purpose,
            token_hash=hash_token(raw),
            expires_at=timezone.now() + timedelta(hours=ttl_hours),
        )
        return raw

    @classmethod
    def consume(cls, raw, purpose):
        """Return the user for a valid token and mark it used, else None. Caller wraps in a transaction."""
        token = (
            cls.objects.select_for_update()
            .select_related("user")
            .filter(token_hash=hash_token(raw or ""), purpose=purpose)
            .first()
        )
        if not token or token.used_at or token.expires_at <= timezone.now():
            return None
        token.used_at = timezone.now()
        token.save(update_fields=["used_at"])
        return token.user


class LoginAttempt(models.Model):
    email = models.CharField(max_length=254, db_index=True)
    ip = models.CharField(max_length=64, blank=True)
    succeeded = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

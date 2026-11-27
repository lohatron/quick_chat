from django.db import models
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
from django.utils import timezone

class UserManager(BaseUserManager):
    use_in_migrations = True
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Email обязателен.')
        email = self.normalize_email(email).strip().lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user
    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        if extra_fields.get('is_staff') is not True or extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser должен иметь is_staff и is_superuser=True.')
        return self.create_user(email, password, **extra_fields)

class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True, db_index=True)
    display_name = models.CharField(max_length=80, blank=True)
    is_staff = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    date_joined = models.DateTimeField(default=timezone.now)
    objects = UserManager()
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []
    class Meta:
        ordering = ['-date_joined']
    def __str__(self):
        return self.email

class UserPreference(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='preference')
    theme = models.CharField(max_length=16, default='dark-orange', choices=[
        ('dark-orange', 'Тёмно-оранжевая'), ('light-orange', 'Светло-оранжевая'),
        ('midnight', 'Полночь'), ('graphite', 'Графит'), ('forest', 'Лес'),
        ('rose', 'Розовая'), ('ocean', 'Океан'), ('system', 'Системная')
    ])
    response_style = models.CharField(max_length=12, default='balanced', choices=[('concise','Краткий'),('balanced','Сбалансированный'),('detailed','Подробный')])
    preferred_language = models.CharField(max_length=12, default='auto')
    web_search = models.BooleanField(default=True)
    animations_enabled = models.BooleanField(default=True)
    glass_effects_enabled = models.BooleanField(default=True)
    compact_mode = models.BooleanField(default=False)
    show_timestamps = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

from django.db import models
from django.conf import settings
from django.utils import timezone
from django.core.validators import URLValidator

class Conversation(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='conversations')
    title = models.CharField(max_length=120, default='Новая беседа')
    archived = models.BooleanField(default=False)
    pinned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)
    class Meta:
        ordering = ['-pinned','-updated_at']
        indexes = [models.Index(fields=['owner','updated_at'], name='webapp_conv_owner_upd_idx')]
    def __str__(self): return self.title

class Message(models.Model):
    ROLE_CHOICES = [('user','Пользователь'),('assistant','Quick Chat'),('system','Система')]
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=12, choices=ROLE_CHOICES)
    content = models.TextField()
    attachments = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    class Meta:
        ordering = ['created_at','id']
        indexes = [models.Index(fields=['conversation','created_at'], name='webapp_msg_conv_created_idx')]
    def __str__(self): return f'{self.role}: {self.content[:48]}'

class AdvertiserRequest(models.Model):
    STATUS = [('new','Новая'),('review','На рассмотрении'),('approved','Одобрена'),('rejected','Отклонена')]
    company = models.CharField(max_length=120)
    contact_name = models.CharField(max_length=80)
    email = models.EmailField()
    website = models.URLField(blank=True)
    budget = models.CharField(max_length=40, blank=True)
    format = models.CharField(max_length=30, choices=[('banner','Баннер'),('sponsor','Спонсорский блок'),('other','Другое')], default='sponsor')
    message = models.TextField(max_length=2000)
    status = models.CharField(max_length=12, choices=STATUS, default='new')
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self): return f'{self.company} — {self.email}'

class AdCampaign(models.Model):
    title = models.CharField(max_length=100)
    body = models.CharField(max_length=240)
    destination_url = models.URLField(validators=[URLValidator(schemes=['https'])])
    image_url = models.URLField(blank=True, validators=[URLValidator(schemes=['https'])])
    placement = models.CharField(max_length=20, choices=[('dashboard','Главная'),('chat','Беседа'),('both','Везде')], default='dashboard')
    active = models.BooleanField(default=False)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    def is_live(self):
        now = timezone.now()
        return self.active and (not self.starts_at or self.starts_at <= now) and (not self.ends_at or self.ends_at >= now)
    def __str__(self): return self.title

class SecurityEvent(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    event = models.CharField(max_length=60)
    ip_hash = models.CharField(max_length=64, blank=True)
    detail = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ['-created_at']

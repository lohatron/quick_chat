from django.contrib import admin
from .models import Conversation, Message, AdvertiserRequest, AdCampaign, SecurityEvent
class MessageInline(admin.TabularInline):
    model = Message; extra = 0; readonly_fields = ('role','content','created_at'); can_delete = False
@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ('title','owner','archived','pinned','updated_at'); search_fields = ('title','owner__email'); list_filter = ('archived','pinned'); inlines = [MessageInline]
@admin.register(AdvertiserRequest)
class AdvertiserRequestAdmin(admin.ModelAdmin):
    list_display = ('company','email','format','status','created_at'); list_filter = ('status','format'); search_fields = ('company','email','contact_name')
@admin.register(AdCampaign)
class AdCampaignAdmin(admin.ModelAdmin):
    list_display = ('title','placement','active','starts_at','ends_at'); list_filter = ('active','placement')
@admin.register(SecurityEvent)
class SecurityEventAdmin(admin.ModelAdmin):
    list_display = ('event','user','created_at'); list_filter = ('event','created_at'); readonly_fields = ('user','event','ip_hash','detail','created_at')
admin.site.register(Message)

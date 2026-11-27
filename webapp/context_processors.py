from django.conf import settings
from .models import AdCampaign, Conversation
from accounts.models import UserPreference


def site_context(request):
    ads = []
    theme = 'dark-orange'
    appearance = {'animations': True, 'glass': True, 'compact': False, 'timestamps': True}
    recent_conversations = []
    if request.user.is_authenticated:
        preference, _ = UserPreference.objects.get_or_create(user=request.user)
        theme = preference.theme
        appearance = {
            'animations': preference.animations_enabled,
            'glass': preference.glass_effects_enabled,
            'compact': preference.compact_mode,
            'timestamps': preference.show_timestamps,
        }
        recent_conversations = list(
            Conversation.objects.filter(owner=request.user, archived=False)
            .only('id', 'title', 'pinned', 'updated_at')[:12]
        )
        if settings.ADS_ENABLED:
            place = 'chat' if request.path.startswith('/c/') else 'dashboard'
            ads = [
                a for a in AdCampaign.objects.filter(active=True)
                .filter(placement__in=[place, 'both']).order_by('-created_at')[:2]
                if a.is_live()
            ]
    return {
        'site_name': 'Quick Chat',
        'ads_enabled': settings.ADS_ENABLED,
        'active_ads': ads,
        'max_conversations': settings.MAX_CONVERSATIONS,
        'user_theme': theme,
        'user_animations': appearance['animations'],
        'user_glass': appearance['glass'],
        'user_compact': appearance['compact'],
        'user_timestamps': appearance['timestamps'],
        'recent_conversations': recent_conversations,
        'is_chat_page': request.path.startswith('/c/'),
        'oauth_google_ready': bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET),
        'oauth_github_ready': bool(settings.GITHUB_CLIENT_ID and settings.GITHUB_CLIENT_SECRET),
    }

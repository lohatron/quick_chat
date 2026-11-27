from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from accounts.models import User
from .models import Conversation


class ConversationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('person@example.com', 'SafePassphrase!482')
        self.client.force_login(self.user)

    def test_create_conversation(self):
        response = self.client.post(reverse('conversation_create'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Conversation.objects.filter(owner=self.user).count(), 1)

    def test_conversation_is_private(self):
        other = User.objects.create_user('other@example.com', 'SafePassphrase!482')
        convo = Conversation.objects.create(owner=other)
        response = self.client.get(reverse('conversation', args=[convo.pk]))
        self.assertEqual(response.status_code, 404)

    def test_first_dashboard_visit_creates_and_opens_first_chat(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(Conversation.objects.filter(owner=self.user).count(), 1)
        convo = Conversation.objects.get(owner=self.user)
        self.assertRedirects(response, reverse('conversation', args=[convo.pk]))

    def test_continue_chat_opens_latest_active_conversation(self):
        older = Conversation.objects.create(owner=self.user, title='Старая беседа')
        newer = Conversation.objects.create(owner=self.user, title='Последняя беседа')
        Conversation.objects.filter(pk=older.pk).update(updated_at=timezone.now() - timedelta(days=1))
        Conversation.objects.filter(pk=newer.pk).update(updated_at=timezone.now())
        response = self.client.get(reverse('continue_chat'))
        self.assertRedirects(response, reverse('conversation', args=[newer.pk]))

    def test_continue_chat_creates_conversation_for_new_account(self):
        response = self.client.get(reverse('continue_chat'))
        convo = Conversation.objects.get(owner=self.user)
        self.assertRedirects(response, reverse('conversation', args=[convo.pk]))

    def test_ajax_empty_chat_message_returns_json_error(self):
        convo = Conversation.objects.create(owner=self.user)
        response = self.client.post(
            reverse('conversation', args=[convo.pk]),
            {'action': 'send', 'message': ''},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['ok'], False)
        self.assertIn('Введите сообщение', response.json()['error'])


class PreferenceSettingsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('settings@example.com', 'SafePassphrase!482')
        self.client.force_login(self.user)

    def test_settings_page_shows_multiple_themes_and_sections(self):
        response = self.client.get(reverse('settings'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'dark-orange')
        self.assertContains(response, 'midnight')
        self.assertContains(response, 'forest')
        self.assertContains(response, 'Поведение интерфейса')

    def test_theme_and_appearance_preferences_are_saved(self):
        response = self.client.post(reverse('settings'), {
            'theme': 'forest', 'response_style': 'detailed', 'preferred_language': 'ru',
            'web_search': 'on', 'animations_enabled': 'on', 'glass_effects_enabled': 'on',
            'compact_mode': 'on', 'show_timestamps': 'on',
        })
        self.assertEqual(response.status_code, 302)
        from accounts.models import UserPreference
        preference = UserPreference.objects.get(user=self.user)
        self.assertEqual(preference.theme, 'forest')
        self.assertEqual(preference.response_style, 'detailed')
        self.assertTrue(preference.compact_mode)

    def test_appearance_switches_can_be_disabled(self):
        response = self.client.post(reverse('settings'), {
            'theme': 'dark-orange', 'response_style': 'balanced', 'preferred_language': 'auto',
        })
        self.assertEqual(response.status_code, 302)
        from accounts.models import UserPreference
        preference = UserPreference.objects.get(user=self.user)
        self.assertFalse(preference.animations_enabled)
        self.assertFalse(preference.glass_effects_enabled)
        self.assertFalse(preference.compact_mode)
        self.assertFalse(preference.show_timestamps)

from django.test import TestCase
from django.urls import reverse

from .models import User


class AccountTests(TestCase):
    def test_login_page_renders_social_login_options(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Войти в Quick Chat')

    def test_local_registration_is_disabled(self):
        response = self.client.get(reverse('register'))
        self.assertRedirects(response, reverse('login'))
        self.assertEqual(User.objects.count(), 0)

    def test_social_only_configuration_uses_no_email_verification(self):
        from django.conf import settings
        self.assertTrue(settings.SOCIALACCOUNT_ONLY)
        self.assertTrue(settings.SOCIALACCOUNT_AUTO_SIGNUP)
        self.assertEqual(settings.ACCOUNT_EMAIL_VERIFICATION, 'none')

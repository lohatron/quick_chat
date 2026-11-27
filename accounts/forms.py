from django import forms
from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError
from .models import User, UserPreference

class RegisterForm(forms.Form):
    display_name = forms.CharField(max_length=80, required=False, label='Имя')
    email = forms.EmailField(max_length=254, label='Email')
    password1 = forms.CharField(label='Пароль', widget=forms.PasswordInput(attrs={'autocomplete':'new-password'}))
    password2 = forms.CharField(label='Повторите пароль', widget=forms.PasswordInput(attrs={'autocomplete':'new-password'}))
    def clean_email(self):
        value = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise ValidationError('Аккаунт с таким email уже существует.')
        return value
    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get('password1'), cleaned.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'Пароли не совпадают.')
        if p1:
            try: password_validation.validate_password(p1)
            except ValidationError as exc: self.add_error('password1', exc)
        return cleaned

class PreferenceForm(forms.ModelForm):
    preferred_language = forms.ChoiceField(
        label='Язык ответов',
        choices=[('auto', 'Автоматически'), ('ru', 'Русский'), ('en', 'English'), ('uz', "O‘zbekcha")],
        widget=forms.Select(attrs={'class': 'select select-bordered qc-select'})
    )

    class Meta:
        model = UserPreference
        fields = [
            'theme', 'response_style', 'preferred_language', 'web_search',
            'animations_enabled', 'glass_effects_enabled', 'compact_mode', 'show_timestamps',
        ]
        widgets = {
            'response_style': forms.Select(attrs={'class': 'select select-bordered qc-select'}),
            'web_search': forms.CheckboxInput(attrs={'class': 'toggle toggle-primary qc-setting-toggle'}),
            'animations_enabled': forms.CheckboxInput(attrs={'class': 'toggle toggle-primary qc-setting-toggle'}),
            'glass_effects_enabled': forms.CheckboxInput(attrs={'class': 'toggle toggle-primary qc-setting-toggle'}),
            'compact_mode': forms.CheckboxInput(attrs={'class': 'toggle toggle-primary qc-setting-toggle'}),
            'show_timestamps': forms.CheckboxInput(attrs={'class': 'toggle toggle-primary qc-setting-toggle'}),
        }

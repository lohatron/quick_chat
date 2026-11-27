from django.db import migrations, models

def normalise_old_themes(apps, schema_editor):
    Preference = apps.get_model("accounts", "UserPreference")
    Preference.objects.filter(theme="dark").update(theme="dark-orange")
    Preference.objects.filter(theme="light").update(theme="light-orange")

def restore_old_themes(apps, schema_editor):
    Preference = apps.get_model("accounts", "UserPreference")
    Preference.objects.filter(theme="dark-orange").update(theme="dark")
    Preference.objects.filter(theme="light-orange").update(theme="light")

class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]
    operations = [
        migrations.AlterField(
            model_name="userpreference", name="theme",
            field=models.CharField(default="dark-orange", max_length=16, choices=[
                ("dark-orange", "Тёмно-оранжевая"), ("light-orange", "Светло-оранжевая"),
                ("midnight", "Полночь"), ("graphite", "Графит"), ("forest", "Лес"),
                ("rose", "Розовая"), ("ocean", "Океан"), ("system", "Системная"),
            ]),
        ),
        migrations.AddField(model_name="userpreference", name="animations_enabled", field=models.BooleanField(default=True)),
        migrations.AddField(model_name="userpreference", name="glass_effects_enabled", field=models.BooleanField(default=True)),
        migrations.AddField(model_name="userpreference", name="compact_mode", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="userpreference", name="show_timestamps", field=models.BooleanField(default=True)),
        migrations.RunPython(normalise_old_themes, restore_old_themes),
    ]

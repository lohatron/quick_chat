from django.contrib import admin
from .models import User, UserPreference
@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    ordering = ('email',)
    list_display = ('email','display_name','is_staff','is_active','date_joined')
    search_fields = ('email','display_name')
    list_filter = ('is_staff','is_active','is_superuser')
    readonly_fields = ('date_joined','last_login')
    exclude = ('password',)
    fieldsets = ((None, {'fields':('email','display_name')}),('Права',{'fields':('is_active','is_staff','is_superuser','groups','user_permissions')}),('Даты',{'fields':('last_login','date_joined')}))
    filter_horizontal = ('groups','user_permissions')
    def save_model(self, request, obj, form, change):
        if not change and not obj.password:
            obj.set_unusable_password()
        super().save_model(request,obj,form,change)
admin.site.register(UserPreference)

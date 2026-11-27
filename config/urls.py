from django.contrib import admin
from django.urls import path, include
from webapp import views as account_views
urlpatterns = [
    path('admin/',admin.site.urls),
    path('accounts/register/',account_views.register_view,name='register'),
    path('accounts/login/',account_views.login_view,name='login'),
    path('accounts/logout/',account_views.logout_view,name='logout'),
    path('accounts/', include('allauth.urls')),
    path('',include('webapp.urls')),
]

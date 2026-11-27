from django.urls import path
from . import views
urlpatterns = [
    path('',views.home,name='home'),
    path('app/',views.dashboard,name='dashboard'),
    path('app/continue/',views.continue_chat,name='continue_chat'),
    path('app/new/',views.conversation_create,name='conversation_create'),
    path('c/<int:pk>/',views.conversation_view,name='conversation'),
    path('c/<int:pk>/export/',views.export_conversation,name='export_conversation'),
    path('files/',views.files_view,name='files'),
    path('files/upload/',views.file_upload_view,name='file_upload'),
    path('files/delete/',views.file_delete_view,name='file_delete'),
    path('files/download/<path:path>/',views.file_download_view,name='file_download'),
    path('settings/',views.settings_view,name='settings'),
    path('advertisers/',views.advertisers_view,name='advertisers'),
]

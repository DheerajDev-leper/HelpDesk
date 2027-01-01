from django.urls import path
from . import views


urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("tickets/", views.ticket_list, name="ticket_list"),
    path("tickets/new/", views.ticket_edit, name="ticket_create"),
    path("tickets/<int:pk>/", views.ticket_detail, name="ticket_detail"),
    path("tickets/<int:pk>/edit/", views.ticket_edit, name="ticket_edit"),
    path("tickets/<int:pk>/manage/", views.ticket_manage, name="ticket_manage"),
    path("tickets/<int:pk>/toggle/", views.ticket_toggle, name="ticket_toggle"),
    path("tickets/<int:pk>/auto-assign/", views.ticket_auto_assign, name="ticket_auto_assign"),
    path("attachments/<int:pk>/download/", views.attachment_download, name="attachment_download"),
]

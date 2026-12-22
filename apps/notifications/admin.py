from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ["date_creation", "destinataire", "titre", "lu"]
    list_filter = ["lu"]
    search_fields = ["titre", "destinataire__email"]

from django.contrib import admin

from .models import Message, Room


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_private", "created_at")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name", "slug", "topic")


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("room", "author_name", "created_at")
    list_filter = ("room",)
    search_fields = ("author_name", "content")
    date_hierarchy = "created_at"

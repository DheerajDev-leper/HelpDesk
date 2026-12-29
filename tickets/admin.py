from django.contrib import admin
from .models import Comment, Ticket


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 0


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "status", "priority", "created_by", "assigned_to")
    list_filter = ("status", "priority")
    search_fields = ("title", "description")
    inlines = [CommentInline]

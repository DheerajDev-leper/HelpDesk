from django.contrib import admin
from .models import Comment, Department, Ticket


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 0


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "status", "priority", "department", "created_by", "assigned_to")
    list_filter = ("status", "priority", "department")
    search_fields = ("title", "description")
    inlines = [CommentInline]


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name",)
    filter_horizontal = ("staff_members",)

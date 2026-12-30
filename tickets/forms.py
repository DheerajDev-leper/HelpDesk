from django import forms
from django.contrib.auth import get_user_model
from .models import Comment, Ticket


class TicketForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = ("title", "description", "priority")


class ManageForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = ("status", "priority", "assigned_to")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = get_user_model().objects.filter(is_staff=True, is_active=True)

class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("body",)
        labels = {"body": "Add a reply"}
        widgets = {"body": forms.Textarea(attrs={"rows": 3})}


class StaffCommentForm(CommentForm):
    class Meta(CommentForm.Meta):
        fields = ("body", "is_internal")
        labels = {
            "body": "Add reply or internal note",
            "is_internal": "Private staff-only note",
        }

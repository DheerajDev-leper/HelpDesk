from django import forms
from django.contrib.auth import get_user_model
from .models import Comment, Department, Ticket

MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024
MAX_ATTACHMENTS = 5
ALLOWED_EXTENSIONS = {
    "jpg", "jpeg", "png", "gif", "webp",
    "pdf", "txt", "csv", "doc", "docx", "xls", "xlsx",
}


class MultipleFileInput(forms.FileInput):
    allow_multiple_selected = True

    def value_from_datadict(self, data, files, name):
        if hasattr(files, "getlist"):
            return files.getlist(name)
        return files.get(name)


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        if isinstance(data, (list, tuple)):
            return [forms.FileField.clean(self, item, initial) for item in data]
        return [forms.FileField.clean(self, data, initial)]


def validate_attachment_files(files):
    if len(files) > MAX_ATTACHMENTS:
        raise forms.ValidationError("You can attach up to 5 files.")
    for uploaded in files:
        extension = uploaded.name.rsplit(".", 1)[-1].lower() if "." in uploaded.name else ""
        if extension not in ALLOWED_EXTENSIONS:
            raise forms.ValidationError(
                f'"{uploaded.name}" has an unsupported file type.'
            )
        if uploaded.size > MAX_ATTACHMENT_SIZE:
            raise forms.ValidationError(
                f'"{uploaded.name}" is larger than 10 MB.'
            )


class TicketForm(forms.ModelForm):
    files = MultipleFileField(
        required=False,
        label="Attach files",
        help_text="Images or documents, up to 10 MB each (maximum 5 files).",
        widget=MultipleFileInput(attrs={"multiple": True}),
    )

    class Meta:
        model = Ticket
        fields = ("title", "description", "priority", "department", "files")

    def clean_files(self):
        files = self.files.getlist("files") if hasattr(self, "files") else []
        validate_attachment_files(files)
        return files


class ManageForm(forms.ModelForm):
    reassignment_reason = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Required when changing the assigned agent.",
    )

    class Meta:
        model = Ticket
        fields = ("status", "priority", "department", "assigned_to", "reassignment_reason")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = get_user_model().objects.filter(is_staff=True, is_active=True)
        self.fields["department"].queryset = Department.objects.all()

    def clean(self):
        cleaned = super().clean()
        old_agent = self.instance.assigned_to
        new_agent = cleaned.get("assigned_to")
        reason = cleaned.get("reassignment_reason", "").strip()
        if old_agent and new_agent and old_agent.pk != getattr(new_agent, "pk", None) and not reason:
            self.add_error("reassignment_reason", "A reason is required when reassigning a ticket.")
        return cleaned

class CommentForm(forms.ModelForm):
    files = MultipleFileField(
        required=False,
        label="Attach files",
        help_text="Images or documents, up to 10 MB each (maximum 5 files).",
        widget=MultipleFileInput(attrs={"multiple": True}),
    )

    class Meta:
        model = Comment
        fields = ("body", "files")
        labels = {"body": "Add a reply"}
        widgets = {"body": forms.Textarea(attrs={"rows": 3})}

    def clean_files(self):
        files = self.files.getlist("files") if hasattr(self, "files") else []
        validate_attachment_files(files)
        return files


class StaffCommentForm(CommentForm):
    class Meta(CommentForm.Meta):
        fields = ("body", "is_internal", "files")
        labels = {
            "body": "Add reply or internal note",
            "is_internal": "Private staff-only note",
        }

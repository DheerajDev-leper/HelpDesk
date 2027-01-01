from django import forms
from django.contrib.auth import get_user_model
from .models import Comment, Ticket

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
        fields = ("title", "description", "priority", "files")

    def clean_files(self):
        files = self.files.getlist("files") if hasattr(self, "files") else []
        validate_attachment_files(files)
        return files


class ManageForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = ("status", "priority", "assigned_to")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = get_user_model().objects.filter(is_staff=True, is_active=True)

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

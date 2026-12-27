"""Forms for invite-only signup and manual group article submission."""
import secrets

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone

from desk.models import GroupNote
from desk.upsc_tags import ALLOWED_GS_TAGS

User = get_user_model()


class InviteSignupForm(UserCreationForm):
    """Signup form gated by GROUP_INVITE_CODE."""

    invite_code = forms.CharField(
        max_length=128,
        required=True,
        label="Group Invite Code",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "placeholder": "Enter study group invite code"}
        ),
    )
    first_name = forms.CharField(
        max_length=150,
        required=False,
        label="Display Name",
        widget=forms.TextInput(attrs={"autocomplete": "given-name", "placeholder": "e.g. Aarav"}),
    )
    email = forms.EmailField(
        required=False,
        label="Email (optional)",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@example.com"}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "email")

    def clean_invite_code(self) -> str:
        expected = settings.GROUP_INVITE_CODE
        submitted = (self.cleaned_data.get("invite_code") or "").strip()
        if not expected:
            raise forms.ValidationError(
                "Invite registration is currently disabled. Contact your study group admin."
            )
        if not secrets.compare_digest(submitted, expected):
            raise forms.ValidationError("Invalid invite code. Check with your study group admin.")
        return submitted


class ManualArticleForm(forms.Form):
    """Form for sharing a manual article, video, or PDF link with the group."""

    url = forms.URLField(
        max_length=1000,
        label="Article / Video / PDF URL",
        widget=forms.URLInput(
            attrs={"placeholder": "https://prsindia.org/...", "required": True}
        ),
    )
    title = forms.CharField(
        max_length=500,
        label="Headline / Title",
        widget=forms.TextInput(
            attrs={"placeholder": "Brief descriptive title for revision", "required": True}
        ),
    )
    manual_source_name = forms.CharField(
        max_length=150,
        required=False,
        label="Source Label",
        widget=forms.TextInput(
            attrs={"placeholder": "e.g. PRS India, Sansad TV, Down To Earth, Yojana"}
        ),
    )
    digest_date = forms.DateField(
        required=False,
        label="Digest Date (IST)",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    summary = forms.CharField(
        required=False,
        label="Key Summary / Context (optional)",
        widget=forms.Textarea(
            attrs={"rows": 3, "placeholder": "Short 2-3 line takeaway for the group..."}
        ),
    )
    gs_tags = forms.MultipleChoiceField(
        required=False,
        choices=[(tag, tag) for tag in ALLOWED_GS_TAGS],
        widget=forms.CheckboxSelectMultiple,
        label="GS / Subject Tags (auto-tagged if left blank)",
    )
    note_type = forms.ChoiceField(
        required=False,
        choices=GroupNote.NoteType.choices,
        initial=GroupNote.NoteType.PRELIMS,
        label="Initial Group Note Type",
    )
    note_body = forms.CharField(
        required=False,
        label="Initial Group Note (optional)",
        widget=forms.Textarea(
            attrs={"rows": 3, "placeholder": "Add a Prelims fact, Mains angle, or Doubt..."}
        ),
    )

    def clean_digest_date(self):
        return self.cleaned_data.get("digest_date") or timezone.localdate()

from django import forms
from django.contrib.admin.widgets import FilteredSelectMultiple
from django.forms.models import BaseInlineFormSet
from django.utils.translation import gettext_lazy as _

from .models import Passwall2Node, Passwall2Profile, Passwall2SocksService
from .safety import evaluate_management_mode_transition


class Passwall2ProfileAdminForm(forms.ModelForm):
    confirm_live_takeover = forms.BooleanField(
        required=False,
        label="Confirm live takeover",
        help_text=(
            "Required when switching to live mode. Review the imported-vs-rendered diff on "
            "the full profile page before allowing OpenWISP to replace /etc/config/passwall2."
        ),
    )
    acknowledge_latest_import_conflicts = forms.BooleanField(
        required=False,
        label="Acknowledge latest import conflicts",
        help_text=(
            "Admin-only acknowledgement for the latest stored unresolved import conflicts. "
            "Provide a reason to allow staged/live review to proceed on this snapshot."
        ),
    )
    latest_import_conflict_acknowledgement_reason = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        label="Conflict acknowledgement reason",
        help_text=(
            "Required when acknowledging the latest stored import conflicts. "
            "Explain why the remaining ambiguity is acceptable for the current narrow workflow."
        ),
    )

    class Meta:
        model = Passwall2Profile
        fields = "__all__"

    def __init__(self, *args, request_user=None, **kwargs):
        self.request_user = request_user
        super().__init__(*args, **kwargs)
        self.fields.pop("raw_sections", None)
        self.original_management_mode = self.instance.management_mode
        self.instance._original_management_mode = self.original_management_mode
        self.instance._allow_acknowledged_import_conflicts = (
            self.instance.has_acknowledged_import_conflicts
        )
        self.pending_import_conflict_acknowledgement = None
        if self.instance.pk:
            queryset = self.instance.nodes.order_by("sort_order", "name")
        else:
            queryset = Passwall2Node.objects.none()
        self.fields["main_node"].queryset = queryset

    def clean(self):
        cleaned_data = super().clean()
        management_mode = cleaned_data.get("management_mode")
        confirm_live_takeover = cleaned_data.get("confirm_live_takeover")
        acknowledge_conflicts = cleaned_data.get("acknowledge_latest_import_conflicts")
        acknowledgement_reason = (
            cleaned_data.get("latest_import_conflict_acknowledgement_reason") or ""
        ).strip()
        has_pending_acknowledgement = False
        if acknowledge_conflicts:
            snapshot = self.instance.latest_import_snapshot
            if snapshot is None or not snapshot.stores_unresolved_conflicts:
                self.add_error(
                    "acknowledge_latest_import_conflicts",
                    "No latest unresolved import conflicts are available to acknowledge.",
                )
            elif (
                snapshot.conflict_resolution_state
                == snapshot.CONFLICT_STATE_ACKNOWLEDGED
            ):
                self.add_error(
                    "acknowledge_latest_import_conflicts",
                    "The latest unresolved import conflicts are already acknowledged.",
                )
            else:
                if not self.request_user or not getattr(self.request_user, "pk", None):
                    self.add_error(
                        "acknowledge_latest_import_conflicts",
                        "A logged-in admin user is required to acknowledge the latest import conflicts.",
                    )
                elif not getattr(self.request_user, "is_staff", False):
                    self.add_error(
                        "acknowledge_latest_import_conflicts",
                        "A staff admin user is required to acknowledge the latest import conflicts.",
                    )
                if not acknowledgement_reason:
                    self.add_error(
                        "latest_import_conflict_acknowledgement_reason",
                        "Provide a reason before acknowledging the latest import conflicts.",
                    )
                if (
                    "acknowledge_latest_import_conflicts" not in self.errors
                    and "latest_import_conflict_acknowledgement_reason"
                    not in self.errors
                ):
                    has_pending_acknowledgement = True
                    self.pending_import_conflict_acknowledgement = {
                        "snapshot_id": snapshot.pk,
                        "reason": acknowledgement_reason,
                        "actor": self.request_user,
                    }
        raw_sections_field_name = self.add_prefix("raw_sections")
        if "raw_sections" in self.fields and raw_sections_field_name in self.data:
            raw_sections = cleaned_data.get("raw_sections") or []
        else:
            raw_sections = self.instance.raw_sections
        transition = evaluate_management_mode_transition(
            requested_management_mode=management_mode,
            raw_sections=raw_sections or [],
            original_management_mode=self.original_management_mode,
            has_unresolved_import_conflicts=(
                self.instance.has_blocking_import_conflicts
                and not has_pending_acknowledgement
            ),
            allow_acknowledged_import_conflicts=(
                self.instance.has_acknowledged_import_conflicts
                or has_pending_acknowledgement
            ),
        )
        self.instance._allow_acknowledged_import_conflicts = (
            self.instance.has_acknowledged_import_conflicts
            or has_pending_acknowledgement
        )
        self.instance._confirm_live_takeover = bool(confirm_live_takeover)
        for error in transition["blocked_errors"]:
            self.add_error(error["field"], error["message"])
        if transition["blocked_errors"]:
            return cleaned_data
        if not confirm_live_takeover:
            for action in transition.get("operator_actions", []):
                self.add_error(action["field"], action["message"])
        return cleaned_data


class Passwall2ImportForm(forms.Form):
    uci_config = forms.CharField(
        label="/etc/config/passwall2",
        widget=forms.Textarea(attrs={"rows": 28, "cols": 120}),
        help_text=(
            "Paste the current router Passwall2 config here. "
            "The profile will reconcile supported sections without silent destructive replacement, "
            "preserve unsupported sections, store an append-only import snapshot, "
            "and switch back to draft mode."
        ),
    )


class Passwall2FullConfigForm(forms.Form):
    uci_config = forms.CharField(
        label="Full /etc/config/passwall2",
        widget=forms.Textarea(attrs={"rows": 36, "cols": 120}),
        help_text=(
            "This editor exposes the full unredacted Passwall2 draft, including "
            "unsupported sections and secret-bearing values. Saving re-imports the "
            "entire UCI text back into the current device draft without bypassing the "
            "existing staged/live safety workflow."
        ),
    )


class Passwall2BaselineMaterializationForm(forms.Form):
    target_profiles = forms.ModelMultipleChoiceField(
        queryset=Passwall2Profile.objects.none(),
        label=_("Target profiles"),
        widget=FilteredSelectMultiple(_("Target profiles"), is_stacked=False),
        help_text=_(
            "Explicit-list only. The current narrow baseline slice materializes into "
            "device drafts only and records blocked results without writes."
        ),
    )

    def __init__(self, *args, baseline_revision=None, **kwargs):
        self.baseline_revision = baseline_revision
        super().__init__(*args, **kwargs)
        self.fields[
            "target_profiles"
        ].queryset = Passwall2Profile.objects.select_related(
            "device",
            "device__organization",
        ).order_by(
            "device__name", "pk"
        )


class Passwall2SocksServiceAdminForm(forms.ModelForm):
    class Meta:
        model = Passwall2SocksService
        fields = "__all__"

    def __init__(self, *args, profile=None, **kwargs):
        self.profile = profile
        super().__init__(*args, **kwargs)
        self.fields["node"].queryset = self._get_node_queryset()

    def _get_node_queryset(self):
        profile = self.profile or self._resolve_profile()
        if profile is None:
            return Passwall2Node.objects.none()
        return profile.nodes.order_by("sort_order", "name")

    def _resolve_profile(self):
        if self.instance.profile_id:
            return self.instance.profile
        profile_value = self.data.get(self.add_prefix("profile")) or self.data.get(
            "profile"
        )
        if not profile_value:
            profile_value = self.initial.get("profile")
        if isinstance(profile_value, Passwall2Profile):
            return profile_value
        if not profile_value:
            return None
        try:
            return Passwall2Profile.objects.get(pk=profile_value)
        except (Passwall2Profile.DoesNotExist, TypeError, ValueError):
            return None


class Passwall2SocksServiceInlineFormSet(BaseInlineFormSet):
    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)
        kwargs["profile"] = self.instance if self.instance.pk else None
        return kwargs

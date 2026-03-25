from django.contrib import admin
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import escape, format_html
from django.utils.translation import gettext_lazy as _

from openwisp_controller.config.admin import DeviceAdmin

from .forms import (
    Passwall2ImportForm,
    Passwall2ProfileAdminForm,
    Passwall2SocksServiceAdminForm,
    Passwall2SocksServiceInlineFormSet,
)
from .models import (
    Passwall2ImportSnapshot,
    Passwall2Node,
    Passwall2Profile,
    Passwall2SocksService,
    Passwall2Subscription,
)
from .services import import_passwall2_uci
from .utils import redact_uci_text


LATEST_IMPORT_CONFLICTS_CHANGED_ON_SAVE_CODE = "latest-import-conflicts-changed-on-save"
LATEST_IMPORT_CONFLICTS_NO_LONGER_BLOCKING_ON_SAVE_CODE = (
    "latest-import-conflicts-no-longer-blocking-on-save"
)
LATEST_IMPORT_CONFLICTS_PERMISSION_DENIED_ON_SAVE_CODE = (
    "latest-import-conflicts-permission-denied-on-save"
)


class Passwall2NodeInline(admin.StackedInline):
    model = Passwall2Node
    extra = 0
    fields = (
        "enabled",
        "sort_order",
        "name",
        "remarks",
        "client_type",
        "protocol",
        "address",
        "port",
        "group",
        "extra_options",
    )


class Passwall2SubscriptionInline(admin.StackedInline):
    model = Passwall2Subscription
    extra = 0
    fields = (
        "enabled",
        "sort_order",
        "name",
        "url",
        "allow_insecure",
        "access_mode",
        "user_agent",
        "auto_update",
        "week_update",
        "time_update",
        "interval_update",
        "filter_mode",
        "filter_keep_list",
        "filter_discard_list",
        "extra_options",
    )


class Passwall2SocksServiceInline(admin.StackedInline):
    model = Passwall2SocksService
    form = Passwall2SocksServiceAdminForm
    formset = Passwall2SocksServiceInlineFormSet
    extra = 0
    fields = (
        "enabled",
        "sort_order",
        "name",
        "node",
        "port",
        "extra_options",
    )


class Passwall2ProfileInline(admin.StackedInline):
    model = Passwall2Profile
    form = Passwall2ProfileAdminForm
    extra = 0
    max_num = 1
    show_change_link = True
    fields = (
        "management_mode",
        "confirm_live_takeover",
        "enabled",
        "main_node",
        "localhost_proxy",
        "client_proxy",
        "profile_link",
    )
    readonly_fields = ("profile_link",)

    def get_extra(self, request, obj=None, **kwargs):
        if obj and hasattr(obj, "passwall2_profile"):
            return 0
        return 1

    def profile_link(self, obj):
        if not obj or not obj.pk:
            return _("Save the device first, then open the profile to edit nodes.")
        return format_html(
            '<a href="{}">{}</a>', obj.get_admin_url(), _("Open profile")
        )

    profile_link.short_description = _("Profile")


@admin.register(Passwall2Profile)
class Passwall2ProfileAdmin(admin.ModelAdmin):
    form = Passwall2ProfileAdminForm
    list_display = (
        "device",
        "management_mode",
        "enabled",
        "main_node",
        "modified",
    )
    list_filter = (
        "management_mode",
        "enabled",
        "remote_dns_protocol",
    )
    search_fields = ("device__name", "device__mac_address", "notes")
    list_select_related = ("device", "device__organization", "main_node")
    fields = (
        "device",
        "management_mode",
        "confirm_live_takeover",
        "acknowledge_latest_import_conflicts",
        "latest_import_conflict_acknowledgement_reason",
        "enabled",
        "main_node",
        "localhost_proxy",
        "client_proxy",
        "socks_enabled",
        "acl_enable",
        "direct_dns_protocol",
        "direct_dns_query_strategy",
        "remote_dns_protocol",
        "remote_dns",
        "remote_dns_query_strategy",
        "dns_hosts",
        "loglevel",
        "auto_detection_time",
        "show_node_info",
        "packet_steering",
        "accept_icmp",
        "notes",
        "publish_target",
        "import_link",
        "imported_config_status",
        "import_conflict_status",
        "import_conflict_resolution_state",
        "import_conflict_items",
        "imported_config_notices",
        "takeover_diff",
        "config_preview",
        "created",
        "modified",
    )
    readonly_fields = (
        "publish_target",
        "import_link",
        "imported_config_status",
        "import_conflict_status",
        "import_conflict_resolution_state",
        "import_conflict_items",
        "imported_config_notices",
        "takeover_diff",
        "config_preview",
        "created",
        "modified",
    )
    inlines = (
        Passwall2NodeInline,
        Passwall2SubscriptionInline,
        Passwall2SocksServiceInline,
    )

    def get_urls(self):
        urls = super().get_urls()
        extra = [
            path(
                "<path:object_id>/import-uci/",
                self.admin_site.admin_view(self.import_uci_view),
                name="openwisp_vpn_plugin_passwall2profile_import_uci",
            )
        ]
        return extra + urls

    def get_form(self, request, obj=None, **kwargs):
        form_class = super().get_form(request, obj, **kwargs)

        class RequestBoundPasswall2ProfileAdminForm(form_class):
            def __init__(self, *args, **inner_kwargs):
                inner_kwargs.setdefault("request_user", request.user)
                super().__init__(*args, **inner_kwargs)

        return RequestBoundPasswall2ProfileAdminForm

    def publish_target(self, obj):
        if obj.management_mode == "disabled":
            return _(
                "Not published to the router. OpenWISP keeps this as a draft only."
            )
        return obj.target_path

    publish_target.short_description = _("Publish target")

    def import_link(self, obj):
        if not obj.pk:
            return _("Save the profile before importing an existing Passwall2 config.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profile_import_uci",
            args=[obj.pk],
        )
        return format_html(
            '<a class="button" href="{}">{}</a>', url, _("Import live UCI")
        )

    import_link.short_description = _("Adopt existing config")

    def imported_config_status(self, obj):
        if not obj.pk:
            return _("Save the profile before importing a live Passwall2 config.")
        if not obj.imported_review_uci:
            return _(
                'No imported baseline is stored yet. Use "Import live UCI" before enabling live management on an existing router.'
            )
        snapshot = obj.latest_import_snapshot
        line_count = len(obj.imported_review_uci.splitlines())
        if snapshot is None:
            return _(
                "Imported baseline stored ({line_count} review lines). Review the takeover diff below before enabling live management."
            ).format(line_count=line_count)
        return _(
            "Imported baseline snapshot stored ({line_count} redacted review lines). Review the notices and takeover diff below before enabling live management."
        ).format(line_count=line_count)

    imported_config_status.short_description = _("Imported baseline")

    def import_conflict_status(self, obj):
        snapshot = obj.latest_import_snapshot
        if snapshot is None:
            return _("No stored import conflict state is available yet.")
        if not snapshot.stores_unresolved_conflicts:
            return _(
                "Latest import snapshot stores no unresolved conflicts for staged/live review."
            )
        if snapshot.blocks_staged_or_live_management:
            return _(
                "Latest import snapshot stores %(count)s unresolved conflict(s). Staged/live stays blocked until an admin acknowledges them or a newer clean import replaces this state."
            ) % {"count": len(obj.latest_import_unresolved_conflicts)}
        return _(
            "Latest import snapshot stores %(count)s unresolved conflict(s), but they were acknowledged for the current narrow workflow."
        ) % {"count": len(obj.latest_import_unresolved_conflicts)}

    import_conflict_status.short_description = _("Stored import conflict state")

    def import_conflict_resolution_state(self, obj):
        snapshot = obj.latest_import_snapshot
        if snapshot is None:
            return _("No stored import snapshot is available yet.")
        if not snapshot.stores_unresolved_conflicts:
            return _(
                "Latest snapshot is clean. No conflict acknowledgement is required."
            )
        if snapshot.blocks_staged_or_live_management:
            return _(
                "Latest unresolved conflicts are unacknowledged. Staged/live remains blocked until an admin records actor, time, and reason, or a newer clean import replaces this snapshot."
            )
        actor = (
            snapshot.conflict_acknowledged_by.get_username()
            if snapshot.conflict_acknowledged_by_id
            else _("unknown admin")
        )
        return _(
            "Latest unresolved conflicts were acknowledged by %(actor)s at %(timestamp)s. Reason: %(reason)s"
        ) % {
            "actor": actor,
            "timestamp": snapshot.conflict_acknowledged_at,
            "reason": snapshot.conflict_acknowledgement_reason,
        }

    import_conflict_resolution_state.short_description = _(
        "Latest conflict acknowledgement state"
    )

    def import_conflict_items(self, obj):
        snapshot = obj.latest_import_snapshot
        if snapshot is None:
            return _("No stored import conflicts are available yet.")
        if not obj.latest_import_unresolved_conflicts:
            return _(
                "No unresolved import conflicts are stored for the latest snapshot."
            )
        items = []
        for conflict in obj.latest_import_unresolved_conflicts:
            summary = _("%(kind)s (%(code)s, %(count)s)") % {
                "kind": conflict.get("kind", "conflict"),
                "code": conflict.get("code", "unknown"),
                "count": conflict.get("count", 0),
            }
            nested_items = "".join(
                "<li>{}</li>".format(
                    escape(item.get("label") or item.get("uci_name") or "")
                )
                for item in conflict.get("items", [])
            )
            nested_html = (
                format_html("<ul>{}</ul>", format_html(nested_items))
                if nested_items
                else ""
            )
            items.append(
                "<li><strong>{}</strong>: {}{}</li>".format(
                    escape(summary),
                    escape(conflict.get("message", "")),
                    nested_html,
                )
            )
        return format_html("<ul>{}</ul>", format_html("".join(items)))

    import_conflict_items.short_description = _("Stored unresolved import conflicts")

    def imported_config_notices(self, obj):
        snapshot = obj.latest_import_snapshot
        if snapshot is None:
            return _("No import notices are available yet.")
        if not snapshot.notices:
            return _("No import notices are stored for the latest snapshot.")
        items = [
            "<li><strong>{}</strong>: {}</li>".format(
                escape(notice.get("level", "notice")),
                escape(notice.get("message", "")),
            )
            for notice in snapshot.notices
        ]
        return format_html("<ul>{}</ul>", format_html("".join(items)))

    imported_config_notices.short_description = _("Import notices")

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        try:
            return super().changeform_view(
                request,
                object_id=object_id,
                form_url=form_url,
                extra_context=extra_context,
            )
        except ValidationError as error:
            response = self._handle_acknowledgement_save_validation_error(
                request,
                error,
            )
            if response is not None:
                return response
            raise

    def _handle_acknowledgement_save_validation_error(self, request, error):
        acknowledgement_codes = {
            LATEST_IMPORT_CONFLICTS_CHANGED_ON_SAVE_CODE,
            LATEST_IMPORT_CONFLICTS_NO_LONGER_BLOCKING_ON_SAVE_CODE,
            LATEST_IMPORT_CONFLICTS_PERMISSION_DENIED_ON_SAVE_CODE,
        }
        error_codes = {
            getattr(item, "code", None) for item in getattr(error, "error_list", [])
        }
        if not error_codes.intersection(acknowledgement_codes):
            return None
        self.message_user(
            request,
            " ".join(error.messages),
            level=messages.ERROR,
        )
        return HttpResponseRedirect(request.get_full_path())

    def _acknowledge_latest_import_conflicts_before_save(self, obj, acknowledgement):
        actor = acknowledgement["actor"]
        if (
            not actor
            or not getattr(actor, "pk", None)
            or not getattr(actor, "is_staff", False)
        ):
            raise ValidationError(
                _(
                    "A staff admin user is required to acknowledge the latest import conflicts."
                ),
                code=LATEST_IMPORT_CONFLICTS_PERMISSION_DENIED_ON_SAVE_CODE,
            )
        locked_profile = Passwall2Profile.objects.select_for_update().get(pk=obj.pk)
        latest_snapshot = (
            Passwall2ImportSnapshot.objects.select_for_update()
            .filter(profile=locked_profile)
            .order_by("-created", "-pk")
            .first()
        )
        if latest_snapshot is None:
            raise ValidationError(
                _(
                    "The latest import conflicts changed while saving. Reload the profile and review the latest snapshot before enabling staged or live management."
                ),
                code=LATEST_IMPORT_CONFLICTS_CHANGED_ON_SAVE_CODE,
            )
        if latest_snapshot.pk != acknowledgement["snapshot_id"]:
            raise ValidationError(
                _(
                    "The latest import conflicts changed while saving. Reload the profile and review the latest snapshot before enabling staged or live management."
                ),
                code=LATEST_IMPORT_CONFLICTS_CHANGED_ON_SAVE_CODE,
            )
        if not latest_snapshot.blocks_staged_or_live_management:
            raise ValidationError(
                _(
                    "The latest import conflicts no longer require acknowledgement. Reload the profile and review the current snapshot state."
                ),
                code=LATEST_IMPORT_CONFLICTS_NO_LONGER_BLOCKING_ON_SAVE_CODE,
            )
        latest_snapshot.acknowledge_conflicts(
            actor=actor,
            reason=acknowledgement["reason"],
        )
        return latest_snapshot

    def save_model(self, request, obj, form, change):
        acknowledgement = getattr(form, "pending_import_conflict_acknowledgement", None)
        with transaction.atomic():
            if acknowledgement:
                self._acknowledge_latest_import_conflicts_before_save(
                    obj,
                    acknowledgement,
                )
            super().save_model(request, obj, form, change)
        if not acknowledgement:
            return
        self.message_user(
            request,
            _("Latest import conflicts acknowledged for the current review workflow."),
            level=messages.INFO,
        )

    def takeover_diff(self, obj):
        if not obj.pk:
            return _("Save the profile to inspect the takeover diff.")
        if not obj.imported_review_uci:
            return _(
                "No imported router config is available yet, so there is no takeover diff to review."
            )
        diff = obj.imported_config_diff
        if not diff:
            return _("The imported baseline and the rendered draft are identical.")
        return format_html(
            '<pre style="max-width: 100%; overflow: auto; white-space: pre-wrap;">{}</pre>',
            escape(diff),
        )

    takeover_diff.short_description = _("Imported vs rendered diff")

    def config_preview(self, obj):
        if not obj.pk:
            return _("Save the profile to render the Passwall2 draft.")
        return format_html(
            '<pre style="max-width: 100%; overflow: auto; white-space: pre-wrap;">{}</pre>',
            escape(redact_uci_text(obj.rendered_config)["text"]),
        )

    config_preview.short_description = _("Rendered Passwall2 draft (redacted review)")

    def import_uci_view(self, request, object_id):
        profile = self.get_object(request, object_id)
        if profile is None:
            return HttpResponseRedirect(
                reverse("admin:openwisp_vpn_plugin_passwall2profile_changelist")
            )
        if not self.has_change_permission(request, profile):
            return HttpResponseRedirect(
                reverse(
                    "admin:openwisp_vpn_plugin_passwall2profile_change",
                    args=[profile.pk],
                )
            )
        if request.method == "POST":
            form = Passwall2ImportForm(request.POST)
            if form.is_valid():
                try:
                    result = import_passwall2_uci(
                        profile,
                        form.cleaned_data["uci_config"],
                        imported_by=request.user,
                    )
                except ValidationError as error:
                    if hasattr(error, "message_dict"):
                        for field_name, field_errors in error.message_dict.items():
                            for message in field_errors:
                                form.add_error("uci_config", f"{field_name}: {message}")
                    else:
                        for message in error.messages:
                            form.add_error("uci_config", message)
                else:
                    self.message_user(
                        request,
                        _("Passwall2 config imported into draft mode."),
                        level=messages.SUCCESS,
                    )
                    for warning in result["warnings"]:
                        self.message_user(
                            request,
                            warning["message"],
                            level=messages.WARNING,
                        )
                    for action in result["operator_actions"]:
                        self.message_user(
                            request,
                            action["message"],
                            level=messages.INFO,
                        )
                    return HttpResponseRedirect(
                        reverse(
                            "admin:openwisp_vpn_plugin_passwall2profile_change",
                            args=[profile.pk],
                        )
                    )
        else:
            form = Passwall2ImportForm()
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "original": profile,
            "title": _("Import existing Passwall2 config"),
            "form": form,
            "media": self.media + form.media,
        }
        return TemplateResponse(
            request,
            "admin/openwisp_vpn_plugin/passwall2profile/import_uci.html",
            context,
        )


@admin.register(Passwall2Node)
class Passwall2NodeAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "profile",
        "client_type",
        "protocol",
        "address",
        "port",
        "enabled",
        "sort_order",
    )
    list_filter = ("enabled", "client_type", "protocol")
    search_fields = ("name", "remarks", "address", "group", "profile__device__name")
    list_select_related = ("profile", "profile__device")


@admin.register(Passwall2Subscription)
class Passwall2SubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "profile",
        "enabled",
        "access_mode",
        "auto_update",
        "sort_order",
    )
    list_filter = ("enabled", "access_mode", "auto_update", "filter_mode")
    search_fields = ("name", "url", "profile__device__name")
    list_select_related = ("profile", "profile__device")


@admin.register(Passwall2SocksService)
class Passwall2SocksServiceAdmin(admin.ModelAdmin):
    form = Passwall2SocksServiceAdminForm
    list_display = (
        "display_name",
        "profile",
        "node",
        "port",
        "enabled",
        "sort_order",
    )
    list_filter = ("enabled",)
    search_fields = ("name", "uci_name", "profile__device__name", "node__name")
    list_select_related = ("profile", "profile__device", "node")


@admin.register(Passwall2ImportSnapshot)
class Passwall2ImportSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        "profile",
        "source",
        "imported_by",
        "contains_sensitive_values",
        "created",
    )
    list_filter = ("source", "contains_sensitive_values", "created")
    search_fields = (
        "profile__device__name",
        "profile__device__mac_address",
        "imported_by__username",
    )
    list_select_related = ("profile", "profile__device", "imported_by")
    readonly_fields = (
        "profile",
        "source",
        "imported_by",
        "contains_sensitive_values",
        "secret_markers",
        "reconcile_summary",
        "conflict_resolution_state",
        "conflict_acknowledged_by",
        "conflict_acknowledged_at",
        "conflict_acknowledgement_reason",
        "has_unresolved_conflicts",
        "unresolved_conflicts",
        "notices",
        "redacted_uci",
        "created",
    )
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_module_permission(self, request):
        return bool(request.user and request.user.is_superuser)

    def has_view_permission(self, request, obj=None):
        return bool(request.user and request.user.is_superuser)

    def has_change_permission(self, request, obj=None):
        return bool(request.user and request.user.is_superuser)


if Passwall2ProfileInline not in DeviceAdmin.inlines:
    DeviceAdmin.inlines += [Passwall2ProfileInline]

import json

from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import escape, format_html
from django.utils.translation import gettext_lazy as _
from openwisp_controller.config.admin import DeviceAdmin

from .constants import (
    MANAGEMENT_MODE_LIVE,
    MANAGEMENT_MODE_STAGED,
    PASSWALL2_FULL_UCI_EDITOR_SOURCE,
)
from .forms import (
    Passwall2BaselineMaterializationForm,
    Passwall2FullConfigForm,
    Passwall2ImportForm,
    Passwall2ProfileAdminForm,
    Passwall2SocksServiceAdminForm,
    Passwall2SocksServiceInlineFormSet,
)
from .models import (
    Passwall2BaselineMaterializationAudit,
    Passwall2BaselineRevision,
    Passwall2ImportSnapshot,
    Passwall2Node,
    Passwall2PackageBatchJob,
    Passwall2PackageBatchResult,
    Passwall2PackageStatusSnapshot,
    Passwall2PackageUpgradeOperation,
    Passwall2Profile,
    Passwall2ProfileApplyJob,
    Passwall2ProfileRecoveryRecord,
    Passwall2ProfileRequest,
    Passwall2ProfileRolloutJob,
    Passwall2ProfileRolloutResult,
    Passwall2RouterConfigImportOperation,
    Passwall2SocksService,
    Passwall2Subscription,
)
from .services import (
    create_and_execute_passwall2_profile_apply_job,
    create_passwall2_package_batch_job,
    create_passwall2_package_status_snapshot,
    create_passwall2_package_upgrade_operation,
    create_passwall2_profile_request,
    create_passwall2_profile_rollout_job,
    create_passwall2_router_config_import_operation,
    execute_passwall2_profile_apply_job,
    execute_passwall2_profile_rollout_job,
    halt_passwall2_profile_rollout_job,
    import_passwall2_uci,
    materialize_baseline_revision_to_profiles_draft,
    resume_passwall2_profile_rollout_job,
)
from .utils import redact_uci_text

LATEST_IMPORT_CONFLICTS_CHANGED_ON_SAVE_CODE = "latest-import-conflicts-changed-on-save"
LATEST_IMPORT_CONFLICTS_NO_LONGER_BLOCKING_ON_SAVE_CODE = (
    "latest-import-conflicts-no-longer-blocking-on-save"
)
LATEST_IMPORT_CONFLICTS_PERMISSION_DENIED_ON_SAVE_CODE = (
    "latest-import-conflicts-permission-denied-on-save"
)


def _render_preformatted(value):
    return format_html(
        '<pre style="max-width: 100%; overflow: auto; white-space: pre-wrap;">{}</pre>',
        escape(value),
    )


def _render_json(value):
    return _render_preformatted(
        json.dumps(value or {}, indent=2, sort_keys=True, ensure_ascii=False)
    )


def _join_messages(messages_list):
    filtered_messages = [message for message in messages_list if message]
    return "; ".join(filtered_messages)


def _get_preferred_installed_package_version(snapshot, package_names):
    installed_packages = snapshot.installed_packages
    for package_name in package_names:
        version = installed_packages.get(package_name)
        if version:
            return version
    return "missing"


def _build_package_status_summary(snapshot):
    if snapshot.command_status == "in-progress":
        return _("refresh running")
    if snapshot.command_status == "failed":
        return _("refresh failed")

    version_summary = "pw2={} | xray={} | sing-box={}".format(
        _get_preferred_installed_package_version(
            snapshot,
            ("luci-app-passwall2", "passwall2"),
        ),
        _get_preferred_installed_package_version(snapshot, ("xray-core", "xray")),
        _get_preferred_installed_package_version(snapshot, ("sing-box",)),
    )
    if snapshot.upgradable_package_names:
        prefix = _("updates: %(packages)s") % {
            "packages": ", ".join(snapshot.upgradable_package_names),
        }
    else:
        prefix = _("current")
    if snapshot.is_stale:
        prefix = _("stale / %(summary)s") % {"summary": prefix}
    return "{} / {}".format(prefix, version_summary)


class StaffReadonlyAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_module_permission(self, request):
        return bool(request.user and request.user.is_staff)

    def has_view_permission(self, request, obj=None):
        return bool(request.user and request.user.is_staff)

    def has_change_permission(self, request, obj=None):
        return bool(request.user and request.user.is_staff)


class JsonPreviewAdminMixin:
    def _render_json_preview(self, value):
        return _render_json(value)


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
        "latest_package_fleet_summary",
        "modified",
    )
    list_filter = (
        "management_mode",
        "enabled",
        "remote_dns_protocol",
    )
    search_fields = ("device__name", "device__mac_address", "notes")
    list_select_related = ("device", "device__organization", "main_node")
    actions = (
        "queue_package_status_refresh_for_selected_profiles",
        "queue_package_upgrade_for_selected_profiles",
    )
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
        "request_controls",
        "package_upgrade_controls",
        "latest_router_config_import_operation",
        "latest_package_status_snapshot",
        "latest_request_record",
        "latest_apply_job_record",
        "latest_recovery_record",
        "latest_package_upgrade_operation",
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
        "request_controls",
        "package_upgrade_controls",
        "latest_router_config_import_operation",
        "latest_package_status_snapshot",
        "latest_request_record",
        "latest_apply_job_record",
        "latest_recovery_record",
        "latest_package_upgrade_operation",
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
            ),
            path(
                "<path:object_id>/import-live-uci/",
                self.admin_site.admin_view(self.import_live_uci_view),
                name="openwisp_vpn_plugin_passwall2profile_import_live_uci",
            ),
            path(
                "<path:object_id>/edit-full-uci/",
                self.admin_site.admin_view(self.edit_full_uci_view),
                name="openwisp_vpn_plugin_passwall2profile_edit_full_uci",
            ),
            path(
                "<path:object_id>/record-staged-request/",
                self.admin_site.admin_view(self.record_staged_request_view),
                name="openwisp_vpn_plugin_passwall2profile_record_staged_request",
            ),
            path(
                "<path:object_id>/record-live-request/",
                self.admin_site.admin_view(self.record_live_request_view),
                name="openwisp_vpn_plugin_passwall2profile_record_live_request",
            ),
            path(
                "<path:object_id>/apply-staged-now/",
                self.admin_site.admin_view(self.apply_staged_now_view),
                name="openwisp_vpn_plugin_passwall2profile_apply_staged_now",
            ),
            path(
                "<path:object_id>/refresh-package-status/",
                self.admin_site.admin_view(self.refresh_package_status_view),
                name="openwisp_vpn_plugin_passwall2profile_refresh_package_status",
            ),
            path(
                "<path:object_id>/upgrade-packages-now/",
                self.admin_site.admin_view(self.upgrade_packages_now_view),
                name="openwisp_vpn_plugin_passwall2profile_upgrade_packages_now",
            ),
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

    def request_controls(self, obj):
        if not obj.pk:
            return _("Save the profile before using staged/live request controls.")
        staged_url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profile_record_staged_request",
            args=[obj.pk],
        )
        live_url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profile_record_live_request",
            args=[obj.pk],
        )
        apply_url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profile_apply_staged_now",
            args=[obj.pk],
        )
        return format_html(
            '<a class="button" href="{}">{}</a> '
            '<a class="button" href="{}">{}</a> '
            '<a class="button" href="{}">{}</a>',
            staged_url,
            _("Record staged request"),
            live_url,
            _("Record live request"),
            apply_url,
            _("Apply staged now"),
        )

    request_controls.short_description = _("M6 controls")

    def package_upgrade_controls(self, obj):
        if not obj.pk:
            return _("Save the profile before checking or upgrading router packages.")
        status_url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profile_refresh_package_status",
            args=[obj.pk],
        )
        upgrade_url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profile_upgrade_packages_now",
            args=[obj.pk],
        )
        return format_html(
            '<a class="button" href="{}">{}</a> ' '<a class="button" href="{}">{}</a>',
            status_url,
            _("Refresh router package status"),
            upgrade_url,
            _("Upgrade router packages"),
        )

    package_upgrade_controls.short_description = _("Router package upgrade")

    def latest_router_config_import_operation(self, obj):
        if not obj.pk:
            return _("Save the profile before router import operations are available.")
        operation = (
            obj.router_config_import_operations.select_related(
                "command", "import_snapshot"
            )
            .order_by("-created", "-pk")
            .first()
        )
        if operation is None:
            return _("No live router config import has been requested yet.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2routerconfigimportoperation_change",
            args=[operation.pk],
        )
        if operation.status == Passwall2RouterConfigImportOperation.STATUS_PENDING:
            summary = _("router fetch running")
        elif operation.status == Passwall2RouterConfigImportOperation.STATUS_IMPORTED:
            summary = _("router config imported into draft")
        else:
            summary = operation.status_message or _("router import failed")
        return format_html(
            '<a href="{}">{} / {}</a>',
            url,
            escape(summary),
            escape(str(operation.created)),
        )

    latest_router_config_import_operation.short_description = _(
        "Latest live router import"
    )

    def latest_request_record(self, obj):
        if not obj.pk:
            return _("Save the profile before request records are available.")
        request_record = (
            obj.request_records.select_related("requested_by")
            .order_by("-created", "-pk")
            .first()
        )
        if request_record is None:
            return _("No staged/live request record has been created yet.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profilerequest_change",
            args=[request_record.pk],
        )
        return format_html(
            '<a href="{}">{} / {} / {}</a>',
            url,
            escape(request_record.get_request_type_display()),
            escape(request_record.get_status_display()),
            escape(str(request_record.created)),
        )

    latest_request_record.short_description = _("Latest request record")

    def latest_apply_job_record(self, obj):
        if not obj.pk:
            return _("Save the profile before staged apply jobs are available.")
        apply_job = (
            Passwall2ProfileApplyJob.objects.select_related("request__profile__device")
            .filter(request__profile=obj)
            .order_by("-created", "-pk")
            .first()
        )
        if apply_job is None:
            return _("No staged apply job has been created yet.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profileapplyjob_change",
            args=[apply_job.pk],
        )
        return format_html(
            '<a href="{}">{} / {}</a>',
            url,
            escape(apply_job.get_status_display()),
            escape(str(apply_job.created)),
        )

    latest_apply_job_record.short_description = _("Latest staged apply job")

    def latest_recovery_record(self, obj):
        if not obj.pk:
            return _("Save the profile before recovery records are available.")
        recovery_record = obj.recovery_records.order_by("-created", "-pk").first()
        if recovery_record is None:
            return _("No recovery provenance record exists yet.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profilerecoveryrecord_change",
            args=[recovery_record.pk],
        )
        return format_html(
            '<a href="{}">{}</a>',
            url,
            escape(str(recovery_record.created)),
        )

    latest_recovery_record.short_description = _("Latest recovery record")

    def latest_package_status_snapshot(self, obj):
        if not obj.pk:
            return _("Save the profile before package status snapshots are available.")
        snapshot = obj.latest_package_status_snapshot
        if snapshot is None:
            return _("No router package status refresh has been requested yet.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2packagestatussnapshot_change",
            args=[snapshot.pk],
        )
        return format_html(
            '<a href="{}">{} / {}</a>',
            url,
            escape(_build_package_status_summary(snapshot)),
            escape(str(snapshot.created)),
        )

    latest_package_status_snapshot.short_description = _("Latest package status")

    def latest_package_fleet_summary(self, obj):
        snapshot = obj.latest_package_status_snapshot
        if snapshot is None:
            return _("no package data")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2packagestatussnapshot_change",
            args=[snapshot.pk],
        )
        return format_html(
            '<a href="{}">{}</a>',
            url,
            escape(_build_package_status_summary(snapshot)),
        )

    latest_package_fleet_summary.short_description = _("Fleet package state")

    def latest_package_upgrade_operation(self, obj):
        if not obj.pk:
            return _("Save the profile before package upgrade audits are available.")
        operation = obj.latest_package_upgrade_audit
        if operation is None:
            return _("No router package upgrade has been requested yet.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2packageupgradeoperation_change",
            args=[operation.pk],
        )
        return format_html(
            '<a href="{}">{} / {}</a>',
            url,
            escape(operation.command_status or _("unknown")),
            escape(str(operation.created)),
        )

    latest_package_upgrade_operation.short_description = _("Latest package upgrade")

    def import_link(self, obj):
        if not obj.pk:
            return _("Save the profile before importing an existing Passwall2 config.")
        manual_url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profile_import_uci",
            args=[obj.pk],
        )
        live_url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profile_import_live_uci",
            args=[obj.pk],
        )
        full_editor_url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profile_edit_full_uci",
            args=[obj.pk],
        )
        return format_html(
            '<a class="button" href="{}">{}</a> '
            '<a class="button" href="{}">{}</a> '
            '<a class="button" href="{}">{}</a>',
            live_url,
            _("Fetch live UCI from router"),
            full_editor_url,
            _("Open full UCI editor"),
            manual_url,
            _("Paste/import UCI manually"),
        )

    import_link.short_description = _("Config import / editor")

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
        return _render_preformatted(diff)

    takeover_diff.short_description = _("Imported vs rendered diff")

    def config_preview(self, obj):
        if not obj.pk:
            return _("Save the profile to render the Passwall2 draft.")
        return _render_preformatted(redact_uci_text(obj.rendered_config)["text"])

    config_preview.short_description = _("Rendered Passwall2 draft (redacted review)")

    def _render_profile_action_confirmation(
        self,
        request,
        profile,
        *,
        title,
        submit_label,
        description_lines,
    ):
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "original": profile,
            "title": title,
            "submit_label": submit_label,
            "description_lines": description_lines,
            "cancel_url": reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_change",
                args=[profile.pk],
            ),
            "change_url_name": "admin:openwisp_vpn_plugin_passwall2profile_change",
            "changelist_url_name": "admin:openwisp_vpn_plugin_passwall2profile_changelist",
        }
        return TemplateResponse(
            request,
            "admin/openwisp_vpn_plugin/confirm_action.html",
            context,
        )

    def _get_profile_for_action(self, request, object_id):
        profile = self.get_object(request, object_id)
        if profile is None:
            return None, HttpResponseRedirect(
                reverse("admin:openwisp_vpn_plugin_passwall2profile_changelist")
            )
        if not self.has_change_permission(request, profile):
            return None, HttpResponseRedirect(
                reverse(
                    "admin:openwisp_vpn_plugin_passwall2profile_change",
                    args=[profile.pk],
                )
            )
        return profile, None

    def _blocked_gate_messages(self, gate_outcome_snapshot):
        blocked_errors = gate_outcome_snapshot.get("blocked_errors", [])
        if blocked_errors:
            return [error.get("message", "") for error in blocked_errors]
        return gate_outcome_snapshot.get("codes", [])

    def _message_request_result(self, request, result):
        request_record = result["request"]
        if request_record.status == Passwall2ProfileRequest.STATUS_ACCEPTED:
            self.message_user(
                request,
                _(
                    "Recorded %(request_type)s request for %(device)s without changing the device profile yet."
                )
                % {
                    "request_type": request_record.get_request_type_display().lower(),
                    "device": request_record.profile.device.name,
                },
                level=messages.SUCCESS,
            )
            return
        self.message_user(
            request,
            _("Recorded blocked %(request_type)s request for %(device)s: %(details)s")
            % {
                "request_type": request_record.get_request_type_display().lower(),
                "device": request_record.profile.device.name,
                "details": _join_messages(
                    self._blocked_gate_messages(result["gate_outcome_snapshot"])
                )
                or _("no blocked reason recorded"),
            },
            level=messages.WARNING,
        )

    def _message_apply_result(self, request, result):
        apply_job = result.get("apply_job")
        if apply_job is None:
            self._message_request_result(request, result)
            return
        if apply_job.status == Passwall2ProfileApplyJob.STATUS_APPLIED:
            self.message_user(
                request,
                _(
                    "Staged apply completed for %(device)s through the existing device-level publication path."
                )
                % {"device": apply_job.request.profile.device.name},
                level=messages.SUCCESS,
            )
            return
        self.message_user(
            request,
            _("Staged apply remains blocked for %(device)s: %(details)s")
            % {
                "device": apply_job.request.profile.device.name,
                "details": apply_job.status_message or _("no status detail recorded"),
            },
            level=messages.WARNING,
        )

    def _message_package_upgrade_result(self, request, result):
        operation = result["operation"]
        self.message_user(
            request,
            _(
                "Queued router package upgrade for %(device)s through OpenWISP SSH command %(command)s."
            )
            % {
                "device": operation.profile.device.name,
                "command": operation.command_id,
            },
            level=messages.SUCCESS,
        )

    def _message_package_status_result(self, request, result):
        snapshot = result["snapshot"]
        self.message_user(
            request,
            _(
                "Queued router package status refresh for %(device)s through OpenWISP SSH command %(command)s."
            )
            % {
                "device": snapshot.profile.device.name,
                "command": snapshot.command_id,
            },
            level=messages.SUCCESS,
        )

    def _message_router_config_import_result(self, request, result):
        operation = result["operation"]
        self.message_user(
            request,
            _(
                "Queued live router Passwall2 import for %(device)s through OpenWISP SSH command %(command)s."
            )
            % {
                "device": operation.profile.device.name,
                "command": operation.command_id,
            },
            level=messages.SUCCESS,
        )

    def _add_uci_form_validation_errors(self, form, error):
        if hasattr(error, "message_dict"):
            for field_name, field_errors in error.message_dict.items():
                for message in field_errors:
                    form.add_error("uci_config", f"{field_name}: {message}")
            return
        for message in error.messages:
            form.add_error("uci_config", message)

    def _render_profile_uci_form(
        self,
        request,
        profile,
        *,
        title,
        form,
        template_name,
    ):
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "original": profile,
            "title": title,
            "form": form,
            "media": self.media + form.media,
        }
        return TemplateResponse(
            request,
            template_name,
            context,
        )

    def _redirect_to_profile_change(self, profile):
        return HttpResponseRedirect(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_change",
                args=[profile.pk],
            )
        )

    def _queue_package_batch_job_action(self, request, queryset, *, operation_type):
        if not queryset.exists():
            self.message_user(
                request,
                _("Select at least one device profile first."),
                level=messages.ERROR,
            )
            return None
        try:
            result = create_passwall2_package_batch_job(
                queryset.order_by("device__name", "pk"),
                operation_type=operation_type,
                requested_by=request.user,
            )
        except ValidationError as error:
            self.message_user(
                request,
                " ".join(error.messages),
                level=messages.ERROR,
            )
            return None
        batch_job = result["batch_job"]
        level = (
            messages.SUCCESS
            if batch_job.status == Passwall2PackageBatchJob.STATUS_QUEUED
            else messages.WARNING
            if batch_job.status
            in {
                Passwall2PackageBatchJob.STATUS_PARTIAL,
                Passwall2PackageBatchJob.STATUS_BLOCKED,
            }
            else messages.ERROR
        )
        self.message_user(
            request,
            batch_job.status_message,
            level=level,
        )
        return HttpResponseRedirect(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2packagebatchjob_change",
                args=[batch_job.pk],
            )
        )

    def _require_full_uci_editor_superuser(self, request, profile):
        if request.user and request.user.is_superuser:
            return None
        self.message_user(
            request,
            _(
                "The full raw UCI editor is restricted to superusers because it exposes unredacted /etc/config/passwall2 values."
            ),
            level=messages.ERROR,
        )
        return self._redirect_to_profile_change(profile)

    def record_staged_request_view(self, request, object_id):
        profile, redirect_response = self._get_profile_for_action(request, object_id)
        if redirect_response is not None:
            return redirect_response
        if request.method == "POST":
            try:
                result = create_passwall2_profile_request(
                    profile,
                    MANAGEMENT_MODE_STAGED,
                    requested_by=request.user,
                )
            except ValidationError as error:
                self.message_user(
                    request,
                    " ".join(error.messages),
                    level=messages.ERROR,
                )
            else:
                self._message_request_result(request, result)
            return HttpResponseRedirect(
                reverse(
                    "admin:openwisp_vpn_plugin_passwall2profile_change",
                    args=[profile.pk],
                )
            )
        return self._render_profile_action_confirmation(
            request,
            profile,
            title=_("Record staged request"),
            submit_label=_("Record staged request"),
            description_lines=[
                _(
                    "This records a staged intent through the current narrow M6 request workflow only."
                ),
                _(
                    "It does not change management mode, does not publish config, and does not execute router actions."
                ),
            ],
        )

    def record_live_request_view(self, request, object_id):
        profile, redirect_response = self._get_profile_for_action(request, object_id)
        if redirect_response is not None:
            return redirect_response
        if request.method == "POST":
            try:
                result = create_passwall2_profile_request(
                    profile,
                    MANAGEMENT_MODE_LIVE,
                    requested_by=request.user,
                    confirm_live_takeover=True,
                )
            except ValidationError as error:
                self.message_user(
                    request,
                    " ".join(error.messages),
                    level=messages.ERROR,
                )
            else:
                self._message_request_result(request, result)
            return HttpResponseRedirect(
                reverse(
                    "admin:openwisp_vpn_plugin_passwall2profile_change",
                    args=[profile.pk],
                )
            )
        return self._render_profile_action_confirmation(
            request,
            profile,
            title=_("Record live request"),
            submit_label=_("Record live request"),
            description_lines=[
                _(
                    "This records a live intent through the current narrow request workflow."
                ),
                _(
                    "It does not switch the profile to live mode and does not execute router-side publication."
                ),
            ],
        )

    def apply_staged_now_view(self, request, object_id):
        profile, redirect_response = self._get_profile_for_action(request, object_id)
        if redirect_response is not None:
            return redirect_response
        if request.method == "POST":
            try:
                result = create_and_execute_passwall2_profile_apply_job(
                    profile,
                    requested_by=request.user,
                    created_by=request.user,
                    executed_by=request.user,
                )
            except ValidationError as error:
                self.message_user(
                    request,
                    " ".join(error.messages),
                    level=messages.ERROR,
                )
            else:
                self._message_apply_result(request, result)
            return HttpResponseRedirect(
                reverse(
                    "admin:openwisp_vpn_plugin_passwall2profile_change",
                    args=[profile.pk],
                )
            )
        return self._render_profile_action_confirmation(
            request,
            profile,
            title=_("Apply staged now"),
            submit_label=_("Apply staged now"),
            description_lines=[
                _(
                    "This runs the existing staged-only device-level apply path for the current profile."
                ),
                _(
                    "The path re-checks the stored gate snapshot, updates the profile to staged on success, and records append-only recovery provenance."
                ),
            ],
        )

    def upgrade_packages_now_view(self, request, object_id):
        profile, redirect_response = self._get_profile_for_action(request, object_id)
        if redirect_response is not None:
            return redirect_response
        if request.method == "POST":
            try:
                result = create_passwall2_package_upgrade_operation(
                    profile,
                    requested_by=request.user,
                )
            except ValidationError as error:
                self.message_user(
                    request,
                    " ".join(error.messages),
                    level=messages.ERROR,
                )
            else:
                self._message_package_upgrade_result(request, result)
            return HttpResponseRedirect(
                reverse(
                    "admin:openwisp_vpn_plugin_passwall2profile_change",
                    args=[profile.pk],
                )
            )
        return self._render_profile_action_confirmation(
            request,
            profile,
            title=_("Upgrade router packages"),
            submit_label=_("Queue router package upgrade"),
            description_lines=[
                _(
                    "This queues an OpenWISP SSH command that runs an opkg-based upgrade for installed Passwall2, Xray, and sing-box packages on this router only."
                ),
                _(
                    "The workflow requires an enabled SSH device connection with a reachable management address and records an append-only audit linked to the underlying command output."
                ),
            ],
        )

    def refresh_package_status_view(self, request, object_id):
        profile, redirect_response = self._get_profile_for_action(request, object_id)
        if redirect_response is not None:
            return redirect_response
        if request.method == "POST":
            try:
                result = create_passwall2_package_status_snapshot(
                    profile,
                    requested_by=request.user,
                )
            except ValidationError as error:
                self.message_user(
                    request,
                    " ".join(error.messages),
                    level=messages.ERROR,
                )
            else:
                self._message_package_status_result(request, result)
            return HttpResponseRedirect(
                reverse(
                    "admin:openwisp_vpn_plugin_passwall2profile_change",
                    args=[profile.pk],
                )
            )
        return self._render_profile_action_confirmation(
            request,
            profile,
            title=_("Refresh router package status"),
            submit_label=_("Queue package status refresh"),
            description_lines=[
                _(
                    "This queues an OpenWISP SSH command that refreshes opkg indexes and records installed or upgradable status for Passwall2, Xray, and sing-box package targets on this router only."
                ),
                _(
                    "Use the latest package status record below to review what is installed and which packages are reported as upgradable before pressing the upgrade button."
                ),
            ],
        )

    def import_uci_view(self, request, object_id):
        profile, redirect_response = self._get_profile_for_action(request, object_id)
        if redirect_response is not None:
            return redirect_response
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
                    self._add_uci_form_validation_errors(form, error)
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
        return self._render_profile_uci_form(
            request,
            profile,
            title=_("Import existing Passwall2 config"),
            form=form,
            template_name="admin/openwisp_vpn_plugin/passwall2profile/import_uci.html",
        )

    def import_live_uci_view(self, request, object_id):
        profile, redirect_response = self._get_profile_for_action(request, object_id)
        if redirect_response is not None:
            return redirect_response
        if request.method == "POST":
            try:
                result = create_passwall2_router_config_import_operation(
                    profile,
                    requested_by=request.user,
                )
            except ValidationError as error:
                self.message_user(
                    request,
                    " ".join(error.messages),
                    level=messages.ERROR,
                )
            else:
                self._message_router_config_import_result(request, result)
            return HttpResponseRedirect(
                reverse(
                    "admin:openwisp_vpn_plugin_passwall2profile_change",
                    args=[profile.pk],
                )
            )
        return self._render_profile_action_confirmation(
            request,
            profile,
            title=_("Fetch live router config"),
            submit_label=_("Queue live router import"),
            description_lines=[
                _(
                    "This queues an OpenWISP SSH command that reads /etc/config/passwall2 from this router and imports the result into the existing draft/import review workflow."
                ),
                _(
                    "The workflow requires an enabled SSH device connection with a reachable management address. The linked router-import record updates automatically after the command succeeds or fails."
                ),
            ],
        )

    def edit_full_uci_view(self, request, object_id):
        profile, redirect_response = self._get_profile_for_action(request, object_id)
        if redirect_response is not None:
            return redirect_response
        permission_redirect = self._require_full_uci_editor_superuser(
            request,
            profile,
        )
        if permission_redirect is not None:
            return permission_redirect
        if request.method == "POST":
            form = Passwall2FullConfigForm(request.POST)
            if form.is_valid():
                try:
                    result = import_passwall2_uci(
                        profile,
                        form.cleaned_data["uci_config"],
                        imported_by=request.user,
                        source=PASSWALL2_FULL_UCI_EDITOR_SOURCE,
                        preserve_default_static_absence=True,
                    )
                except ValidationError as error:
                    self._add_uci_form_validation_errors(form, error)
                else:
                    self.message_user(
                        request,
                        _("Full Passwall2 config imported into draft mode."),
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
                    return self._redirect_to_profile_change(profile)
        else:
            form = Passwall2FullConfigForm(
                initial={"uci_config": profile.rendered_config}
            )
        return self._render_profile_uci_form(
            request,
            profile,
            title=_("Review or edit full Passwall2 config"),
            form=form,
            template_name=(
                "admin/openwisp_vpn_plugin/passwall2profile/edit_full_uci.html"
            ),
        )

    @admin.action(description="Queue package status refresh for selected profiles")
    def queue_package_status_refresh_for_selected_profiles(self, request, queryset):
        return self._queue_package_batch_job_action(
            request,
            queryset,
            operation_type=Passwall2PackageBatchJob.OPERATION_TYPE_STATUS_REFRESH,
        )

    @admin.action(description="Queue package upgrade for selected profiles")
    def queue_package_upgrade_for_selected_profiles(self, request, queryset):
        return self._queue_package_batch_job_action(
            request,
            queryset,
            operation_type=Passwall2PackageBatchJob.OPERATION_TYPE_UPGRADE,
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


@admin.register(Passwall2BaselineRevision)
class Passwall2BaselineRevisionAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "target_scope",
        "organization",
        "device_group",
        "modified",
    )
    list_filter = ("target_scope", "organization")
    search_fields = ("name", "organization__name", "device_group__name")
    list_select_related = ("organization", "device_group")
    fields = (
        "name",
        "target_scope",
        "organization",
        "device_group",
        "auto_detection_time",
        "show_node_info",
        "packet_steering",
        "accept_icmp",
        "materialize_link",
        "created",
        "modified",
    )
    readonly_fields = (
        "materialize_link",
        "created",
        "modified",
    )

    def get_urls(self):
        urls = super().get_urls()
        extra = [
            path(
                "<path:object_id>/materialize/",
                self.admin_site.admin_view(self.materialize_view),
                name="openwisp_vpn_plugin_passwall2baselinerevision_materialize",
            )
        ]
        return extra + urls

    def materialize_link(self, obj):
        if not obj.pk:
            return _("Save the baseline revision before materializing it.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2baselinerevision_materialize",
            args=[obj.pk],
        )
        return format_html(
            '<a class="button" href="{}">{}</a>',
            url,
            _("Materialize into device drafts"),
        )

    materialize_link.short_description = _("M5 control")

    def materialize_view(self, request, object_id):
        baseline_revision = self.get_object(request, object_id)
        if baseline_revision is None:
            return HttpResponseRedirect(
                reverse(
                    "admin:openwisp_vpn_plugin_passwall2baselinerevision_changelist"
                )
            )
        if not self.has_change_permission(request, baseline_revision):
            return HttpResponseRedirect(
                reverse(
                    "admin:openwisp_vpn_plugin_passwall2baselinerevision_change",
                    args=[baseline_revision.pk],
                )
            )
        if request.method == "POST":
            form = Passwall2BaselineMaterializationForm(
                request.POST,
                baseline_revision=baseline_revision,
            )
            if form.is_valid():
                try:
                    result = materialize_baseline_revision_to_profiles_draft(
                        baseline_revision,
                        form.cleaned_data["target_profiles"],
                        attempted_by=request.user,
                    )
                except ValidationError as error:
                    self.message_user(
                        request,
                        " ".join(error.messages),
                        level=messages.ERROR,
                    )
                else:
                    materialized_results = [
                        item
                        for item in result["results"]
                        if item["status"] == "materialized"
                    ]
                    blocked_results = [
                        item
                        for item in result["results"]
                        if item["status"] == "blocked"
                    ]
                    self.message_user(
                        request,
                        _(
                            "Baseline materialization finished: %(materialized)s materialized, %(blocked)s blocked."
                        )
                        % {
                            "materialized": len(materialized_results),
                            "blocked": len(blocked_results),
                        },
                        level=(
                            messages.SUCCESS
                            if not blocked_results
                            else messages.WARNING
                        ),
                    )
                    for blocked_result in blocked_results[:10]:
                        self.message_user(
                            request,
                            _("%(device)s blocked: %(details)s")
                            % {
                                "device": blocked_result["profile"].device.name,
                                "details": _join_messages(
                                    blocked_result["blocked_reasons"]
                                )
                                or _join_messages(blocked_result["codes"])
                                or _("no blocked reason recorded"),
                            },
                            level=messages.WARNING,
                        )
                    if len(blocked_results) > 10:
                        self.message_user(
                            request,
                            _(
                                "Additional blocked baseline targets were omitted from messages for brevity."
                            ),
                            level=messages.INFO,
                        )
                    return HttpResponseRedirect(
                        reverse(
                            "admin:openwisp_vpn_plugin_passwall2baselinerevision_change",
                            args=[baseline_revision.pk],
                        )
                    )
        else:
            form = Passwall2BaselineMaterializationForm(
                baseline_revision=baseline_revision
            )
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "original": baseline_revision,
            "title": _("Materialize baseline into device drafts"),
            "form": form,
            "media": self.media + form.media,
        }
        return TemplateResponse(
            request,
            "admin/openwisp_vpn_plugin/passwall2baselinerevision/materialize.html",
            context,
        )


@admin.register(Passwall2BaselineMaterializationAudit)
class Passwall2BaselineMaterializationAuditAdmin(
    JsonPreviewAdminMixin,
    StaffReadonlyAdmin,
):
    list_display = (
        "profile",
        "baseline_revision",
        "status",
        "attempted_by",
        "created",
    )
    list_filter = ("status", "created")
    search_fields = (
        "profile__device__name",
        "profile__device__mac_address",
        "baseline_revision__name",
        "attempted_by__username",
    )
    list_select_related = (
        "profile",
        "profile__device",
        "baseline_revision",
        "attempted_by",
    )
    fields = (
        "profile",
        "baseline_revision",
        "attempted_by",
        "status",
        "baseline_payload_preview",
        "materialized_fields_preview",
        "blocked_codes_preview",
        "management_mode_before",
        "management_mode_after",
        "created",
    )
    readonly_fields = fields

    def baseline_payload_preview(self, obj):
        return self._render_json_preview(obj.baseline_payload)

    baseline_payload_preview.short_description = _("Baseline payload")

    def materialized_fields_preview(self, obj):
        return self._render_json_preview(obj.materialized_fields)

    materialized_fields_preview.short_description = _("Materialized fields")

    def blocked_codes_preview(self, obj):
        return self._render_json_preview(obj.blocked_codes)

    blocked_codes_preview.short_description = _("Blocked codes")


@admin.register(Passwall2ProfileRequest)
class Passwall2ProfileRequestAdmin(JsonPreviewAdminMixin, StaffReadonlyAdmin):
    list_display = (
        "profile",
        "request_type",
        "status",
        "requested_by",
        "created",
    )
    list_filter = ("request_type", "status", "created")
    search_fields = (
        "profile__device__name",
        "profile__device__mac_address",
        "requested_by__username",
    )
    list_select_related = ("profile", "profile__device", "requested_by")
    fields = (
        "profile",
        "request_type",
        "status",
        "requested_by",
        "profile_state_snapshot_preview",
        "gate_outcome_snapshot_preview",
        "created",
    )
    readonly_fields = fields

    def profile_state_snapshot_preview(self, obj):
        return self._render_json_preview(obj.profile_state_snapshot)

    profile_state_snapshot_preview.short_description = _("Profile state snapshot")

    def gate_outcome_snapshot_preview(self, obj):
        return self._render_json_preview(obj.gate_outcome_snapshot)

    gate_outcome_snapshot_preview.short_description = _("Gate outcome snapshot")


@admin.register(Passwall2ProfileApplyJob)
class Passwall2ProfileApplyJobAdmin(JsonPreviewAdminMixin, StaffReadonlyAdmin):
    list_display = (
        "request",
        "status",
        "created_by",
        "executed_by",
        "created",
        "modified",
    )
    list_filter = ("status", "created")
    search_fields = (
        "request__profile__device__name",
        "request__profile__device__mac_address",
        "created_by__username",
        "executed_by__username",
    )
    list_select_related = (
        "request",
        "request__profile",
        "request__profile__device",
        "created_by",
        "executed_by",
    )
    fields = (
        "request",
        "status",
        "created_by",
        "executed_by",
        "status_message",
        "status_context_preview",
        "rollout_job_link",
        "recovery_record_link",
        "started_at",
        "completed_at",
        "created",
        "modified",
    )
    readonly_fields = fields
    actions = (
        "execute_selected_apply_jobs",
        "create_rollout_job_from_selected_apply_jobs",
    )

    def status_context_preview(self, obj):
        return self._render_json_preview(obj.status_context)

    status_context_preview.short_description = _("Status context")

    def rollout_job_link(self, obj):
        rollout_result = getattr(obj, "rollout_result", None)
        if rollout_result is None:
            return _("This apply job is not part of a rollout job.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profilerolloutjob_change",
            args=[rollout_result.rollout_job_id],
        )
        return format_html(
            '<a href="{}">{}</a>',
            url,
            escape(str(rollout_result.rollout_job)),
        )

    rollout_job_link.short_description = _("Rollout job")

    def recovery_record_link(self, obj):
        recovery_record = getattr(obj, "recovery_record", None)
        if recovery_record is None:
            return _("No recovery provenance record has been created yet.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profilerecoveryrecord_change",
            args=[recovery_record.pk],
        )
        return format_html('<a href="{}">{}</a>', url, escape(str(recovery_record)))

    recovery_record_link.short_description = _("Recovery record")

    @admin.action(description="Execute selected apply jobs")
    def execute_selected_apply_jobs(self, request, queryset):
        applied_count = 0
        blocked_count = 0
        error_count = 0
        for apply_job in queryset.order_by("created", "pk"):
            try:
                result = execute_passwall2_profile_apply_job(
                    apply_job,
                    executed_by=request.user,
                )
            except ValidationError as error:
                error_count += 1
                self.message_user(
                    request,
                    " ".join(error.messages),
                    level=messages.ERROR,
                )
                continue
            if result["apply_job"].status == Passwall2ProfileApplyJob.STATUS_APPLIED:
                applied_count += 1
            elif result["apply_job"].status == Passwall2ProfileApplyJob.STATUS_BLOCKED:
                blocked_count += 1
        self.message_user(
            request,
            _(
                "Apply execution summary: %(applied)s applied, %(blocked)s blocked, %(errors)s errors."
            )
            % {
                "applied": applied_count,
                "blocked": blocked_count,
                "errors": error_count,
            },
            level=messages.INFO,
        )

    @admin.action(description="Create rollout job from selected apply jobs")
    def create_rollout_job_from_selected_apply_jobs(self, request, queryset):
        if not queryset.exists():
            self.message_user(
                request,
                _("Select at least one staged apply job first."),
                level=messages.ERROR,
            )
            return None
        try:
            result = create_passwall2_profile_rollout_job(
                queryset.order_by("created", "pk"),
                created_by=request.user,
            )
        except ValidationError as error:
            self.message_user(
                request,
                " ".join(error.messages),
                level=messages.ERROR,
            )
            return None
        rollout_job = result["rollout_job"]
        self.message_user(
            request,
            _(
                "Created rollout job %(rollout)s from %(count)s explicit staged apply job(s)."
            )
            % {
                "rollout": rollout_job.pk,
                "count": len(result["results"]),
            },
            level=messages.SUCCESS,
        )
        return HttpResponseRedirect(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profilerolloutjob_change",
                args=[rollout_job.pk],
            )
        )


@admin.register(Passwall2PackageBatchJob)
class Passwall2PackageBatchJobAdmin(JsonPreviewAdminMixin, StaffReadonlyAdmin):
    list_display = (
        "id",
        "operation_type",
        "status",
        "requested_by",
        "created",
        "modified",
    )
    list_filter = ("operation_type", "status", "created")
    search_fields = (
        "requested_by__username",
        "results__profile__device__name",
        "results__profile__device__mac_address",
    )
    list_select_related = ("requested_by",)
    fields = (
        "operation_type",
        "status",
        "requested_by",
        "status_message",
        "status_context_preview",
        "results_link",
        "created",
        "modified",
    )
    readonly_fields = fields

    def status_context_preview(self, obj):
        return self._render_json_preview(obj.status_context)

    status_context_preview.short_description = _("Status context")

    def results_link(self, obj):
        if not obj.pk:
            return _("Save the package batch job first.")
        url = "{}?batch_job__id__exact={}".format(
            reverse("admin:openwisp_vpn_plugin_passwall2packagebatchresult_changelist"),
            obj.pk,
        )
        return format_html('<a href="{}">{}</a>', url, _("Open batch results"))

    results_link.short_description = _("Batch results")


@admin.register(Passwall2PackageBatchResult)
class Passwall2PackageBatchResultAdmin(JsonPreviewAdminMixin, StaffReadonlyAdmin):
    list_display = (
        "batch_job",
        "profile",
        "position",
        "status",
        "linked_command_status",
        "created",
    )
    list_filter = ("batch_job__operation_type", "status", "created")
    search_fields = (
        "profile__device__name",
        "profile__device__mac_address",
        "batch_job__requested_by__username",
    )
    list_select_related = (
        "batch_job",
        "profile",
        "profile__device",
        "status_snapshot",
        "upgrade_operation",
    )
    fields = (
        "batch_job",
        "profile",
        "position",
        "status",
        "linked_command_status_display",
        "linked_record_link",
        "status_message",
        "status_context_preview",
        "created",
        "modified",
    )
    readonly_fields = fields

    def linked_command_status_display(self, obj):
        return obj.linked_command_status or _("not queued")

    linked_command_status_display.short_description = _("Linked command status")

    def linked_record_link(self, obj):
        linked_record = obj.linked_record
        if linked_record is None:
            return _("No linked status snapshot or package upgrade audit.")
        url = reverse(
            "admin:{}_{}_change".format(
                linked_record._meta.app_label,
                linked_record._meta.model_name,
            ),
            args=[linked_record.pk],
        )
        return format_html('<a href="{}">{}</a>', url, escape(str(linked_record)))

    linked_record_link.short_description = _("Linked record")

    def status_context_preview(self, obj):
        return self._render_json_preview(obj.status_context)

    status_context_preview.short_description = _("Status context")


@admin.register(Passwall2PackageUpgradeOperation)
class Passwall2PackageUpgradeOperationAdmin(JsonPreviewAdminMixin, StaffReadonlyAdmin):
    list_display = (
        "profile",
        "package_manager",
        "command_status",
        "requested_by",
        "created",
    )
    list_filter = ("package_manager", "created")
    search_fields = (
        "profile__device__name",
        "profile__device__mac_address",
        "requested_by__username",
        "command__id",
    )
    list_select_related = (
        "profile",
        "profile__device",
        "requested_by",
        "command",
        "command__connection",
    )
    fields = (
        "profile",
        "requested_by",
        "package_manager",
        "target_packages_preview",
        "command_status",
        "command_link",
        "device_connection_link",
        "command_text_preview",
        "command_output_preview",
        "created",
    )
    readonly_fields = fields

    def target_packages_preview(self, obj):
        return self._render_json_preview(obj.target_packages)

    target_packages_preview.short_description = _("Target packages")

    def command_link(self, obj):
        command = obj.command
        url = reverse(
            "admin:{}_{}_change".format(
                command._meta.app_label,
                command._meta.model_name,
            ),
            args=[command.pk],
        )
        return format_html('<a href="{}">{}</a>', url, escape(str(command.pk)))

    command_link.short_description = _("Connection command")

    def device_connection_link(self, obj):
        device_connection = obj.device_connection
        if device_connection is None:
            return _("No device connection is stored on the linked command.")
        url = reverse(
            "admin:{}_{}_change".format(
                device_connection._meta.app_label,
                device_connection._meta.model_name,
            ),
            args=[device_connection.pk],
        )
        return format_html(
            '<a href="{}">{}</a>',
            url,
            escape(str(device_connection)),
        )

    device_connection_link.short_description = _("Device connection")

    def command_text_preview(self, obj):
        return _render_preformatted(obj.command_text)

    command_text_preview.short_description = _("Command text")

    def command_output_preview(self, obj):
        output = obj.command_output or _("Command has not produced output yet.")
        return _render_preformatted(output)

    command_output_preview.short_description = _("Command output")


@admin.register(Passwall2RouterConfigImportOperation)
class Passwall2RouterConfigImportOperationAdmin(
    JsonPreviewAdminMixin,
    StaffReadonlyAdmin,
):
    list_display = (
        "profile",
        "status",
        "command_status",
        "requested_by",
        "created",
    )
    list_filter = ("status", "created")
    search_fields = (
        "profile__device__name",
        "profile__device__mac_address",
        "requested_by__username",
        "command__id",
    )
    list_select_related = (
        "profile",
        "profile__device",
        "requested_by",
        "command",
        "command__connection",
        "import_snapshot",
    )
    fields = (
        "profile",
        "requested_by",
        "status",
        "status_message",
        "source_path",
        "import_snapshot_link",
        "warnings_preview",
        "operator_actions_preview",
        "command_status",
        "command_link",
        "device_connection_link",
        "command_text_preview",
        "command_output_preview",
        "processed_at",
        "created",
    )
    readonly_fields = fields

    def import_snapshot_link(self, obj):
        snapshot = obj.import_snapshot
        if snapshot is None:
            return _("No import snapshot has been created for this router import yet.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2importsnapshot_change",
            args=[snapshot.pk],
        )
        return format_html('<a href="{}">{}</a>', url, escape(str(snapshot)))

    import_snapshot_link.short_description = _("Import snapshot")

    def warnings_preview(self, obj):
        return self._render_json_preview(obj.warnings)

    warnings_preview.short_description = _("Warnings")

    def operator_actions_preview(self, obj):
        return self._render_json_preview(obj.operator_actions)

    operator_actions_preview.short_description = _("Operator actions")

    def command_link(self, obj):
        command = obj.command
        url = reverse(
            "admin:{}_{}_change".format(
                command._meta.app_label,
                command._meta.model_name,
            ),
            args=[command.pk],
        )
        return format_html('<a href="{}">{}</a>', url, escape(str(command.pk)))

    command_link.short_description = _("Connection command")

    def device_connection_link(self, obj):
        device_connection = obj.device_connection
        if device_connection is None:
            return _("No device connection is stored on the linked command.")
        url = reverse(
            "admin:{}_{}_change".format(
                device_connection._meta.app_label,
                device_connection._meta.model_name,
            ),
            args=[device_connection.pk],
        )
        return format_html(
            '<a href="{}">{}</a>',
            url,
            escape(str(device_connection)),
        )

    device_connection_link.short_description = _("Device connection")

    def command_text_preview(self, obj):
        return _render_preformatted(obj.command_text)

    command_text_preview.short_description = _("Command text")

    def command_output_preview(self, obj):
        output = obj.command_output or _("Command has not produced output yet.")
        return _render_preformatted(output)

    command_output_preview.short_description = _("Command output")


@admin.register(Passwall2PackageStatusSnapshot)
class Passwall2PackageStatusSnapshotAdmin(JsonPreviewAdminMixin, StaffReadonlyAdmin):
    list_display = (
        "profile",
        "package_manager",
        "command_status",
        "requested_by",
        "created",
    )
    list_filter = ("package_manager", "created")
    search_fields = (
        "profile__device__name",
        "profile__device__mac_address",
        "requested_by__username",
        "command__id",
    )
    list_select_related = (
        "profile",
        "profile__device",
        "requested_by",
        "command",
        "command__connection",
    )
    fields = (
        "profile",
        "requested_by",
        "package_manager",
        "target_packages_preview",
        "command_status",
        "command_link",
        "device_connection_link",
        "installed_packages_preview",
        "upgradable_packages_preview",
        "command_text_preview",
        "command_output_preview",
        "created",
    )
    readonly_fields = fields

    def target_packages_preview(self, obj):
        return self._render_json_preview(obj.target_packages)

    target_packages_preview.short_description = _("Target packages")

    def command_link(self, obj):
        command = obj.command
        url = reverse(
            "admin:{}_{}_change".format(
                command._meta.app_label,
                command._meta.model_name,
            ),
            args=[command.pk],
        )
        return format_html('<a href="{}">{}</a>', url, escape(str(command.pk)))

    command_link.short_description = _("Connection command")

    def device_connection_link(self, obj):
        device_connection = obj.device_connection
        if device_connection is None:
            return _("No device connection is stored on the linked command.")
        url = reverse(
            "admin:{}_{}_change".format(
                device_connection._meta.app_label,
                device_connection._meta.model_name,
            ),
            args=[device_connection.pk],
        )
        return format_html(
            '<a href="{}">{}</a>',
            url,
            escape(str(device_connection)),
        )

    device_connection_link.short_description = _("Device connection")

    def installed_packages_preview(self, obj):
        return self._render_json_preview(obj.installed_packages)

    installed_packages_preview.short_description = _("Installed packages")

    def upgradable_packages_preview(self, obj):
        return self._render_json_preview(obj.upgradable_packages)

    upgradable_packages_preview.short_description = _("Upgradable packages")

    def command_text_preview(self, obj):
        return _render_preformatted(obj.command_text)

    command_text_preview.short_description = _("Command text")

    def command_output_preview(self, obj):
        output = obj.command_output or _("Command has not produced output yet.")
        return _render_preformatted(output)

    command_output_preview.short_description = _("Command output")


@admin.register(Passwall2ProfileRolloutJob)
class Passwall2ProfileRolloutJobAdmin(JsonPreviewAdminMixin, StaffReadonlyAdmin):
    list_display = (
        "id",
        "status",
        "halt_requested",
        "created_by",
        "executed_by",
        "created",
        "modified",
    )
    list_filter = ("status", "halt_requested", "created")
    search_fields = (
        "created_by__username",
        "executed_by__username",
        "halted_by__username",
    )
    list_select_related = ("created_by", "executed_by", "halted_by")
    fields = (
        "status",
        "halt_requested",
        "created_by",
        "executed_by",
        "halted_by",
        "status_message",
        "status_context_preview",
        "results_link",
        "started_at",
        "completed_at",
        "created",
        "modified",
    )
    readonly_fields = fields
    actions = (
        "execute_selected_rollout_jobs",
        "halt_selected_rollout_jobs",
        "resume_selected_rollout_jobs",
    )

    def status_context_preview(self, obj):
        return self._render_json_preview(obj.status_context)

    status_context_preview.short_description = _("Status context")

    def results_link(self, obj):
        if not obj.pk:
            return _("Save the rollout job first.")
        url = "{}?rollout_job__id__exact={}".format(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profilerolloutresult_changelist"
            ),
            obj.pk,
        )
        return format_html(
            '<a href="{}">{}</a>',
            url,
            _("Open rollout results"),
        )

    results_link.short_description = _("Rollout results")

    @admin.action(description="Execute selected rollout jobs")
    def execute_selected_rollout_jobs(self, request, queryset):
        completed_count = 0
        blocked_count = 0
        error_count = 0
        for rollout_job in queryset.order_by("created", "pk"):
            try:
                result = execute_passwall2_profile_rollout_job(
                    rollout_job,
                    executed_by=request.user,
                )
            except ValidationError as error:
                error_count += 1
                self.message_user(
                    request,
                    " ".join(error.messages),
                    level=messages.ERROR,
                )
                continue
            final_status = result["rollout_job"].status
            if final_status == Passwall2ProfileRolloutJob.STATUS_COMPLETED:
                completed_count += 1
            elif final_status == Passwall2ProfileRolloutJob.STATUS_BLOCKED:
                blocked_count += 1
            elif final_status == Passwall2ProfileRolloutJob.STATUS_ERROR:
                error_count += 1
        self.message_user(
            request,
            _(
                "Rollout execution summary: %(completed)s completed, %(blocked)s blocked, %(errors)s errors."
            )
            % {
                "completed": completed_count,
                "blocked": blocked_count,
                "errors": error_count,
            },
            level=messages.INFO,
        )

    @admin.action(description="Halt selected rollout jobs")
    def halt_selected_rollout_jobs(self, request, queryset):
        halted_count = 0
        error_count = 0
        for rollout_job in queryset.order_by("created", "pk"):
            try:
                halt_passwall2_profile_rollout_job(
                    rollout_job,
                    halted_by=request.user,
                )
            except ValidationError as error:
                error_count += 1
                self.message_user(
                    request,
                    " ".join(error.messages),
                    level=messages.ERROR,
                )
                continue
            halted_count += 1
        self.message_user(
            request,
            _("Rollout halt summary: %(halted)s halted, %(errors)s errors.")
            % {
                "halted": halted_count,
                "errors": error_count,
            },
            level=messages.INFO,
        )

    @admin.action(description="Resume selected rollout jobs")
    def resume_selected_rollout_jobs(self, request, queryset):
        completed_count = 0
        blocked_count = 0
        error_count = 0
        for rollout_job in queryset.order_by("created", "pk"):
            try:
                result = resume_passwall2_profile_rollout_job(
                    rollout_job,
                    executed_by=request.user,
                )
            except ValidationError as error:
                error_count += 1
                self.message_user(
                    request,
                    " ".join(error.messages),
                    level=messages.ERROR,
                )
                continue
            final_status = result["rollout_job"].status
            if final_status == Passwall2ProfileRolloutJob.STATUS_COMPLETED:
                completed_count += 1
            elif final_status == Passwall2ProfileRolloutJob.STATUS_BLOCKED:
                blocked_count += 1
            elif final_status == Passwall2ProfileRolloutJob.STATUS_ERROR:
                error_count += 1
        self.message_user(
            request,
            _(
                "Rollout resume summary: %(completed)s completed, %(blocked)s blocked, %(errors)s errors."
            )
            % {
                "completed": completed_count,
                "blocked": blocked_count,
                "errors": error_count,
            },
            level=messages.INFO,
        )


@admin.register(Passwall2ProfileRolloutResult)
class Passwall2ProfileRolloutResultAdmin(JsonPreviewAdminMixin, StaffReadonlyAdmin):
    list_display = (
        "rollout_job",
        "apply_job",
        "position",
        "status",
        "created",
    )
    list_filter = ("status", "created")
    search_fields = (
        "apply_job__request__profile__device__name",
        "apply_job__request__profile__device__mac_address",
    )
    list_select_related = (
        "rollout_job",
        "apply_job",
        "apply_job__request",
        "apply_job__request__profile",
        "apply_job__request__profile__device",
    )
    fields = (
        "rollout_job",
        "apply_job",
        "position",
        "status",
        "status_message",
        "status_context_preview",
        "started_at",
        "completed_at",
        "created",
        "modified",
    )
    readonly_fields = fields

    def status_context_preview(self, obj):
        return self._render_json_preview(obj.status_context)

    status_context_preview.short_description = _("Status context")


@admin.register(Passwall2ProfileRecoveryRecord)
class Passwall2ProfileRecoveryRecordAdmin(
    JsonPreviewAdminMixin,
    StaffReadonlyAdmin,
):
    list_display = (
        "profile",
        "actor",
        "management_mode_before",
        "created",
    )
    list_filter = ("management_mode_before", "created")
    search_fields = (
        "profile__device__name",
        "profile__device__mac_address",
        "actor__username",
    )
    list_select_related = (
        "profile",
        "profile__device",
        "request",
        "apply_job",
        "latest_import_snapshot",
        "actor",
    )
    fields = (
        "profile",
        "request",
        "apply_job",
        "actor",
        "management_mode_before",
        "target_path_before",
        "rendered_config_hash_before",
        "known_good_source_reference",
        "latest_import_snapshot",
        "recovery_source_summary",
        "rollout_job_link",
        "created",
    )
    readonly_fields = fields

    def rollout_job_link(self, obj):
        rollout_job = obj.rollout_job
        if rollout_job is None:
            return _("This recovery record is not linked to a rollout job.")
        url = reverse(
            "admin:openwisp_vpn_plugin_passwall2profilerolloutjob_change",
            args=[rollout_job.pk],
        )
        return format_html('<a href="{}">{}</a>', url, escape(str(rollout_job)))

    rollout_job_link.short_description = _("Rollout job")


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

import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, URLValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from swapper import get_model_name

from .constants import (
    ACCESS_MODE_CHOICES,
    DEFAULT_AUTO_DETECTION_TIME,
    DEFAULT_DNS_HOSTS,
    DEFAULT_USER_AGENT,
    DIRECT_DNS_PROTOCOL_CHOICES,
    DNS_QUERY_STRATEGY_CHOICES,
    LOG_LEVEL_CHOICES,
    MANAGEMENT_MODE_CHOICES,
    MANAGEMENT_MODE_DISABLED,
    MANAGEMENT_MODE_LIVE,
    MANAGEMENT_MODE_STAGED,
    PASSWALL2_PACKAGE_MANAGER_OPKG,
    PASSWALL2_PACKAGE_STATUS_STALE_AFTER_HOURS,
    PASSWALL2_PACKAGE_UPGRADE_TARGET_PACKAGES,
    PASSWALL2_ROUTER_CONFIG_IMPORT_SOURCE,
    PASSWALL2_STAGING_TEMPLATE_PATH,
    PASSWALL2_TEMPLATE_PATH,
    REMOTE_DNS_PROTOCOL_CHOICES,
    SUBSCRIPTION_FILTER_MODE_CHOICES,
    TCP_PROXY_WAY_CHOICES,
    WEEK_UPDATE_CHOICES,
)
from .renderers import render_passwall2_profile
from .safety import (
    MANAGED_SINGLETON_SECTION_TYPES,
    evaluate_management_mode_transition,
    evaluate_profile_publication_requirements,
    evaluate_shared_baseline_eligibility,
    has_unresolved_import_conflicts,
)
from .utils import (
    UCI_OPTION_KEY_RE,
    build_text_diff,
    make_json_safe,
    redact_uci_text,
    validate_raw_sections,
    validate_uci_options,
)

NODE_RENDERED_OPTION_KEYS = {"remarks", "type", "protocol", "address", "port", "group"}
SUBSCRIPTION_RENDERED_OPTION_KEYS = {
    "remark",
    "url",
    "allowInsecure",
    "filter_keyword_mode",
    "filter_discard_list",
    "filter_keep_list",
    "boot_update",
    "auto_update",
    "week_update",
    "time_update",
    "interval_update",
    "access_mode",
    "user_agent",
}
SOCKS_RENDERED_OPTION_KEYS = {"enabled", "node", "port"}


class Passwall2Profile(models.Model):
    device = models.OneToOneField(
        get_model_name("config", "Device"),
        on_delete=models.CASCADE,
        related_name="passwall2_profile",
    )
    enabled = models.BooleanField(
        default=False,
        db_index=True,
        help_text=_(
            "Enable Passwall2 inside the rendered config. Publishing still depends on management mode."
        ),
    )
    management_mode = models.CharField(
        max_length=16,
        choices=MANAGEMENT_MODE_CHOICES,
        default=MANAGEMENT_MODE_DISABLED,
        help_text=_(
            "Safe default is draft-only. Use staging first before allowing OpenWISP to replace the live Passwall2 config."
        ),
    )
    main_node = models.ForeignKey(
        "openwisp_vpn_plugin.Passwall2Node",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="selected_by_profiles",
        help_text=_("Primary node used by the global Passwall2 switch."),
    )
    localhost_proxy = models.BooleanField(
        default=True,
        help_text=_("Allow transparent proxying for the router itself."),
    )
    client_proxy = models.BooleanField(
        default=True,
        help_text=_("Allow transparent proxying for LAN clients."),
    )
    socks_enabled = models.BooleanField(
        default=False,
        help_text=_("Expose Passwall2 socks services defined on this profile."),
    )
    acl_enable = models.BooleanField(
        default=False,
        help_text=_("Enable ACL processing when ACL rules are added later."),
    )
    direct_dns_protocol = models.CharField(
        max_length=16,
        choices=DIRECT_DNS_PROTOCOL_CHOICES,
        default="auto",
    )
    direct_dns_query_strategy = models.CharField(
        max_length=16,
        choices=DNS_QUERY_STRATEGY_CHOICES,
        default="UseIP",
    )
    remote_dns_protocol = models.CharField(
        max_length=16,
        choices=REMOTE_DNS_PROTOCOL_CHOICES,
        default="tcp",
    )
    remote_dns = models.CharField(
        max_length=255,
        default="1.1.1.1",
        help_text=_("Remote DNS endpoint in the same format Passwall2 expects."),
    )
    remote_dns_query_strategy = models.CharField(
        max_length=16,
        choices=DNS_QUERY_STRATEGY_CHOICES,
        default="UseIPv4",
    )
    dns_hosts = models.TextField(
        blank=True,
        default=DEFAULT_DNS_HOSTS,
        help_text=_("Static host overrides, one record per line."),
    )
    loglevel = models.CharField(
        max_length=16,
        choices=LOG_LEVEL_CHOICES,
        default="error",
    )
    auto_detection_time = models.CharField(
        max_length=32,
        default=DEFAULT_AUTO_DETECTION_TIME,
        help_text=_(
            "Rendered in the managed global_other section while unsupported global_other keys stay in raw fallback."
        ),
    )
    show_node_info = models.BooleanField(
        default=False,
        help_text=_(
            "Render Passwall2 node information in the managed global_other section."
        ),
    )
    packet_steering = models.BooleanField(
        default=False,
        help_text=_(
            "Render Passwall2 packet steering in the managed global_other section while unsupported global_other keys stay in raw fallback."
        ),
    )
    accept_icmp = models.BooleanField(
        default=False,
        help_text=_(
            "Render Passwall2 accept_icmp in the managed global_forwarding section while other forwarding defaults stay fixed or in explicit fallback paths."
        ),
    )
    tcp_proxy_way = models.CharField(
        max_length=16,
        choices=TCP_PROXY_WAY_CHOICES,
        default="redirect",
    )
    ipv6_tproxy = models.BooleanField(default=False)
    prefer_nft = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    raw_sections = models.JSONField(
        default=list,
        blank=True,
        help_text=_(
            "Unsupported Passwall2 sections preserved during import so the rendered file does not drop them."
        ),
    )
    last_imported_uci = models.TextField(
        blank=True,
        help_text=_(
            "Legacy review fallback retained only for older imports without snapshot history. New imports use append-only snapshots instead."
        ),
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Passwall2 profile")
        verbose_name_plural = _("Passwall2 profiles")
        ordering = ("device__name",)

    def __str__(self):
        return f"{self.device.name} Passwall2"

    def get_admin_url(self):
        return reverse(
            "admin:openwisp_vpn_plugin_passwall2profile_change",
            args=[self.pk],
        )

    @property
    def is_management_enabled(self):
        return self.management_mode in {
            MANAGEMENT_MODE_STAGED,
            MANAGEMENT_MODE_LIVE,
        }

    @property
    def publishes_to_live_path(self):
        return self.management_mode == MANAGEMENT_MODE_LIVE

    @property
    def target_path(self):
        if self.publishes_to_live_path:
            return PASSWALL2_TEMPLATE_PATH
        return PASSWALL2_STAGING_TEMPLATE_PATH

    @property
    def management_mode_label(self):
        return self.get_management_mode_display()

    @property
    def preserved_singleton_sections(self):
        return [
            section
            for section in self.raw_sections
            if section.get("type") in MANAGED_SINGLETON_SECTION_TYPES
        ]

    def _get_original_management_mode(self):
        if hasattr(self, "_original_management_mode"):
            return self._original_management_mode
        if not self.pk:
            return None
        return (
            type(self)
            .objects.filter(pk=self.pk)
            .values_list("management_mode", flat=True)
            .first()
        )

    def clean(self):
        super().clean()
        validate_raw_sections(self.raw_sections, "raw_sections")
        errors = {}
        transition = evaluate_management_mode_transition(
            requested_management_mode=self.management_mode,
            raw_sections=self.raw_sections,
            original_management_mode=self._get_original_management_mode(),
            has_unresolved_import_conflicts=(
                self.has_blocking_import_conflicts
                and not getattr(
                    self,
                    "_allow_acknowledged_import_conflicts",
                    False,
                )
            ),
            allow_acknowledged_import_conflicts=(
                getattr(
                    self,
                    "_allow_acknowledged_import_conflicts",
                    False,
                )
                or self.has_acknowledged_import_conflicts
            ),
        )
        for error in transition["blocked_errors"]:
            errors.setdefault(error["field"], []).append(error["message"])
        if transition.get("requires_live_confirmation") and not getattr(
            self,
            "_confirm_live_takeover",
            False,
        ):
            errors.setdefault("management_mode", []).append(
                transition["live_confirmation_message"]
            )
        publication = evaluate_profile_publication_requirements(
            profile_is_enabled=self.enabled,
            has_main_node=bool(self.main_node_id),
            main_node_belongs_to_profile=(
                not self.main_node_id
                or not self.main_node
                or self.main_node.profile_id == self.pk
            ),
            main_node_is_enabled=(
                not self.main_node_id or not self.main_node or self.main_node.enabled
            ),
        )
        for error in publication["blocked_errors"]:
            errors.setdefault(error["field"], []).append(error["message"])
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        try:
            self.full_clean()
            result = super().save(*args, **kwargs)
            self._original_management_mode = self.management_mode
            return result
        finally:
            if hasattr(self, "_confirm_live_takeover"):
                self._confirm_live_takeover = False

    @property
    def rendered_config(self):
        return render_passwall2_profile(self)

    @property
    def imported_config_diff(self):
        imported_review_text = self.imported_review_uci
        if not imported_review_text:
            return ""
        return build_text_diff(
            imported_review_text,
            redact_uci_text(self.rendered_config)["text"],
            from_label="imported /etc/config/passwall2",
            to_label="rendered Passwall2 draft (redacted review)",
        )

    @property
    def latest_import_snapshot(self):
        if not self.pk:
            return None
        return self.import_snapshots.order_by("-created", "-pk").first()

    @property
    def imported_review_uci(self):
        snapshot = self.latest_import_snapshot
        if snapshot is not None:
            return snapshot.redacted_uci
        return redact_uci_text(self.last_imported_uci)["text"]

    @property
    def latest_import_unresolved_conflicts(self):
        snapshot = self.latest_import_snapshot
        if snapshot is None:
            return []
        return snapshot.unresolved_conflicts

    @property
    def has_unresolved_import_conflicts(self):
        snapshot = self.latest_import_snapshot
        if snapshot is None:
            return False
        return snapshot.has_unresolved_conflicts or has_unresolved_import_conflicts(
            snapshot.unresolved_conflicts
        )

    @property
    def has_blocking_import_conflicts(self):
        snapshot = self.latest_import_snapshot
        if snapshot is None:
            return False
        return snapshot.blocks_staged_or_live_management

    @property
    def has_acknowledged_import_conflicts(self):
        snapshot = self.latest_import_snapshot
        if snapshot is None:
            return False
        return (
            snapshot.stores_unresolved_conflicts
            and snapshot.conflict_resolution_state
            == snapshot.CONFLICT_STATE_ACKNOWLEDGED
        )

    @property
    def shared_baseline_eligibility(self):
        snapshot = self.latest_import_snapshot
        return evaluate_shared_baseline_eligibility(
            latest_import_snapshot_contains_sensitive_values=bool(
                snapshot and snapshot.contains_sensitive_values
            ),
            latest_import_snapshot_has_unresolved_conflicts=bool(
                snapshot and snapshot.stores_unresolved_conflicts
            ),
            legacy_import_review_fallback_without_snapshot=bool(
                self.last_imported_uci and snapshot is None
            ),
            raw_sections=self.raw_sections,
            latest_import_unresolved_conflicts=self.latest_import_unresolved_conflicts,
        )

    def get_nodes_for_render(self):
        if not self.pk:
            return []
        return self.nodes.filter(enabled=True).order_by("sort_order", "name")

    def get_subscriptions_for_render(self):
        if not self.pk:
            return []
        return self.subscriptions.filter(enabled=True).order_by("sort_order", "name")

    def get_socks_services_for_render(self):
        if not self.pk:
            return []
        return self.socks_services.order_by("sort_order", "name", "uci_name")

    @property
    def latest_package_status_snapshot(self):
        if not self.pk:
            return None
        return (
            self.package_status_snapshots.select_related("command")
            .order_by("-created", "-pk")
            .first()
        )

    @property
    def latest_successful_package_status_snapshot(self):
        if not self.pk:
            return None
        return (
            self.package_status_snapshots.select_related("command")
            .filter(command__status="success")
            .order_by("-created", "-pk")
            .first()
        )

    @property
    def latest_package_upgrade_audit(self):
        if not self.pk:
            return None
        return (
            self.package_upgrade_operations.select_related("command")
            .order_by("-created", "-pk")
            .first()
        )


class Passwall2ImportSnapshot(models.Model):
    CONFLICT_STATE_CLEAN = "clean"
    CONFLICT_STATE_UNACKNOWLEDGED = "unacknowledged"
    CONFLICT_STATE_ACKNOWLEDGED = "acknowledged"
    CONFLICT_RESOLUTION_STATE_CHOICES = (
        (CONFLICT_STATE_CLEAN, _("No unresolved conflicts")),
        (CONFLICT_STATE_UNACKNOWLEDGED, _("Unacknowledged conflicts")),
        (CONFLICT_STATE_ACKNOWLEDGED, _("Acknowledged conflicts")),
    )

    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="import_snapshots",
    )
    source = models.CharField(
        max_length=32,
        default="manual_admin_import",
        help_text=_("How this imported router snapshot was captured."),
    )
    imported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who triggered the import, when available."),
    )
    raw_uci = models.TextField(
        help_text=_(
            "Sensitive imported router state retained as append-only history. "
            "Do not expose this outside the protected admin workflow."
        )
    )
    redacted_uci = models.TextField(
        blank=True,
        help_text=_("Redacted imported UCI used for review-safe diffs and previews."),
    )
    contains_sensitive_values = models.BooleanField(
        default=False,
        help_text=_("Indicates whether redaction detected sensitive imported values."),
    )
    secret_markers = models.JSONField(
        default=list,
        blank=True,
        help_text=_("Detected secret classes from the imported UCI."),
    )
    reconcile_summary = models.JSONField(
        default=dict,
        blank=True,
        help_text=_("Reviewable summary of reconcile actions taken during import."),
    )
    notices = models.JSONField(
        default=list,
        blank=True,
        help_text=_("Structured safety notices raised during import and reconcile."),
    )
    has_unresolved_conflicts = models.BooleanField(
        default=False,
        help_text=_(
            "Indicates whether the latest stored import still has unresolved conflicts that block staged/live management."
        ),
    )
    unresolved_conflicts = models.JSONField(
        default=list,
        blank=True,
        help_text=_(
            "Machine-readable unresolved import conflicts captured for review-safe admin visibility and staged/live safety gating."
        ),
    )
    conflict_resolution_state = models.CharField(
        max_length=32,
        choices=CONFLICT_RESOLUTION_STATE_CHOICES,
        default=CONFLICT_STATE_CLEAN,
        help_text=_(
            "Explicit latest-snapshot conflict state used by admin review and staged/live gating."
        ),
    )
    conflict_acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_(
            "Admin user who acknowledged the latest stored unresolved import conflicts."
        ),
    )
    conflict_acknowledged_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_(
            "When the latest stored unresolved import conflicts were acknowledged."
        ),
    )
    conflict_acknowledgement_reason = models.TextField(
        blank=True,
        help_text=_(
            "Required admin reason describing why the latest unresolved import conflicts were accepted for the current narrow workflow."
        ),
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Passwall2 import snapshot")
        verbose_name_plural = _("Passwall2 import snapshots")
        ordering = ("-created", "-pk")

    def __str__(self):
        return _("%(device)s import at %(created)s") % {
            "device": self.profile.device.name,
            "created": self.created,
        }

    @property
    def stores_unresolved_conflicts(self):
        return self.has_unresolved_conflicts or has_unresolved_import_conflicts(
            self.unresolved_conflicts
        )

    @property
    def blocks_staged_or_live_management(self):
        return (
            self.stores_unresolved_conflicts
            and self.conflict_resolution_state == self.CONFLICT_STATE_UNACKNOWLEDGED
        )

    def clean(self):
        super().clean()
        errors = {}
        if self.stores_unresolved_conflicts:
            if self.conflict_resolution_state == self.CONFLICT_STATE_CLEAN:
                errors.setdefault("conflict_resolution_state", []).append(
                    _(
                        "Snapshots with unresolved conflicts must stay unacknowledged or acknowledged explicitly."
                    )
                )
            if self.conflict_resolution_state == self.CONFLICT_STATE_ACKNOWLEDGED:
                if not self.conflict_acknowledged_by_id:
                    errors.setdefault("conflict_acknowledged_by", []).append(
                        _(
                            "Record which admin acknowledged the latest import conflicts."
                        )
                    )
                if not self.conflict_acknowledged_at:
                    errors.setdefault("conflict_acknowledged_at", []).append(
                        _("Record when the latest import conflicts were acknowledged.")
                    )
                if not (self.conflict_acknowledgement_reason or "").strip():
                    errors.setdefault("conflict_acknowledgement_reason", []).append(
                        _(
                            "Provide a reason before acknowledging the latest import conflicts."
                        )
                    )
            else:
                if self.conflict_acknowledged_by_id:
                    errors.setdefault("conflict_acknowledged_by", []).append(
                        _(
                            "Only acknowledged conflict snapshots may store acknowledgement actors."
                        )
                    )
                if self.conflict_acknowledged_at:
                    errors.setdefault("conflict_acknowledged_at", []).append(
                        _(
                            "Only acknowledged conflict snapshots may store acknowledgement time."
                        )
                    )
                if self.conflict_acknowledgement_reason:
                    errors.setdefault("conflict_acknowledgement_reason", []).append(
                        _(
                            "Only acknowledged conflict snapshots may store acknowledgement reasons."
                        )
                    )
        else:
            if self.conflict_resolution_state != self.CONFLICT_STATE_CLEAN:
                errors.setdefault("conflict_resolution_state", []).append(
                    _(
                        "Snapshots without unresolved conflicts must stay in the clean state."
                    )
                )
            if self.conflict_acknowledged_by_id:
                errors.setdefault("conflict_acknowledged_by", []).append(
                    _(
                        "Only snapshots with unresolved conflicts can store acknowledgement actors."
                    )
                )
            if self.conflict_acknowledged_at:
                errors.setdefault("conflict_acknowledged_at", []).append(
                    _(
                        "Only snapshots with unresolved conflicts can store acknowledgement time."
                    )
                )
            if self.conflict_acknowledgement_reason:
                errors.setdefault("conflict_acknowledgement_reason", []).append(
                    _(
                        "Only snapshots with unresolved conflicts can store acknowledgement reasons."
                    )
                )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def acknowledge_conflicts(self, *, actor, reason):
        latest_snapshot = self.profile.latest_import_snapshot
        if latest_snapshot is None or latest_snapshot.pk != self.pk:
            raise ValidationError(
                _(
                    "Only the latest import snapshot may acknowledge stored import conflicts."
                )
            )
        if not self.stores_unresolved_conflicts:
            raise ValidationError(
                _(
                    "Only import snapshots with unresolved conflicts may be acknowledged."
                )
            )
        if (
            not actor
            or not getattr(actor, "pk", None)
            or not getattr(actor, "is_staff", False)
        ):
            raise ValidationError(
                _(
                    "A staff admin user is required to acknowledge the latest import conflicts."
                )
            )
        reason = (reason or "").strip()
        if not reason:
            raise ValidationError(
                _("Provide a reason before acknowledging the latest import conflicts.")
            )
        self.conflict_resolution_state = self.CONFLICT_STATE_ACKNOWLEDGED
        self.conflict_acknowledged_by = actor
        self.conflict_acknowledged_at = timezone.now()
        self.conflict_acknowledgement_reason = reason
        self.save(
            update_fields=(
                "conflict_resolution_state",
                "conflict_acknowledged_by",
                "conflict_acknowledged_at",
                "conflict_acknowledgement_reason",
            )
        )


class Passwall2ProfileRequest(models.Model):
    REQUEST_TYPE_STAGED = MANAGEMENT_MODE_STAGED
    REQUEST_TYPE_LIVE = MANAGEMENT_MODE_LIVE
    REQUEST_TYPE_CHOICES = (
        (REQUEST_TYPE_STAGED, _("Staged")),
        (REQUEST_TYPE_LIVE, _("Live")),
    )

    STATUS_ACCEPTED = "accepted"
    STATUS_BLOCKED = "blocked"
    STATUS_CHOICES = (
        (STATUS_ACCEPTED, _("Accepted")),
        (STATUS_BLOCKED, _("Blocked")),
    )

    PROFILE_STATE_SNAPSHOT_FIELDS = {
        "enabled",
        "has_blocking_import_conflicts",
        "has_unresolved_import_conflicts",
        "latest_import_conflict_resolution_state",
        "latest_import_snapshot_id",
        "main_node_id",
        "main_node_is_enabled",
        "management_mode",
        "publish_target",
        "publishes_to_live_path",
        "raw_section_types",
        "rendered_config_sha256",
    }
    GATE_OUTCOME_SNAPSHOT_FIELDS = {
        "blocked_errors",
        "codes",
        "config_refresh",
        "is_blocked",
        "lifecycle_gate_outcome",
        "operator_actions",
        "profile_publication",
        "requested_management_mode",
        "transition",
    }
    CONFIG_REFRESH_FIELDS = {"allowed", "reason"}

    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="request_records",
    )
    request_type = models.CharField(max_length=16, choices=REQUEST_TYPE_CHOICES)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who created the device-scoped staged/live request."),
    )
    profile_state_snapshot = models.JSONField(
        default=dict,
        blank=True,
        help_text=_(
            "Current device profile state captured when the request record was created."
        ),
    )
    gate_outcome_snapshot = models.JSONField(
        default=dict,
        blank=True,
        help_text=_(
            "Structured result of the existing device-level safety checks at request creation time."
        ),
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Passwall2 profile request")
        verbose_name_plural = _("Passwall2 profile requests")
        ordering = ("-created", "-pk")

    def __str__(self):
        return _("%(device)s %(request_type)s request at %(created)s") % {
            "device": self.profile.device.name,
            "request_type": self.request_type,
            "created": self.created,
        }

    def clean(self):
        super().clean()
        errors = {}
        profile_state_snapshot = make_json_safe(self.profile_state_snapshot or {})
        gate_outcome_snapshot = make_json_safe(self.gate_outcome_snapshot or {})

        if set(profile_state_snapshot.keys()) != self.PROFILE_STATE_SNAPSHOT_FIELDS:
            errors.setdefault("profile_state_snapshot", []).append(
                _(
                    "Store exactly the expected current profile state snapshot fields for each request record."
                )
            )
        if set(gate_outcome_snapshot.keys()) != self.GATE_OUTCOME_SNAPSHOT_FIELDS:
            errors.setdefault("gate_outcome_snapshot", []).append(
                _(
                    "Store exactly the expected device-level gate outcome snapshot fields for each request record."
                )
            )
        requested_management_mode = gate_outcome_snapshot.get(
            "requested_management_mode"
        )
        config_refresh = make_json_safe(gate_outcome_snapshot.get("config_refresh", {}))
        lifecycle_gate_outcome = make_json_safe(
            gate_outcome_snapshot.get("lifecycle_gate_outcome", {})
        )
        if requested_management_mode and requested_management_mode != self.request_type:
            errors.setdefault("gate_outcome_snapshot", []).append(
                _(
                    "Request gate snapshots must record the same requested management mode as the request type."
                )
            )
        is_blocked = bool(gate_outcome_snapshot.get("is_blocked"))
        if self.status == self.STATUS_BLOCKED and not is_blocked:
            errors.setdefault("status", []).append(
                _("Blocked request records must store a blocked gate outcome snapshot.")
            )
        if self.status == self.STATUS_ACCEPTED and is_blocked:
            errors.setdefault("status", []).append(
                _(
                    "Accepted request records must not store a blocked gate outcome snapshot."
                )
            )
        if self.status == self.STATUS_ACCEPTED and gate_outcome_snapshot.get(
            "blocked_errors"
        ):
            errors.setdefault("gate_outcome_snapshot", []).append(
                _(
                    "Accepted request records must not store blocked gate errors in the request snapshot."
                )
            )
        if self.status == self.STATUS_ACCEPTED and gate_outcome_snapshot.get("codes"):
            errors.setdefault("gate_outcome_snapshot", []).append(
                _(
                    "Accepted request records must not store blocked gate codes in the request snapshot."
                )
            )
        if self.status == self.STATUS_ACCEPTED and not config_refresh:
            errors.setdefault("gate_outcome_snapshot", []).append(
                _(
                    "Accepted request records must store config refresh evidence in the gate outcome snapshot."
                )
            )
        if self.status == self.STATUS_ACCEPTED and not lifecycle_gate_outcome:
            errors.setdefault("gate_outcome_snapshot", []).append(
                _(
                    "Accepted request records must store lifecycle gate details in the gate outcome snapshot."
                )
            )
        _validate_request_config_refresh_snapshot(
            gate_outcome_snapshot,
            request_type=self.request_type,
            request_status=self.status,
            errors=errors,
        )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError(
                _(
                    "Passwall2 profile request records are append-only and cannot be updated."
                )
            )
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2ProfileApplyJob(models.Model):
    STATUS_PENDING = "pending"
    STATUS_RUNNING = "running"
    STATUS_APPLIED = "applied"
    STATUS_BLOCKED = "blocked"
    STATUS_CHOICES = (
        (STATUS_PENDING, _("Pending")),
        (STATUS_RUNNING, _("Running")),
        (STATUS_APPLIED, _("Applied")),
        (STATUS_BLOCKED, _("Blocked")),
    )

    request = models.OneToOneField(
        Passwall2ProfileRequest,
        on_delete=models.CASCADE,
        related_name="apply_job",
        help_text=_("Accepted staged request that this per-device apply job executes."),
    )
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who created the staged apply job."),
    )
    executed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who triggered the staged apply execution."),
    )
    status_message = models.TextField(
        blank=True,
        default="",
        help_text=_("Latest operator-facing status detail for this staged apply job."),
    )
    status_context = models.JSONField(
        default=dict,
        blank=True,
        help_text=_(
            "Structured execution details captured for auditing and status reporting."
        ),
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Passwall2 profile apply job")
        verbose_name_plural = _("Passwall2 profile apply jobs")
        ordering = ("-created", "-pk")

    def __str__(self):
        return _("%(device)s apply job %(status)s") % {
            "device": self.request.profile.device.name,
            "status": self.status,
        }

    def clean(self):
        super().clean()
        errors = {}
        status_context = make_json_safe(self.status_context or {})
        request_record = getattr(self, "request", None)

        if self.pk:
            original_request_id = (
                type(self)
                .objects.filter(pk=self.pk)
                .values_list("request_id", flat=True)
                .first()
            )
            if original_request_id and original_request_id != self.request_id:
                errors.setdefault("request", []).append(
                    _("Apply job request links are immutable once created.")
                )

        if request_record is None:
            errors.setdefault("request", []).append(
                _("Apply jobs must be linked to exactly one request record.")
            )
        else:
            if request_record.request_type != request_record.REQUEST_TYPE_STAGED:
                errors.setdefault("request", []).append(
                    _("Apply jobs currently support accepted staged requests only.")
                )
            if request_record.status != request_record.STATUS_ACCEPTED:
                errors.setdefault("request", []).append(
                    _("Apply jobs require an accepted request record.")
                )
            if request_record.gate_outcome_snapshot.get("is_blocked"):
                errors.setdefault("request", []).append(
                    _(
                        "Apply jobs cannot attach to requests whose stored gate outcome is blocked."
                    )
                )

        if self.status == self.STATUS_PENDING:
            if self.started_at:
                errors.setdefault("started_at", []).append(
                    _("Pending apply jobs cannot have a started timestamp.")
                )
            if self.completed_at:
                errors.setdefault("completed_at", []).append(
                    _("Pending apply jobs cannot have a completed timestamp.")
                )
            if self.executed_by_id:
                errors.setdefault("executed_by", []).append(
                    _("Pending apply jobs cannot store an execution actor.")
                )
        elif self.status == self.STATUS_RUNNING:
            if not self.started_at:
                errors.setdefault("started_at", []).append(
                    _("Running apply jobs must store a started timestamp.")
                )
            if self.completed_at:
                errors.setdefault("completed_at", []).append(
                    _("Running apply jobs cannot have a completed timestamp.")
                )
        elif self.status in {self.STATUS_APPLIED, self.STATUS_BLOCKED}:
            if not self.started_at:
                errors.setdefault("started_at", []).append(
                    _("Completed apply jobs must store the execution start timestamp.")
                )
            if not self.completed_at:
                errors.setdefault("completed_at", []).append(
                    _("Completed apply jobs must store a completed timestamp.")
                )

        if (
            self.started_at
            and self.completed_at
            and self.completed_at < self.started_at
        ):
            errors.setdefault("completed_at", []).append(
                _("Completed time cannot be earlier than the start time.")
            )

        if status_context != (self.status_context or {}):
            self.status_context = status_context

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2ProfileRolloutJob(models.Model):
    STATUS_PENDING = "pending"
    STATUS_RUNNING = "running"
    STATUS_HALTED = "halted"
    STATUS_COMPLETED = "completed"
    STATUS_BLOCKED = "blocked"
    STATUS_ERROR = "error"
    STATUS_CHOICES = (
        (STATUS_PENDING, _("Pending")),
        (STATUS_RUNNING, _("Running")),
        (STATUS_HALTED, _("Halted")),
        (STATUS_COMPLETED, _("Completed")),
        (STATUS_BLOCKED, _("Blocked")),
        (STATUS_ERROR, _("Error")),
    )

    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who created the rollout job."),
    )
    executed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who last triggered rollout execution or resume."),
    )
    halted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who requested the latest rollout halt, when available."),
    )
    halt_requested = models.BooleanField(
        default=False,
        help_text=_(
            "Operator-controlled halt flag. Execution stops before the next pending device job."
        ),
    )
    status_message = models.TextField(
        blank=True,
        default="",
        help_text=_("Latest operator-facing status detail for this rollout job."),
    )
    status_context = models.JSONField(
        default=dict,
        blank=True,
        help_text=_(
            "Structured rollout execution details captured for auditing and resume decisions."
        ),
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Passwall2 profile rollout job")
        verbose_name_plural = _("Passwall2 profile rollout jobs")
        ordering = ("-created", "-pk")

    def __str__(self):
        return _("Rollout job %(pk)s %(status)s") % {
            "pk": self.pk or "new",
            "status": self.status,
        }

    def clean(self):
        super().clean()
        errors = {}
        status_context = make_json_safe(self.status_context or {})

        if self.status == self.STATUS_PENDING:
            if self.started_at:
                errors.setdefault("started_at", []).append(
                    _("Pending rollout jobs cannot have a started timestamp.")
                )
            if self.completed_at:
                errors.setdefault("completed_at", []).append(
                    _("Pending rollout jobs cannot have a completed timestamp.")
                )
            if self.executed_by_id:
                errors.setdefault("executed_by", []).append(
                    _("Pending rollout jobs cannot store an execution actor.")
                )
        elif self.status == self.STATUS_RUNNING:
            if not self.started_at:
                errors.setdefault("started_at", []).append(
                    _("Running rollout jobs must store a started timestamp.")
                )
            if self.completed_at:
                errors.setdefault("completed_at", []).append(
                    _("Running rollout jobs cannot have a completed timestamp.")
                )
        elif self.status == self.STATUS_HALTED:
            if not self.completed_at:
                errors.setdefault("completed_at", []).append(
                    _("Halted rollout jobs must store a completed timestamp.")
                )
            if not self.halt_requested:
                errors.setdefault("halt_requested", []).append(
                    _("Halted rollout jobs must keep halt_requested set.")
                )
        elif self.status in {
            self.STATUS_COMPLETED,
            self.STATUS_BLOCKED,
            self.STATUS_ERROR,
        }:
            if not self.started_at:
                errors.setdefault("started_at", []).append(
                    _("Finished rollout jobs must store a started timestamp.")
                )
            if not self.completed_at:
                errors.setdefault("completed_at", []).append(
                    _("Finished rollout jobs must store a completed timestamp.")
                )
            if self.halt_requested:
                errors.setdefault("halt_requested", []).append(
                    _(
                        "Completed, blocked, or error rollout jobs cannot keep halt_requested set."
                    )
                )

        if (
            self.started_at
            and self.completed_at
            and self.completed_at < self.started_at
        ):
            errors.setdefault("completed_at", []).append(
                _("Completed time cannot be earlier than the start time.")
            )

        if status_context != (self.status_context or {}):
            self.status_context = status_context

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2ProfileRolloutResult(models.Model):
    STATUS_PENDING = "pending"
    STATUS_RUNNING = "running"
    STATUS_APPLIED = "applied"
    STATUS_BLOCKED = "blocked"
    STATUS_ERROR = "error"
    STATUS_CHOICES = (
        (STATUS_PENDING, _("Pending")),
        (STATUS_RUNNING, _("Running")),
        (STATUS_APPLIED, _("Applied")),
        (STATUS_BLOCKED, _("Blocked")),
        (STATUS_ERROR, _("Error")),
    )

    rollout_job = models.ForeignKey(
        Passwall2ProfileRolloutJob,
        on_delete=models.CASCADE,
        related_name="results",
    )
    apply_job = models.OneToOneField(
        Passwall2ProfileApplyJob,
        on_delete=models.PROTECT,
        related_name="rollout_result",
        help_text=_("Explicit staged apply job that this rollout result tracks."),
    )
    position = models.PositiveIntegerField(
        help_text=_("Caller-supplied rollout order for the explicit staged apply job."),
    )
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
    )
    status_message = models.TextField(
        blank=True,
        default="",
        help_text=_("Latest operator-facing status detail for this rollout result."),
    )
    status_context = models.JSONField(
        default=dict,
        blank=True,
        help_text=_(
            "Structured per-device rollout result details captured for auditing and resume decisions."
        ),
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Passwall2 profile rollout result")
        verbose_name_plural = _("Passwall2 profile rollout results")
        ordering = ("position", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("rollout_job", "position"),
                name="unique_passwall2_rollout_job_position",
            ),
        ]

    def __str__(self):
        return _("%(device)s rollout result %(status)s") % {
            "device": self.apply_job.request.profile.device.name,
            "status": self.status,
        }

    def clean(self):
        super().clean()
        errors = {}
        status_context = make_json_safe(self.status_context or {})
        apply_job = getattr(self, "apply_job", None)

        if apply_job is None:
            errors.setdefault("apply_job", []).append(
                _("Rollout results must link to exactly one staged apply job.")
            )
        else:
            if (
                apply_job.request.request_type
                != Passwall2ProfileRequest.REQUEST_TYPE_STAGED
            ):
                errors.setdefault("apply_job", []).append(
                    _("Rollout results currently support staged apply jobs only.")
                )
            if apply_job.request.status != Passwall2ProfileRequest.STATUS_ACCEPTED:
                errors.setdefault("apply_job", []).append(
                    _("Rollout results require apply jobs backed by accepted requests.")
                )
            if self.status == self.STATUS_PENDING and apply_job.status not in {
                Passwall2ProfileApplyJob.STATUS_PENDING,
                Passwall2ProfileApplyJob.STATUS_BLOCKED,
            }:
                errors.setdefault("apply_job", []).append(
                    _(
                        "Pending rollout results require apply jobs that are pending or blocked for retry."
                    )
                )
            elif self.status == self.STATUS_RUNNING and apply_job.status not in {
                Passwall2ProfileApplyJob.STATUS_PENDING,
                Passwall2ProfileApplyJob.STATUS_BLOCKED,
                Passwall2ProfileApplyJob.STATUS_RUNNING,
            }:
                errors.setdefault("apply_job", []).append(
                    _(
                        "Running rollout results require apply jobs that are pending, blocked, or running."
                    )
                )
            elif (
                self.status == self.STATUS_APPLIED
                and apply_job.status != Passwall2ProfileApplyJob.STATUS_APPLIED
            ):
                errors.setdefault("apply_job", []).append(
                    _(
                        "Applied rollout results must store an apply job that completed as applied."
                    )
                )
            elif (
                self.status == self.STATUS_BLOCKED
                and apply_job.status != Passwall2ProfileApplyJob.STATUS_BLOCKED
            ):
                errors.setdefault("apply_job", []).append(
                    _(
                        "Blocked rollout results must store an apply job that is blocked for retry."
                    )
                )
            elif self.status == self.STATUS_ERROR and apply_job.status not in {
                Passwall2ProfileApplyJob.STATUS_PENDING,
                Passwall2ProfileApplyJob.STATUS_BLOCKED,
                Passwall2ProfileApplyJob.STATUS_APPLIED,
            }:
                errors.setdefault("apply_job", []).append(
                    _(
                        "Error rollout results must store an apply job in a recoverable or completed state."
                    )
                )

        if self.status == self.STATUS_PENDING:
            if self.started_at:
                errors.setdefault("started_at", []).append(
                    _("Pending rollout results cannot have a started timestamp.")
                )
            if self.completed_at:
                errors.setdefault("completed_at", []).append(
                    _("Pending rollout results cannot have a completed timestamp.")
                )
        elif self.status == self.STATUS_RUNNING:
            if not self.started_at:
                errors.setdefault("started_at", []).append(
                    _("Running rollout results must store a started timestamp.")
                )
            if self.completed_at:
                errors.setdefault("completed_at", []).append(
                    _("Running rollout results cannot have a completed timestamp.")
                )
        elif self.status in {
            self.STATUS_APPLIED,
            self.STATUS_BLOCKED,
            self.STATUS_ERROR,
        }:
            if not self.started_at:
                errors.setdefault("started_at", []).append(
                    _("Finished rollout results must store a started timestamp.")
                )
            if not self.completed_at:
                errors.setdefault("completed_at", []).append(
                    _("Finished rollout results must store a completed timestamp.")
                )

        if (
            self.started_at
            and self.completed_at
            and self.completed_at < self.started_at
        ):
            errors.setdefault("completed_at", []).append(
                _("Completed time cannot be earlier than the start time.")
            )

        if status_context != (self.status_context or {}):
            self.status_context = status_context

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2BaselineRevision(models.Model):
    TARGET_SCOPE_GLOBAL = "global"
    TARGET_SCOPE_ORGANIZATION = "organization"
    TARGET_SCOPE_CHOICES = (
        (TARGET_SCOPE_GLOBAL, _("Shared / global")),
        (TARGET_SCOPE_ORGANIZATION, _("Organization scoped")),
    )

    name = models.CharField(
        max_length=64,
        help_text=_(
            "Short operator label for the narrow shared baseline revision draft."
        ),
    )
    target_scope = models.CharField(
        max_length=32,
        choices=TARGET_SCOPE_CHOICES,
        default=TARGET_SCOPE_ORGANIZATION,
        help_text=_(
            "Fail-closed target scope for explicit-list draft materialization. "
            "Use organization scope unless wider shared/global use is intended explicitly."
        ),
    )
    organization = models.ForeignKey(
        "openwisp_users.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="passwall2_baseline_revisions",
        help_text=_(
            "Required only for organization-scoped baseline revisions. "
            "Shared/global revisions must leave this empty."
        ),
    )
    device_group = models.ForeignKey(
        get_model_name("config", "DeviceGroup"),
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="passwall2_baseline_revisions",
        help_text=_(
            "Optional explicit-list allow-list for target devices. "
            "Only caller-supplied profiles already pinned to this device group are allowed."
        ),
    )
    auto_detection_time = models.CharField(
        max_length=32,
        default=DEFAULT_AUTO_DETECTION_TIME,
        help_text=_(
            "Managed global_other.auto_detection_time value for the narrow baseline slice."
        ),
    )
    show_node_info = models.BooleanField(
        default=False,
        help_text=_(
            "Managed global_other.show_node_info value for the narrow baseline slice."
        ),
    )
    packet_steering = models.BooleanField(
        default=False,
        help_text=_(
            "Managed global_other.packet_steering value for the narrow baseline slice."
        ),
    )
    accept_icmp = models.BooleanField(
        default=False,
        help_text=_(
            "Managed global_forwarding.accept_icmp value for the narrow baseline slice."
        ),
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Passwall2 baseline revision")
        verbose_name_plural = _("Passwall2 baseline revisions")
        ordering = ("-created", "-pk")

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        errors = {}
        if self.target_scope == self.TARGET_SCOPE_ORGANIZATION:
            if not self.organization_id:
                errors.setdefault("organization", []).append(
                    _(
                        "Choose an organization before using organization-scoped baseline materialization."
                    )
                )
        elif self.organization_id:
            errors.setdefault("organization", []).append(
                _(
                    "Shared/global baseline revisions must not pin an organization target."
                )
            )
        if (
            self.device_group_id
            and self.target_scope == self.TARGET_SCOPE_ORGANIZATION
            and self.organization_id
            and self.device_group.organization_id != self.organization_id
        ):
            errors.setdefault("device_group", []).append(
                _(
                    "Organization-scoped baseline revisions may only pin a device group from the same organization."
                )
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2BaselineMaterializationAudit(models.Model):
    STATUS_BLOCKED = "blocked"
    STATUS_MATERIALIZED = "materialized"
    STATUS_CHOICES = (
        (STATUS_BLOCKED, _("Blocked")),
        (STATUS_MATERIALIZED, _("Materialized")),
    )
    SNAPSHOT_FIELDS = {
        "auto_detection_time",
        "show_node_info",
        "packet_steering",
        "accept_icmp",
    }

    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="baseline_materialization_audits",
    )
    baseline_revision = models.ForeignKey(
        Passwall2BaselineRevision,
        on_delete=models.CASCADE,
        related_name="materialization_audits",
    )
    created = models.DateTimeField(auto_now_add=True)
    attempted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who triggered the baseline draft attempt, when available."),
    )
    status = models.CharField(max_length=16, choices=STATUS_CHOICES)
    baseline_payload = models.JSONField(
        default=dict,
        blank=True,
        help_text=_(
            "Snapshot of the narrow four-field baseline payload used for this attempt."
        ),
    )
    materialized_fields = models.JSONField(
        default=list,
        blank=True,
        help_text=_(
            "Baseline fields written into the device draft during this attempt."
        ),
    )
    blocked_codes = models.JSONField(
        default=list,
        blank=True,
        help_text=_("Machine-readable block codes recorded for blocked attempts."),
    )
    management_mode_before = models.CharField(
        max_length=16,
        choices=MANAGEMENT_MODE_CHOICES,
        help_text=_("Profile management mode before the baseline draft attempt."),
    )
    management_mode_after = models.CharField(
        max_length=16,
        choices=MANAGEMENT_MODE_CHOICES,
        help_text=_("Profile management mode after the baseline draft attempt."),
    )

    class Meta:
        verbose_name = _("Passwall2 baseline materialization audit")
        verbose_name_plural = _("Passwall2 baseline materialization audits")
        ordering = ("-created", "-pk")

    def __str__(self):
        return _("%(device)s baseline %(status)s at %(created)s") % {
            "device": self.profile.device.name,
            "status": self.status,
            "created": self.created,
        }

    def clean(self):
        super().clean()
        errors = {}
        if set(self.baseline_payload.keys()) != self.SNAPSHOT_FIELDS:
            errors.setdefault("baseline_payload", []).append(
                _(
                    "Store exactly the narrow four-field baseline payload snapshot for each audit entry."
                )
            )
        if self.status == self.STATUS_BLOCKED and self.materialized_fields:
            errors.setdefault("materialized_fields", []).append(
                _("Blocked audit entries must not record materialized fields.")
            )
        if self.status == self.STATUS_BLOCKED and not self.blocked_codes:
            errors.setdefault("blocked_codes", []).append(
                _("Blocked audit entries must record at least one blocked code.")
            )
        if self.status == self.STATUS_BLOCKED:
            if self.management_mode_before != self.management_mode_after:
                errors.setdefault("management_mode_after", []).append(
                    _("Blocked audit entries must not change management mode.")
                )
        if self.status == self.STATUS_MATERIALIZED and self.blocked_codes:
            errors.setdefault("blocked_codes", []).append(
                _("Materialized audit entries must not record blocked codes.")
            )
        if self.status == self.STATUS_MATERIALIZED:
            if set(self.materialized_fields) != self.SNAPSHOT_FIELDS:
                errors.setdefault("materialized_fields", []).append(
                    _(
                        "Materialized audit entries must record exactly the narrow four materialized fields."
                    )
                )
            if self.management_mode_after != MANAGEMENT_MODE_DISABLED:
                errors.setdefault("management_mode_after", []).append(
                    _(
                        "Materialized audit entries must end in disabled draft-only management mode."
                    )
                )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError(
                _(
                    "Passwall2 baseline materialization audit entries are append-only and cannot be updated."
                )
            )
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2ProfileRecoveryRecord(models.Model):
    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="recovery_records",
    )
    request = models.OneToOneField(
        Passwall2ProfileRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recovery_record",
        help_text=_(
            "Accepted staged request linked to this append-only recovery provenance record."
        ),
    )
    apply_job = models.OneToOneField(
        Passwall2ProfileApplyJob,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recovery_record",
        help_text=_(
            "Per-device staged apply job linked to this append-only recovery provenance record."
        ),
    )
    created = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who triggered the successful staged apply, when available."),
    )
    management_mode_before = models.CharField(
        max_length=16,
        choices=MANAGEMENT_MODE_CHOICES,
        help_text=_("Profile management mode before staged apply succeeded."),
    )
    target_path_before = models.CharField(
        max_length=255,
        blank=True,
        help_text=_("Rendered target path implied by the pre-apply management mode."),
    )
    rendered_config_hash_before = models.CharField(
        max_length=64,
        blank=True,
        help_text=_(
            "SHA-256 of the rendered config captured before staged apply, without storing raw rendered history."
        ),
    )
    known_good_source_reference = models.CharField(
        max_length=255,
        blank=True,
        help_text=_(
            "Optional reference to a known-good recovery source without exposing raw secret-bearing content."
        ),
    )
    latest_import_snapshot = models.ForeignKey(
        Passwall2ImportSnapshot,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recovery_records",
        help_text=_(
            "Latest import snapshot available at apply time, when restricted history exists."
        ),
    )
    recovery_source_summary = models.TextField(
        blank=True,
        help_text=_(
            "Minimal operator-facing recovery provenance summary without raw imported secrets."
        ),
    )

    class Meta:
        verbose_name = _("Passwall2 profile recovery record")
        verbose_name_plural = _("Passwall2 profile recovery records")
        ordering = ("-created", "-pk")

    def __str__(self):
        return _("%(device)s recovery record at %(created)s") % {
            "device": self.profile.device.name,
            "created": self.created,
        }

    @property
    def rollout_result(self):
        if not self.apply_job_id:
            return None
        return getattr(self.apply_job, "rollout_result", None)

    @property
    def rollout_job(self):
        rollout_result = self.rollout_result
        if rollout_result is None:
            return None
        return rollout_result.rollout_job

    def clean(self):
        super().clean()
        errors = {}
        if not self.request_id and not self.apply_job_id:
            errors.setdefault("request", []).append(
                _(
                    "Recovery records must link to at least one staged request or apply job provenance source."
                )
            )
        if self.request_id and self.request.profile_id != self.profile_id:
            errors.setdefault("request", []).append(
                _("Recovery record requests must belong to the same profile.")
            )
        if self.apply_job_id and self.apply_job.request.profile_id != self.profile_id:
            errors.setdefault("apply_job", []).append(
                _("Recovery record apply jobs must belong to the same profile.")
            )
        if (
            self.request_id
            and self.apply_job_id
            and self.apply_job.request_id != self.request_id
        ):
            errors.setdefault("apply_job", []).append(
                _(
                    "Recovery record apply jobs must point to the same request stored on the record."
                )
            )
        if (
            self.latest_import_snapshot_id
            and self.latest_import_snapshot.profile_id != self.profile_id
        ):
            errors.setdefault("latest_import_snapshot", []).append(
                _("Recovery record import snapshots must belong to the same profile.")
            )
        if self.pk:
            errors.setdefault("__all__", []).append(
                _(
                    "Passwall2 profile recovery records are append-only and cannot be updated."
                )
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2RouterConfigImportOperation(models.Model):
    COMMAND_TYPE_CUSTOM = "custom"
    STATUS_PENDING = "pending"
    STATUS_IMPORTED = "imported"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = (
        (STATUS_PENDING, _("Pending")),
        (STATUS_IMPORTED, _("Imported")),
        (STATUS_FAILED, _("Failed")),
    )

    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="router_config_import_operations",
    )
    command = models.OneToOneField(
        get_model_name("connection", "Command"),
        on_delete=models.CASCADE,
        related_name="passwall2_router_config_import_operation",
        help_text=_(
            "Underlying OpenWISP connection command that fetches the live Passwall2 config from the router."
        ),
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who requested the live router config import."),
    )
    import_snapshot = models.ForeignKey(
        "openwisp_vpn_plugin.Passwall2ImportSnapshot",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_(
            "Import snapshot created after the router command completed and the fetched config was imported."
        ),
    )
    source_path = models.CharField(
        max_length=255,
        default=PASSWALL2_TEMPLATE_PATH,
        help_text=_(
            "Router path that this operation reads before importing into draft mode."
        ),
    )
    command_text = models.TextField(
        help_text=_(
            "Fixed router-side shell command stored for live config import review."
        )
    )
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        help_text=_("Processing state of this router-backed import workflow."),
    )
    status_message = models.TextField(
        blank=True,
        help_text=_("Latest operator-facing processing detail for this router import."),
    )
    warnings = models.JSONField(
        default=list,
        blank=True,
        help_text=_(
            "Structured warning notices recorded after importing the fetched config."
        ),
    )
    operator_actions = models.JSONField(
        default=list,
        blank=True,
        help_text=_(
            "Structured operator actions recorded after importing the fetched config."
        ),
    )
    created = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_(
            "When this import operation finished processing the command result."
        ),
    )

    class Meta:
        verbose_name = _("Passwall2 router config import operation")
        verbose_name_plural = _("Passwall2 router config import operations")
        ordering = ("-created", "-pk")

    def __str__(self):
        return _("%(device)s router import at %(created)s") % {
            "device": self.profile.device.name,
            "created": self.created,
        }

    @property
    def command_status(self):
        if not self.command_id:
            return ""
        return self.command.status

    @property
    def command_output(self):
        if not self.command_id:
            return ""
        return self.command.output or ""

    @property
    def device_connection(self):
        if not self.command_id:
            return None
        return self.command.connection

    def clean(self):
        super().clean()
        errors = {}
        if (self.source_path or "").strip() != PASSWALL2_TEMPLATE_PATH:
            errors.setdefault("source_path", []).append(
                _("Only %(path)s may be fetched by the current router import workflow.")
                % {"path": PASSWALL2_TEMPLATE_PATH}
            )

        if self.status == self.STATUS_PENDING:
            if self.import_snapshot_id:
                errors.setdefault("import_snapshot", []).append(
                    _(
                        "Pending router imports cannot already point to an import snapshot."
                    )
                )
            if self.processed_at:
                errors.setdefault("processed_at", []).append(
                    _("Pending router imports cannot have a processed timestamp.")
                )
        elif self.status == self.STATUS_IMPORTED:
            if not self.import_snapshot_id:
                errors.setdefault("import_snapshot", []).append(
                    _(
                        "Imported router operations must point to the created import snapshot."
                    )
                )
            if not self.processed_at:
                errors.setdefault("processed_at", []).append(
                    _(
                        "Imported router operations must record when processing completed."
                    )
                )
        elif self.status == self.STATUS_FAILED:
            if self.import_snapshot_id:
                errors.setdefault("import_snapshot", []).append(
                    _("Failed router imports cannot point to an import snapshot.")
                )
            if not self.processed_at:
                errors.setdefault("processed_at", []).append(
                    _("Failed router imports must record when processing completed.")
                )

        if (
            self.import_snapshot_id
            and self.import_snapshot.profile_id != self.profile_id
        ):
            errors.setdefault("import_snapshot", []).append(
                _("Router import snapshots must belong to the same profile.")
            )

        command = getattr(self, "command", None)
        if command is None:
            errors.setdefault("command", []).append(
                _(
                    "Router config import operations must link to exactly one connection command."
                )
            )
        else:
            command_input = make_json_safe(command.input or {})
            if command.device_id != self.profile.device_id:
                errors.setdefault("command", []).append(
                    _(
                        "Router import commands must target the same device as the profile."
                    )
                )
            if (
                command.connection_id
                and command.connection.device_id != self.profile.device_id
            ):
                errors.setdefault("command", []).append(
                    _(
                        "Router import commands must use a device connection from the same device."
                    )
                )
            if command.type != self.COMMAND_TYPE_CUSTOM:
                errors.setdefault("command", []).append(
                    _(
                        "Router config import operations require a custom connection command."
                    )
                )
            if command_input.get("command") != self.command_text:
                errors.setdefault("command_text", []).append(
                    _(
                        "Router config import operations must store the same shell command text on the linked connection command."
                    )
                )

        if self.status == self.STATUS_IMPORTED and self.import_snapshot_id:
            if self.import_snapshot.source != PASSWALL2_ROUTER_CONFIG_IMPORT_SOURCE:
                errors.setdefault("import_snapshot", []).append(
                    _(
                        "Imported router operations must point to a snapshot captured from the router SSH import source."
                    )
                )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2PackageStatusSnapshot(models.Model):
    COMMAND_TYPE_CUSTOM = "custom"
    PACKAGE_MANAGER_CHOICES = ((PASSWALL2_PACKAGE_MANAGER_OPKG, _("OpenWrt opkg")),)

    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="package_status_snapshots",
    )
    command = models.OneToOneField(
        get_model_name("connection", "Command"),
        on_delete=models.CASCADE,
        related_name="passwall2_package_status_snapshot",
        help_text=_(
            "Underlying OpenWISP connection command that inspects router package versions."
        ),
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who requested the router package status refresh."),
    )
    package_manager = models.CharField(
        max_length=16,
        choices=PACKAGE_MANAGER_CHOICES,
        default=PASSWALL2_PACKAGE_MANAGER_OPKG,
        help_text=_("Router package manager used by this append-only status snapshot."),
    )
    target_packages = models.JSONField(
        default=list,
        blank=True,
        help_text=_("Ordered list of package names inspected in this status snapshot."),
    )
    command_text = models.TextField(
        help_text=_("Fixed router-side shell command stored for package status review.")
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Passwall2 package status snapshot")
        verbose_name_plural = _("Passwall2 package status snapshots")
        ordering = ("-created", "-pk")

    def __str__(self):
        return _("%(device)s package status at %(created)s") % {
            "device": self.profile.device.name,
            "created": self.created,
        }

    @property
    def command_status(self):
        if not self.command_id:
            return ""
        return self.command.status

    @property
    def command_output(self):
        if not self.command_id:
            return ""
        return self.command.output or ""

    @property
    def device_connection(self):
        if not self.command_id:
            return None
        return self.command.connection

    @property
    def installed_packages(self):
        packages = {}
        for line in (self.command_output or "").splitlines():
            if not line.startswith("INSTALLED|"):
                continue
            _, package_name, version = line.split("|", 2)
            packages[package_name] = version
        return packages

    @property
    def upgradable_packages(self):
        packages = {}
        for line in (self.command_output or "").splitlines():
            if not line.startswith("UPGRADABLE|"):
                continue
            _, package_name, current_version, new_version = line.split("|", 3)
            packages[package_name] = {
                "current_version": current_version,
                "new_version": new_version,
            }
        return packages

    @property
    def has_upgradable_packages(self):
        return any(
            package_versions.get("new_version") not in {"none", ""}
            for package_versions in self.upgradable_packages.values()
        )

    @property
    def upgradable_package_names(self):
        return [
            package_name
            for package_name, package_versions in self.upgradable_packages.items()
            if package_versions.get("new_version") not in {"none", ""}
        ]

    @property
    def is_stale(self):
        if not self.created:
            return False
        stale_after = timedelta(hours=PASSWALL2_PACKAGE_STATUS_STALE_AFTER_HOURS)
        return self.created <= timezone.now() - stale_after

    def clean(self):
        super().clean()
        errors = {}
        target_packages = self.target_packages or []
        if not isinstance(target_packages, list):
            errors.setdefault("target_packages", []).append(
                _("Store router package targets as an ordered JSON list.")
            )
        else:
            if not target_packages:
                errors.setdefault("target_packages", []).append(
                    _("Choose at least one package target for each status snapshot.")
                )
            if any(
                not isinstance(package_name, str) for package_name in target_packages
            ):
                errors.setdefault("target_packages", []).append(
                    _("Router package targets must be stored as strings.")
                )
            normalized_target_packages = [
                package_name.strip()
                for package_name in target_packages
                if isinstance(package_name, str)
            ]
            if any(not package_name for package_name in normalized_target_packages):
                errors.setdefault("target_packages", []).append(
                    _("Router package targets cannot contain blank package names.")
                )
            if len(normalized_target_packages) != len(set(normalized_target_packages)):
                errors.setdefault("target_packages", []).append(
                    _("Router package targets must not contain duplicates.")
                )
            unsupported_packages = sorted(
                set(normalized_target_packages)
                - set(PASSWALL2_PACKAGE_UPGRADE_TARGET_PACKAGES)
            )
            if unsupported_packages:
                errors.setdefault("target_packages", []).append(
                    _(
                        "Only the supported Passwall2/Xray/sing-box package targets may be inspected."
                    )
                )
            if normalized_target_packages != target_packages:
                self.target_packages = normalized_target_packages

        if self.package_manager != PASSWALL2_PACKAGE_MANAGER_OPKG:
            errors.setdefault("package_manager", []).append(
                _("Only OpenWrt opkg package inspection is currently supported.")
            )

        if not self.command_text.strip():
            errors.setdefault("command_text", []).append(
                _(
                    "Store the fixed shell command used for this package status snapshot."
                )
            )

        command = getattr(self, "command", None)
        if command is None:
            errors.setdefault("command", []).append(
                _(
                    "Package status snapshots must link to exactly one connection command."
                )
            )
        else:
            command_input = make_json_safe(command.input or {})
            if command.device_id != self.profile.device_id:
                errors.setdefault("command", []).append(
                    _(
                        "Package status commands must target the same device as the profile."
                    )
                )
            if (
                command.connection_id
                and command.connection.device_id != self.profile.device_id
            ):
                errors.setdefault("command", []).append(
                    _(
                        "Package status commands must use a device connection from the same device."
                    )
                )
            if command.type != self.COMMAND_TYPE_CUSTOM:
                errors.setdefault("command", []).append(
                    _("Package status snapshots require a custom connection command.")
                )
            if command_input.get("command") != self.command_text:
                errors.setdefault("command_text", []).append(
                    _(
                        "Package status snapshots must store the same shell command text on the linked connection command."
                    )
                )

        if self.pk:
            errors.setdefault("__all__", []).append(
                _(
                    "Passwall2 package status snapshots are append-only and cannot be updated."
                )
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2PackageUpgradeOperation(models.Model):
    COMMAND_TYPE_CUSTOM = "custom"
    PACKAGE_MANAGER_CHOICES = ((PASSWALL2_PACKAGE_MANAGER_OPKG, _("OpenWrt opkg")),)

    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="package_upgrade_operations",
    )
    command = models.OneToOneField(
        get_model_name("connection", "Command"),
        on_delete=models.CASCADE,
        related_name="passwall2_package_upgrade_operation",
        help_text=_(
            "Underlying OpenWISP connection command that executes the router package upgrade."
        ),
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who requested the router package upgrade."),
    )
    package_manager = models.CharField(
        max_length=16,
        choices=PACKAGE_MANAGER_CHOICES,
        default=PASSWALL2_PACKAGE_MANAGER_OPKG,
        help_text=_("Router package manager used by this append-only upgrade audit."),
    )
    target_packages = models.JSONField(
        default=list,
        blank=True,
        help_text=_("Ordered list of package names targeted by this upgrade audit."),
    )
    command_text = models.TextField(
        help_text=_(
            "Fixed router-side shell command stored for audit and replay review."
        )
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Passwall2 package upgrade operation")
        verbose_name_plural = _("Passwall2 package upgrade operations")
        ordering = ("-created", "-pk")

    def __str__(self):
        return _("%(device)s package upgrade at %(created)s") % {
            "device": self.profile.device.name,
            "created": self.created,
        }

    @property
    def command_status(self):
        if not self.command_id:
            return ""
        return self.command.status

    @property
    def command_output(self):
        if not self.command_id:
            return ""
        return self.command.output or ""

    @property
    def device_connection(self):
        if not self.command_id:
            return None
        return self.command.connection

    def clean(self):
        super().clean()
        errors = {}
        target_packages = self.target_packages or []
        if not isinstance(target_packages, list):
            errors.setdefault("target_packages", []).append(
                _("Store router package targets as an ordered JSON list.")
            )
        else:
            if not target_packages:
                errors.setdefault("target_packages", []).append(
                    _("Choose at least one package target for each upgrade audit.")
                )
            if any(
                not isinstance(package_name, str) for package_name in target_packages
            ):
                errors.setdefault("target_packages", []).append(
                    _("Router package targets must be stored as strings.")
                )
            normalized_target_packages = [
                package_name.strip()
                for package_name in target_packages
                if isinstance(package_name, str)
            ]
            if any(not package_name for package_name in normalized_target_packages):
                errors.setdefault("target_packages", []).append(
                    _("Router package targets cannot contain blank package names.")
                )
            if len(normalized_target_packages) != len(set(normalized_target_packages)):
                errors.setdefault("target_packages", []).append(
                    _("Router package targets must not contain duplicates.")
                )
            unsupported_packages = sorted(
                set(normalized_target_packages)
                - set(PASSWALL2_PACKAGE_UPGRADE_TARGET_PACKAGES)
            )
            if unsupported_packages:
                errors.setdefault("target_packages", []).append(
                    _(
                        "Only the supported Passwall2/Xray/sing-box package targets may be audited."
                    )
                )
            if normalized_target_packages != target_packages:
                self.target_packages = normalized_target_packages

        if self.package_manager != PASSWALL2_PACKAGE_MANAGER_OPKG:
            errors.setdefault("package_manager", []).append(
                _("Only OpenWrt opkg package upgrades are currently supported.")
            )

        if not self.command_text.strip():
            errors.setdefault("command_text", []).append(
                _("Store the fixed shell command used for this package upgrade audit.")
            )

        command = getattr(self, "command", None)
        if command is None:
            errors.setdefault("command", []).append(
                _("Package upgrade audits must link to exactly one connection command.")
            )
        else:
            command_input = make_json_safe(command.input or {})
            if command.device_id != self.profile.device_id:
                errors.setdefault("command", []).append(
                    _(
                        "Package upgrade commands must target the same device as the profile."
                    )
                )
            if (
                command.connection_id
                and command.connection.device_id != self.profile.device_id
            ):
                errors.setdefault("command", []).append(
                    _(
                        "Package upgrade commands must use a device connection from the same device."
                    )
                )
            if command.type != self.COMMAND_TYPE_CUSTOM:
                errors.setdefault("command", []).append(
                    _("Package upgrade audits require a custom connection command.")
                )
            if command_input.get("command") != self.command_text:
                errors.setdefault("command_text", []).append(
                    _(
                        "Package upgrade audits must store the same shell command text on the linked connection command."
                    )
                )

        if self.pk:
            errors.setdefault("__all__", []).append(
                _(
                    "Passwall2 package upgrade operations are append-only and cannot be updated."
                )
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2PackageBatchJob(models.Model):
    OPERATION_TYPE_STATUS_REFRESH = "status_refresh"
    OPERATION_TYPE_UPGRADE = "upgrade"
    OPERATION_TYPE_CHOICES = (
        (OPERATION_TYPE_STATUS_REFRESH, _("Package status refresh")),
        (OPERATION_TYPE_UPGRADE, _("Package upgrade")),
    )

    STATUS_QUEUED = "queued"
    STATUS_PARTIAL = "partial"
    STATUS_BLOCKED = "blocked"
    STATUS_ERROR = "error"
    STATUS_CHOICES = (
        (STATUS_QUEUED, _("Queued")),
        (STATUS_PARTIAL, _("Partially queued")),
        (STATUS_BLOCKED, _("Blocked")),
        (STATUS_ERROR, _("Error")),
    )

    operation_type = models.CharField(
        max_length=24,
        choices=OPERATION_TYPE_CHOICES,
        help_text=_(
            "Explicit package workflow requested for the selected device profiles."
        ),
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("User who created this explicit fleet package batch."),
    )
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_QUEUED,
        help_text=_(
            "Summary of whether selected device profiles were queued successfully."
        ),
    )
    status_message = models.TextField(
        blank=True,
        default="",
        help_text=_("Operator-facing summary for this explicit batch request."),
    )
    status_context = models.JSONField(
        default=dict,
        blank=True,
        help_text=_(
            "Structured summary of counts and profile references for this explicit batch."
        ),
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Passwall2 package batch job")
        verbose_name_plural = _("Passwall2 package batch jobs")
        ordering = ("-created", "-pk")

    def __str__(self):
        return _("%(operation)s batch at %(created)s") % {
            "operation": self.get_operation_type_display(),
            "created": self.created,
        }

    def clean(self):
        super().clean()
        errors = {}
        status_context = self.status_context or {}
        if not isinstance(status_context, dict):
            errors.setdefault("status_context", []).append(
                _("Store package batch summaries as JSON objects.")
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2PackageBatchResult(models.Model):
    STATUS_QUEUED = "queued"
    STATUS_BLOCKED = "blocked"
    STATUS_ERROR = "error"
    STATUS_CHOICES = (
        (STATUS_QUEUED, _("Queued")),
        (STATUS_BLOCKED, _("Blocked")),
        (STATUS_ERROR, _("Error")),
    )

    batch_job = models.ForeignKey(
        Passwall2PackageBatchJob,
        on_delete=models.CASCADE,
        related_name="results",
    )
    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="package_batch_results",
    )
    status_snapshot = models.ForeignKey(
        Passwall2PackageStatusSnapshot,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        help_text=_(
            "Linked status snapshot when this batch result queued a package refresh."
        ),
    )
    upgrade_operation = models.ForeignKey(
        Passwall2PackageUpgradeOperation,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        help_text=_(
            "Linked upgrade audit when this batch result queued a package upgrade."
        ),
    )
    position = models.PositiveIntegerField(
        help_text=_("Caller-supplied order for the explicit profile selection.")
    )
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_QUEUED,
    )
    status_message = models.TextField(
        blank=True,
        default="",
        help_text=_("Operator-facing result summary for this selected profile."),
    )
    status_context = models.JSONField(
        default=dict,
        blank=True,
        help_text=_("Structured detail for this batch result."),
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Passwall2 package batch result")
        verbose_name_plural = _("Passwall2 package batch results")
        ordering = ("batch_job", "position", "pk")

    def __str__(self):
        return _("%(device)s %(operation)s result") % {
            "device": self.profile.device.name,
            "operation": self.batch_job.get_operation_type_display(),
        }

    @property
    def linked_record(self):
        return self.status_snapshot or self.upgrade_operation

    @property
    def linked_command_status(self):
        linked_record = self.linked_record
        if linked_record is None:
            return ""
        return linked_record.command_status

    def clean(self):
        super().clean()
        errors = {}
        status_context = self.status_context or {}
        if not isinstance(status_context, dict):
            errors.setdefault("status_context", []).append(
                _("Store package batch result details as JSON objects.")
            )
        if self.status_snapshot_id and self.upgrade_operation_id:
            errors.setdefault("__all__", []).append(
                _(
                    "Package batch results may link to either a status snapshot or an upgrade audit, not both."
                )
            )
        if self.profile_id and self.status_snapshot_id:
            if self.status_snapshot.profile_id != self.profile_id:
                errors.setdefault("status_snapshot", []).append(
                    _(
                        "Queued package status snapshots must belong to the same profile as the batch result."
                    )
                )
        if self.profile_id and self.upgrade_operation_id:
            if self.upgrade_operation.profile_id != self.profile_id:
                errors.setdefault("upgrade_operation", []).append(
                    _(
                        "Queued package upgrades must belong to the same profile as the batch result."
                    )
                )
        if self.batch_job_id:
            if (
                self.batch_job.operation_type
                == Passwall2PackageBatchJob.OPERATION_TYPE_STATUS_REFRESH
                and self.upgrade_operation_id
            ):
                errors.setdefault("upgrade_operation", []).append(
                    _(
                        "Status-refresh batch results cannot link to package upgrade audits."
                    )
                )
            if (
                self.batch_job.operation_type
                == Passwall2PackageBatchJob.OPERATION_TYPE_UPGRADE
                and self.status_snapshot_id
            ):
                errors.setdefault("status_snapshot", []).append(
                    _(
                        "Package-upgrade batch results cannot link to status refresh snapshots."
                    )
                )
        if self.status == self.STATUS_QUEUED and not self.linked_record:
            errors.setdefault("__all__", []).append(
                _(
                    "Queued package batch results must link to the created status snapshot or upgrade audit."
                )
            )
        if self.pk:
            errors.setdefault("__all__", []).append(
                _(
                    "Passwall2 package batch results are append-only and cannot be updated."
                )
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2Node(models.Model):
    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="nodes",
    )
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    name = models.CharField(max_length=64)
    remarks = models.CharField(
        max_length=128,
        blank=True,
        help_text=_("Passwall2 node remarks shown in the router UI."),
    )
    client_type = models.CharField(
        max_length=32,
        help_text=_("Passwall2 node type, for example Xray, sing-box or SS-Rust."),
    )
    protocol = models.CharField(
        max_length=32,
        help_text=_("Passwall2 protocol, for example vmess, trojan, socks or vless."),
    )
    address = models.CharField(max_length=255)
    port = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(65535)]
    )
    group = models.CharField(max_length=64, blank=True)
    enabled = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    uci_name = models.CharField(
        max_length=64,
        blank=True,
        help_text=_("Optional fixed UCI section name, mainly used for imported nodes."),
    )
    extra_options = models.JSONField(
        default=dict,
        blank=True,
        help_text=_("Advanced raw UCI options for this node as a JSON object."),
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Passwall2 node")
        verbose_name_plural = _("Passwall2 nodes")
        ordering = ("profile", "sort_order", "name")

    def __str__(self):
        return f"{self.profile.device.name}: {self.name}"

    @property
    def rendered_remarks(self):
        return self.remarks or self.name

    @property
    def uci_section_name(self):
        return self.uci_name or f"node_{self.uuid.hex[:12]}"

    def clean(self):
        super().clean()
        validate_uci_options(self.extra_options, "extra_options")
        _validate_no_rendered_option_overrides(
            self.extra_options,
            NODE_RENDERED_OPTION_KEYS,
            field_name="extra_options",
        )
        _validate_unique_profile_uci_name(self)
        profile_state = _get_profile_main_node_state(self.profile_id)
        if not self.enabled:
            if (
                profile_state is not None
                and profile_state["main_node_id"] == self.pk
                and profile_state["enabled"]
            ):
                raise ValidationError(
                    {
                        "enabled": _(
                            "Select a different primary node or disable Passwall2 before disabling this node."
                        )
                    }
                )
            if self.pk and self.socks_services.filter(enabled=True).exists():
                raise ValidationError(
                    {
                        "enabled": _(
                            "Disable or reassign enabled socks services before disabling this node."
                        )
                    }
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        profile_state = _get_profile_main_node_state(self.profile_id)
        if (
            profile_state is not None
            and profile_state["main_node_id"] == self.pk
            and profile_state["enabled"]
        ):
            raise ValidationError(
                _(
                    "Select a different primary node or disable Passwall2 before deleting this node."
                )
            )
        if self.socks_services.filter(enabled=True).exists():
            raise ValidationError(
                _(
                    "Disable or reassign enabled socks services before deleting this node."
                )
            )
        return super().delete(*args, **kwargs)


class Passwall2Subscription(models.Model):
    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    name = models.CharField(max_length=64)
    url = models.TextField()
    allow_insecure = models.BooleanField(default=False)
    access_mode = models.CharField(
        max_length=16,
        choices=ACCESS_MODE_CHOICES,
        default="",
        blank=True,
    )
    user_agent = models.CharField(
        max_length=255,
        default=DEFAULT_USER_AGENT,
        blank=True,
    )
    auto_update = models.BooleanField(default=False)
    week_update = models.PositiveSmallIntegerField(
        choices=WEEK_UPDATE_CHOICES,
        default=7,
    )
    time_update = models.PositiveSmallIntegerField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(23)],
    )
    interval_update = models.PositiveSmallIntegerField(
        default=2,
        validators=[MinValueValidator(1), MaxValueValidator(24)],
    )
    filter_mode = models.CharField(
        max_length=1,
        choices=SUBSCRIPTION_FILTER_MODE_CHOICES,
        default="5",
    )
    filter_keep_list = models.TextField(
        blank=True,
        help_text=_("Keyword keep list, one value per line."),
    )
    filter_discard_list = models.TextField(
        blank=True,
        help_text=_("Keyword discard list, one value per line."),
    )
    enabled = models.BooleanField(
        default=True,
        db_index=True,
        help_text=_(
            "Rendered into Passwall2, but imported router-side nodes are not synced back yet."
        ),
    )
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    uci_name = models.CharField(
        max_length=64,
        blank=True,
        help_text=_(
            "Optional fixed UCI section name, mainly used for imported subscriptions."
        ),
    )
    extra_options = models.JSONField(
        default=dict,
        blank=True,
        help_text=_("Advanced raw UCI options for this subscription as a JSON object."),
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Passwall2 subscription")
        verbose_name_plural = _("Passwall2 subscriptions")
        ordering = ("profile", "sort_order", "name")

    def __str__(self):
        return f"{self.profile.device.name}: {self.name}"

    @property
    def uci_section_name(self):
        return self.uci_name or f"subscribe_{self.uuid.hex[:12]}"

    def clean(self):
        super().clean()
        validator = URLValidator(schemes=["http", "https"])
        try:
            validator((self.url or "").strip())
        except ValidationError as error:
            raise ValidationError({"url": error.messages})
        validate_uci_options(self.extra_options, "extra_options")
        _validate_no_rendered_option_overrides(
            self.extra_options,
            SUBSCRIPTION_RENDERED_OPTION_KEYS,
            field_name="extra_options",
        )
        _validate_unique_profile_uci_name(self)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Passwall2SocksService(models.Model):
    profile = models.ForeignKey(
        Passwall2Profile,
        on_delete=models.CASCADE,
        related_name="socks_services",
    )
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    name = models.CharField(
        max_length=64,
        blank=True,
        help_text=_("Optional admin label for this Passwall2 socks section."),
    )
    node = models.ForeignKey(
        "openwisp_vpn_plugin.Passwall2Node",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="socks_services",
        help_text=_("Node exposed through this socks listener."),
    )
    port = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(65535)],
        help_text=_("Local socks port exposed by Passwall2."),
    )
    enabled = models.BooleanField(
        default=True,
        db_index=True,
        help_text=_("Rendered as the socks section enabled flag."),
    )
    sort_order = models.PositiveIntegerField(default=0, db_index=True)
    uci_name = models.CharField(
        max_length=64,
        blank=True,
        help_text=_(
            "Optional fixed UCI section name, mainly used for imported socks services."
        ),
    )
    extra_options = models.JSONField(
        default=dict,
        blank=True,
        help_text=_(
            "Advanced raw UCI options for this socks service as a JSON object."
        ),
    )
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Passwall2 socks service")
        verbose_name_plural = _("Passwall2 socks services")
        ordering = ("profile", "sort_order", "name", "uci_name")

    def __str__(self):
        return f"{self.profile.device.name}: {self.display_name}"

    @property
    def display_name(self):
        return self.name or self.uci_section_name

    @property
    def uci_section_name(self):
        return self.uci_name or f"socks_{self.uuid.hex[:12]}"

    def clean(self):
        super().clean()
        node_state = _get_node_profile_state(self.node_id)
        if self.node_id and node_state and node_state["profile_id"] != self.profile_id:
            raise ValidationError({"node": _("Select a node from the same profile.")})
        if self.enabled and not self.node_id:
            raise ValidationError(
                {"node": _("Choose a node before enabling this socks service.")}
            )
        if self.enabled and self.node_id and node_state and not node_state["enabled"]:
            raise ValidationError(
                {
                    "node": _(
                        "Choose an enabled node before enabling this socks service."
                    )
                }
            )
        if self.enabled and not self.port:
            raise ValidationError(
                {"port": _("Choose a local port before enabling this socks service.")}
            )
        validate_uci_options(self.extra_options, "extra_options")
        _validate_no_rendered_option_overrides(
            self.extra_options,
            SOCKS_RENDERED_OPTION_KEYS,
            field_name="extra_options",
        )
        _validate_unique_profile_uci_name(self)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


def _validate_unique_profile_uci_name(instance):
    uci_name = (getattr(instance, "uci_name", "") or "").strip()
    instance.uci_name = uci_name
    if not uci_name or not getattr(instance, "profile_id", None):
        return
    if not UCI_OPTION_KEY_RE.match(uci_name):
        raise ValidationError(
            {
                "uci_name": _(
                    "UCI section names must contain only letters, numbers and underscores."
                )
            }
        )
    duplicate_exists = (
        type(instance)
        .objects.filter(
            profile_id=instance.profile_id,
            uci_name=uci_name,
        )
        .exclude(pk=instance.pk)
        .exists()
    )
    if duplicate_exists:
        raise ValidationError(
            {
                "uci_name": _(
                    "UCI section names must stay unique within the same Passwall2 profile."
                )
            }
        )


def _validate_no_rendered_option_overrides(extra_options, reserved_keys, *, field_name):
    collisions = sorted(set(extra_options.keys()) & set(reserved_keys))
    if not collisions:
        return
    raise ValidationError(
        {
            field_name: _(
                "Advanced raw options must not redefine modeled Passwall2 keys: %(keys)s"
            )
            % {"keys": ", ".join(collisions)}
        }
    )


def _get_profile_main_node_state(profile_id):
    if not profile_id:
        return None
    return (
        Passwall2Profile.objects.filter(pk=profile_id)
        .values(
            "main_node_id",
            "enabled",
        )
        .first()
    )


def _get_node_profile_state(node_id):
    if not node_id:
        return None
    return (
        Passwall2Node.objects.filter(pk=node_id).values("profile_id", "enabled").first()
    )


def _validate_request_config_refresh_snapshot(
    gate_outcome_snapshot, *, request_type, request_status, errors
):
    config_refresh = make_json_safe(gate_outcome_snapshot.get("config_refresh", {}))
    lifecycle_gate_outcome = make_json_safe(
        gate_outcome_snapshot.get("lifecycle_gate_outcome", {})
    )

    if set(config_refresh.keys()) not in (
        set(),
        Passwall2ProfileRequest.CONFIG_REFRESH_FIELDS,
    ):
        errors.setdefault("gate_outcome_snapshot", []).append(
            _(
                "Request gate snapshots must store config refresh details only as allowed/reason pairs."
            )
        )
    if config_refresh and not isinstance(config_refresh.get("allowed"), bool):
        errors.setdefault("gate_outcome_snapshot", []).append(
            _(
                "Request gate snapshots must store config refresh allowed as a boolean value."
            )
        )
    if config_refresh and not isinstance(config_refresh.get("reason"), str):
        errors.setdefault("gate_outcome_snapshot", []).append(
            _("Request gate snapshots must store config refresh reason as text.")
        )

    expected_lifecycle_fields = Passwall2ProfileRequest.GATE_OUTCOME_SNAPSHOT_FIELDS - {
        "lifecycle_gate_outcome"
    }
    if set(lifecycle_gate_outcome.keys()) not in (set(), expected_lifecycle_fields):
        errors.setdefault("gate_outcome_snapshot", []).append(
            _(
                "Request gate snapshots must store lifecycle gate details with the expected structured fields."
            )
        )
    if lifecycle_gate_outcome:
        if lifecycle_gate_outcome.get("requested_management_mode") != request_type:
            errors.setdefault("gate_outcome_snapshot", []).append(
                _(
                    "Lifecycle gate snapshots must record the same requested management mode as the request type."
                )
            )
        if request_status == Passwall2ProfileRequest.STATUS_ACCEPTED and bool(
            lifecycle_gate_outcome.get("is_blocked")
        ):
            errors.setdefault("gate_outcome_snapshot", []).append(
                _(
                    "Accepted request records must store an unblocked lifecycle gate snapshot."
                )
            )
        if request_status == Passwall2ProfileRequest.STATUS_ACCEPTED and (
            lifecycle_gate_outcome.get("blocked_errors")
            or lifecycle_gate_outcome.get("codes")
        ):
            errors.setdefault("gate_outcome_snapshot", []).append(
                _(
                    "Accepted request records must not store blocked lifecycle details in the lifecycle gate snapshot."
                )
            )
        if (
            make_json_safe(lifecycle_gate_outcome.get("config_refresh", {}))
            != config_refresh
        ):
            errors.setdefault("gate_outcome_snapshot", []).append(
                _(
                    "Lifecycle gate snapshots must store the same config refresh details as the request gate snapshot."
                )
            )
    elif config_refresh:
        errors.setdefault("gate_outcome_snapshot", []).append(
            _(
                "Request gate snapshots must not store config refresh details without a matching lifecycle gate snapshot."
            )
        )

import uuid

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
    has_unresolved_import_conflicts,
)
from .utils import (
    build_text_diff,
    redact_uci_text,
    validate_raw_sections,
    validate_uci_options,
)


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
        )
        for error in transition["blocked_errors"]:
            errors.setdefault(error["field"], []).append(error["message"])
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
        self.full_clean()
        return super().save(*args, **kwargs)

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
        self.conflict_resolution_state = self.CONFLICT_STATE_ACKNOWLEDGED
        self.conflict_acknowledged_by = actor
        self.conflict_acknowledged_at = timezone.now()
        self.conflict_acknowledgement_reason = (reason or "").strip()
        self.save(
            update_fields=(
                "conflict_resolution_state",
                "conflict_acknowledged_by",
                "conflict_acknowledged_at",
                "conflict_acknowledgement_reason",
            )
        )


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
        if self.node_id and self.node and self.node.profile_id != self.profile_id:
            raise ValidationError({"node": _("Select a node from the same profile.")})
        if self.enabled and not self.node_id:
            raise ValidationError(
                {"node": _("Choose a node before enabling this socks service.")}
            )
        if self.enabled and not self.port:
            raise ValidationError(
                {"port": _("Choose a local port before enabling this socks service.")}
            )
        validate_uci_options(self.extra_options, "extra_options")

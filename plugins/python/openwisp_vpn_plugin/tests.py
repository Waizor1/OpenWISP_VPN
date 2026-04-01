import importlib
import json
import unittest
from datetime import timedelta
from unittest import mock
from uuid import uuid4

import swapper
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import RequestFactory, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from openwisp_controller.config.models import Config, Device, Template
from openwisp_users.models import Organization

from . import services as services_module
from .admin import (
    LATEST_IMPORT_CONFLICTS_CHANGED_ON_SAVE_CODE,
    LATEST_IMPORT_CONFLICTS_NO_LONGER_BLOCKING_ON_SAVE_CODE,
    LATEST_IMPORT_CONFLICTS_PERMISSION_DENIED_ON_SAVE_CODE,
    Passwall2BaselineRevisionAdmin,
    Passwall2ProfileAdmin,
    Passwall2ProfileApplyJobAdmin,
    Passwall2ProfileInline,
)
from .constants import (
    DEFAULT_DNS_HOSTS,
    MANAGEMENT_MODE_DISABLED,
    MANAGEMENT_MODE_LIVE,
    MANAGEMENT_MODE_STAGED,
    OPENWISP_SSH_CONNECTOR,
    OPENWRT_BACKEND,
    PASSWALL2_FULL_UCI_EDITOR_SOURCE,
    PASSWALL2_PACKAGE_MANAGER_OPKG,
    PASSWALL2_PACKAGE_UPGRADE_TARGET_PACKAGES,
    PASSWALL2_ROUTER_CONFIG_IMPORT_SOURCE,
    PASSWALL2_STAGING_TEMPLATE_PATH,
    PASSWALL2_TEMPLATE_NAME,
    PASSWALL2_TEMPLATE_PATH,
    SUPPRESS_DEFAULT_STATIC_SECTION_MARKER,
)
from .context import get_passwall2_context
from .forms import Passwall2ProfileAdminForm, Passwall2SocksServiceAdminForm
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
from .monitoring_compat import cleanup_legacy_monitoring_state
from .renderers import render_passwall2_profile
from .runtime_compat import repair_legacy_radbatch_status_column
from .safety import (
    evaluate_config_refresh,
    evaluate_import_conflicts,
    evaluate_management_mode_transition,
    evaluate_profile_publication_requirements,
    evaluate_shared_baseline_eligibility,
    evaluate_template_binding,
    should_clear_deactivation_lock,
    should_lock_passwall2_sync,
)
from .services import (
    build_passwall2_profile_recovery_record_payload,
    create_and_execute_passwall2_profile_apply_job,
    create_passwall2_package_batch_job,
    create_passwall2_package_status_snapshot,
    create_passwall2_package_upgrade_operation,
    create_passwall2_profile_apply_job,
    create_passwall2_profile_request,
    create_passwall2_profile_rollout_job,
    create_passwall2_router_config_import_operation,
    execute_passwall2_profile_apply_job,
    execute_passwall2_profile_rollout_job,
    halt_passwall2_profile_rollout_job,
    import_passwall2_uci,
    materialize_baseline_revision_to_profile_draft,
    materialize_baseline_revision_to_profiles_draft,
    record_passwall2_profile_recovery_record,
    resume_passwall2_profile_rollout_job,
)
from .signals import ensure_profiles_for_existing_devices
from .template_sync import (
    ensure_passwall2_template,
    has_passwall2_deactivation_lock,
    set_passwall2_deactivation_lock,
    sync_template_binding_for_all_configs,
    sync_template_binding_for_device,
)

DeviceGroup = swapper.load_model("config", "DeviceGroup")
UNSUPPORTED_BACKEND = "netjsonconfig.OpenVpn"


class Passwall2PluginTests(TransactionTestCase):
    def setUp(self):
        unique = uuid4().hex[:8]
        self.request_factory = RequestFactory()
        self.command_model = swapper.load_model("connection", "Command")
        self.device_connection_model = swapper.load_model(
            "connection",
            "DeviceConnection",
        )
        self.credentials_model = swapper.load_model("connection", "Credentials")
        self.organization = Organization.objects.create(
            name="Test Org",
            slug=f"test-org-{unique}",
        )
        self.device = Device.objects.create(
            organization=self.organization,
            name=f"test-router-{unique}",
            mac_address=f"00:11:22:33:{unique[:2]}:{unique[2:4]}",
            model="",
            os="OpenWrt 23.05",
            system="",
            notes="",
        )
        self.profile = self.device.passwall2_profile

    def _build_profile_form_data(self, **overrides):
        data = {
            "device": self.profile.device_id,
            "management_mode": self.profile.management_mode,
            "confirm_live_takeover": "",
            "enabled": "on" if self.profile.enabled else "",
            "main_node": self.profile.main_node_id or "",
            "localhost_proxy": "on" if self.profile.localhost_proxy else "",
            "client_proxy": "on" if self.profile.client_proxy else "",
            "socks_enabled": "on" if self.profile.socks_enabled else "",
            "acl_enable": "on" if self.profile.acl_enable else "",
            "direct_dns_protocol": self.profile.direct_dns_protocol,
            "direct_dns_query_strategy": self.profile.direct_dns_query_strategy,
            "remote_dns_protocol": self.profile.remote_dns_protocol,
            "remote_dns": self.profile.remote_dns,
            "remote_dns_query_strategy": self.profile.remote_dns_query_strategy,
            "dns_hosts": self.profile.dns_hosts or DEFAULT_DNS_HOSTS,
            "loglevel": self.profile.loglevel,
            "auto_detection_time": self.profile.auto_detection_time,
            "show_node_info": "on" if self.profile.show_node_info else "",
            "packet_steering": "on" if self.profile.packet_steering else "",
            "accept_icmp": "on" if self.profile.accept_icmp else "",
            "tcp_proxy_way": self.profile.tcp_proxy_way,
            "ipv6_tproxy": "on" if self.profile.ipv6_tproxy else "",
            "prefer_nft": "on" if self.profile.prefer_nft else "",
            "notes": self.profile.notes,
            "raw_sections": "[]",
            "last_imported_uci": self.profile.last_imported_uci,
        }
        data.update(overrides)
        return data

    def _attach_messages(self, request):
        middleware = SessionMiddleware(lambda inner_request: None)
        middleware.process_request(request)
        request.session.save()
        setattr(request, "_messages", FallbackStorage(request))
        return request

    def _create_admin_user(self, *, superuser=True):
        unique = uuid4().hex[:8]
        manager = get_user_model().objects
        if superuser:
            return manager.create_superuser(
                username=f"admin-{unique}",
                email=f"admin-{unique}@example.com",
                password="admin",
            )
        return manager.create_user(
            username=f"staff-{unique}",
            email=f"staff-{unique}@example.com",
            password="admin",
            is_staff=True,
        )

    def _create_device_with_profile(self, name_prefix):
        unique = uuid4().hex[:8]
        device = Device.objects.create(
            organization=self.organization,
            name=f"{name_prefix}-{unique}",
            mac_address=f"02:11:22:33:{unique[:2]}:{unique[2:4]}",
            model="",
            os="OpenWrt 23.05",
            system="",
            notes="",
        )
        return device, device.passwall2_profile

    def _create_monitoring_metric(
        self,
        *,
        configuration,
        key,
        field_name=None,
        name=None,
    ):
        metric_model = swapper.load_model("monitoring", "Metric")
        return metric_model.objects.create(
            name=name or f"{configuration}-{uuid4().hex[:8]}",
            key=key,
            field_name=field_name or configuration,
            configuration=configuration,
            content_type=ContentType.objects.get_for_model(Device),
            object_id=str(self.device.pk),
            main_tags={},
            extra_tags={},
        )

    def _patch_command_schedule(self):
        return mock.patch.object(
            self.command_model,
            "_schedule_command",
            autospec=True,
        )

    def _create_ssh_device_connection(
        self,
        device=None,
        *,
        management_ip="192.0.2.10",
        enabled=True,
        is_working=True,
    ):
        device = device or self.device
        device.management_ip = management_ip
        device.last_ip = None
        device.save(update_fields=("management_ip", "last_ip"))
        credentials = self.credentials_model.objects.create(
            organization=device.organization,
            name=f"SSH {device.name}",
            connector=OPENWISP_SSH_CONNECTOR,
            params={"username": "root", "password": "passw"},
        )
        update_strategy = self.device_connection_model._meta.get_field(
            "update_strategy"
        ).choices[0][0]
        return self.device_connection_model.objects.create(
            device=device,
            credentials=credentials,
            update_strategy=update_strategy,
            enabled=enabled,
            params={},
            is_working=is_working,
        )

    def _create_staged_apply_job(self, profile, *, remote_dns="1.1.1.1"):
        config = Config.objects.create(
            device=profile.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=profile,
            name=f"Node {profile.device.name}",
            client_type="Xray",
            protocol="vmess",
            address=f"{profile.device.name}.example.com",
            port=443,
        )
        profile.main_node = node
        profile.enabled = True
        profile.management_mode = MANAGEMENT_MODE_DISABLED
        profile.remote_dns = remote_dns
        profile.save()
        request_record = create_passwall2_profile_request(
            profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        return create_passwall2_profile_apply_job(request_record)["apply_job"]

    def test_device_creation_creates_profile(self):
        self.assertIsInstance(self.profile, Passwall2Profile)

    def test_cleanup_legacy_monitoring_state_removes_invalid_configs(self):
        chart_model = swapper.load_model("monitoring", "Chart")
        invalid_metric = self._create_monitoring_metric(
            configuration="data_collected",
            key="data_collected",
            name="Legacy monitoring metric",
        )
        valid_metric = self._create_monitoring_metric(
            configuration="cpu",
            key="cpu",
            name="CPU metric",
        )
        invalid_chart = chart_model.objects.create(
            metric=valid_metric,
            configuration="legacychart",
        )
        valid_chart = chart_model.objects.create(
            metric=valid_metric,
            configuration="cpu",
        )

        result = cleanup_legacy_monitoring_state()

        self.assertEqual(result["invalid_metric_count"], 1)
        self.assertEqual(result["invalid_chart_count"], 1)
        self.assertFalse(
            swapper.load_model("monitoring", "Metric")
            .objects.filter(pk=invalid_metric.pk)
            .exists()
        )
        self.assertTrue(
            swapper.load_model("monitoring", "Metric")
            .objects.filter(pk=valid_metric.pk)
            .exists()
        )
        self.assertFalse(chart_model.objects.filter(pk=invalid_chart.pk).exists())
        self.assertTrue(chart_model.objects.filter(pk=valid_chart.pk).exists())

    def test_repair_legacy_radbatch_status_column_drops_schema_drift(self):
        radius_batch_model = swapper.load_model("openwisp_radius", "RadiusBatch")
        quoted_table_name = connection.ops.quote_name(radius_batch_model._meta.db_table)
        with connection.cursor() as cursor:
            cursor.execute(
                f'ALTER TABLE {quoted_table_name} '
                'ADD COLUMN "status" varchar(16) NOT NULL DEFAULT %s',
                ["legacy"],
            )
        try:
            result = repair_legacy_radbatch_status_column()

            self.assertTrue(result["dropped_status_column"])
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.columns
                    WHERE table_name = %s AND column_name = 'status'
                    """,
                    [radius_batch_model._meta.db_table],
                )
                self.assertEqual(cursor.fetchone()[0], 0)
        finally:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'ALTER TABLE {quoted_table_name} DROP COLUMN IF EXISTS "status"'
                )

    def test_renderer_renders_global_nodes_and_subscriptions(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Moscow Edge",
            remarks="Moscow Edge",
            client_type="Xray",
            protocol="vmess",
            address="edge.example.com",
            port=443,
            extra_options={"uuid": "11111111-1111-1111-1111-111111111111", "tls": True},
        )
        Passwall2Subscription.objects.create(
            profile=self.profile,
            name="Primary Feed",
            url="https://example.com/sub.txt",
            access_mode="direct",
            auto_update=True,
            filter_mode="2",
            filter_keep_list="ru\nmoscow",
        )
        Passwall2SocksService.objects.create(
            profile=self.profile,
            name="Local SOCKS",
            node=node,
            port=1081,
            extra_options={"http_port": 2081, "packet_encoding": ""},
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.auto_detection_time = "ping"
        self.profile.show_node_info = True
        self.profile.packet_steering = True
        self.profile.accept_icmp = True
        self.profile.save()

        rendered = render_passwall2_profile(self.profile)

        self.assertIn("config global", rendered)
        self.assertIn("config global_forwarding", rendered)
        self.assertIn(f"\toption node '{node.uci_section_name}'", rendered)
        self.assertIn("\toption prefer_nft '1'", rendered)
        self.assertIn("\toption tcp_proxy_way 'redirect'", rendered)
        self.assertIn("\toption ipv6_tproxy '0'", rendered)
        self.assertIn("\toption accept_icmp '1'", rendered)
        self.assertIn("config global_other", rendered)
        self.assertIn("\toption auto_detection_time 'ping'", rendered)
        self.assertIn("\toption show_node_info '1'", rendered)
        self.assertIn("\toption packet_steering '1'", rendered)
        self.assertIn(f"config nodes '{node.uci_section_name}'", rendered)
        self.assertIn("\toption type 'Xray'", rendered)
        self.assertIn("\toption uuid '11111111-1111-1111-1111-111111111111'", rendered)
        self.assertIn("config subscribe_list 'subscribe_", rendered)
        self.assertIn("\toption access_mode 'direct'", rendered)
        self.assertIn("\tlist filter_keep_list 'ru'", rendered)
        self.assertIn("config socks 'socks_", rendered)
        self.assertIn("\toption port '1081'", rendered)
        self.assertIn("\toption http_port '2081'", rendered)
        self.assertIn("\toption packet_encoding ''", rendered)

    def test_renderer_uses_static_default_sections_without_preserved_raw_content(self):
        rendered = render_passwall2_profile(self.profile)

        self.assertIn("config global_haproxy", rendered)
        self.assertIn("\toption balancing_enable '0'", rendered)
        self.assertEqual(rendered.splitlines().count("config global_other"), 1)
        self.assertIn("\toption auto_detection_time 'tcping'", rendered)
        self.assertIn("\toption show_node_info '0'", rendered)
        self.assertIn("\toption packet_steering '0'", rendered)
        self.assertIn("config global_rules", rendered)
        self.assertIn("\toption geosite_update '1'", rendered)
        self.assertIn("config global_app", rendered)
        self.assertIn("\toption xray_file '/usr/bin/xray'", rendered)
        self.assertIn("config global_singbox", rendered)

    def test_renderer_keeps_unrelated_static_defaults_when_raw_fallback_exists(self):
        self.profile.raw_sections = [
            {
                "type": "global_forwarding",
                "name": "",
                "managed_singleton_fallback": True,
                "entries": [
                    {"kind": "option", "key": "prefer_nft", "value": "0"},
                ],
            }
        ]
        self.profile.save()

        rendered = render_passwall2_profile(self.profile)

        self.assertIn("config global_forwarding", rendered)
        self.assertIn("config global_rules", rendered)
        self.assertIn("config global_app", rendered)
        self.assertIn("config global_haproxy", rendered)
        self.assertIn("config global_singbox", rendered)

    def test_renderer_does_not_duplicate_default_static_section_when_raw_exists(self):
        self.profile.raw_sections = [
            {
                "type": "global_rules",
                "name": "",
                "entries": [
                    {"kind": "option", "key": "geosite_update", "value": "0"},
                ],
            }
        ]
        self.profile.save()

        rendered = render_passwall2_profile(self.profile)

        self.assertEqual(rendered.splitlines().count("config global_rules"), 1)
        self.assertIn("\toption geosite_update '0'", rendered)

    def test_context_function_returns_rendered_passwall2_file(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Direct Node",
            client_type="sing-box",
            protocol="trojan",
            address="direct.example.com",
            port=8443,
            extra_options={"password": "secret"},
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )

        context = get_passwall2_context(config)

        self.assertIn("passwall2_config", context)
        self.assertEqual(
            context["passwall2_target_path"], PASSWALL2_STAGING_TEMPLATE_PATH
        )
        self.assertIn(node.uci_section_name, context["passwall2_config"])
        self.assertIn("option password 'secret'", context["passwall2_config"])

    def test_openwrt_config_is_not_managed_by_default(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)

        self.assertFalse(config.templates.filter(pk=template.pk).exists())
        self.assertEqual(
            template.config["files"][0]["path"], "{{ passwall2_target_path }}"
        )

    def test_staged_management_attaches_template_and_marks_config_modified(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()

        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Stage Node",
            client_type="Xray",
            protocol="vmess",
            address="stage.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.remote_dns = "8.8.8.8"
        self.profile.save()
        sync_template_binding_for_device(self.device)
        config.refresh_from_db()
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)

        self.assertEqual(config.status, "modified")
        self.assertTrue(config.templates.filter(pk=template.pk).exists())

    def test_live_management_uses_live_passwall2_path(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Live Node",
            client_type="Xray",
            protocol="vmess",
            address="live.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        self.profile.management_mode = MANAGEMENT_MODE_LIVE
        self.profile._confirm_live_takeover = True
        self.profile.save()
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )

        context = get_passwall2_context(config)

        self.assertEqual(context["passwall2_target_path"], PASSWALL2_TEMPLATE_PATH)

    def test_disabling_management_detaches_template(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Detach Node",
            client_type="Xray",
            protocol="vmess",
            address="detach.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        sync_template_binding_for_device(self.device)
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)
        self.assertTrue(config.templates.filter(pk=template.pk).exists())

        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        sync_template_binding_for_device(self.device)
        config.refresh_from_db()

        self.assertFalse(config.templates.filter(pk=template.pk).exists())

    def test_deactivating_managed_device_keeps_config_deactivated_and_allows_delete(
        self,
    ):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Delete Node",
            client_type="Xray",
            protocol="vmess",
            address="delete.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        sync_template_binding_for_device(self.device)
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)
        self.assertTrue(config.templates.filter(pk=template.pk).exists())

        self.device.deactivate()
        config.refresh_from_db()
        self.device.refresh_from_db()

        self.assertTrue(self.device.is_deactivated())
        self.assertTrue(config.is_deactivated())
        self.assertFalse(config.templates.filter(pk=template.pk).exists())

        self.device.delete()
        self.assertFalse(Device.objects.filter(pk=self.device.pk).exists())

    def test_deactivating_config_does_not_reattach_template_or_become_modified(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={"existing": "value"},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Drain Node",
            client_type="Xray",
            protocol="vmess",
            address="drain.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        sync_template_binding_for_device(self.device)
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)

        config.deactivate()
        config.refresh_from_db()
        status_after_deactivate = config.status

        self.assertFalse(config.templates.filter(pk=template.pk).exists())

        self.profile.notes = "keep config deactivating"
        self.profile.save()
        config.refresh_from_db()

        self.assertEqual(config.status, status_after_deactivate)
        self.assertFalse(config.templates.filter(pk=template.pk).exists())

    def test_default_disabled_profile_does_not_set_passwall2_deactivation_lock(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={"existing": "value"},
        )

        self.assertFalse(has_passwall2_deactivation_lock(config))

        config.deactivate()
        config.refresh_from_db()

        self.assertFalse(has_passwall2_deactivation_lock(config))

    def test_explicit_reenable_clears_deactivation_lock_and_reattaches_template(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={"existing": "value"},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Recover Node",
            client_type="Xray",
            protocol="vmess",
            address="recover.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)

        config.deactivate()
        config.refresh_from_db()
        self.assertFalse(config.templates.filter(pk=template.pk).exists())

        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        config.refresh_from_db()

        self.assertTrue(config.templates.filter(pk=template.pk).exists())

    def test_backend_drift_detaches_stale_template_and_clears_lock(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Drift Node",
            client_type="Xray",
            protocol="vmess",
            address="drift.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        sync_template_binding_for_device(self.device)
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)
        self.assertTrue(config.templates.filter(pk=template.pk).exists())
        self.assertTrue(set_passwall2_deactivation_lock(config, locked=True))

        config.backend = UNSUPPORTED_BACKEND
        config.save(update_fields=["backend"])
        config.refresh_from_db()

        self.assertFalse(config.templates.filter(pk=template.pk).exists())
        self.assertFalse(has_passwall2_deactivation_lock(config))

    def test_sync_template_binding_for_all_configs_cleans_unsupported_backend_bindings(
        self,
    ):
        config = Config.objects.create(
            device=self.device,
            backend=UNSUPPORTED_BACKEND,
            config={},
        )
        template = ensure_passwall2_template()
        config.templates.add(template)
        self.assertTrue(set_passwall2_deactivation_lock(config, locked=True))

        sync_template_binding_for_all_configs()
        config.refresh_from_db()

        self.assertFalse(config.templates.filter(pk=template.pk).exists())
        self.assertFalse(has_passwall2_deactivation_lock(config))

    def test_import_adopts_existing_uci_and_preserves_raw_sections(self):
        uci_config = """config global
\toption enabled '1'
\toption localhost_proxy '1'
\toption client_proxy '1'
\toption socks_enabled '0'
\toption acl_enable '0'
\toption node 'rulenode'
\toption direct_dns_protocol 'auto'
\toption direct_dns_query_strategy 'UseIP'
\toption remote_dns_protocol 'tcp'
\toption remote_dns '1.1.1.1'
\toption remote_dns_query_strategy 'UseIPv4'
\toption dns_hosts 'cloudflare-dns.com 1.1.1.1
dns.google.com 8.8.8.8'
\toption loglevel 'error'

config global_forwarding
\toption prefer_nft '1'
\toption tcp_proxy_way 'redirect'
\toption ipv6_tproxy '0'

config global_other
\toption auto_detection_time 'tcping'
\toption empty_value ''

config socks 'socksa'
\toption enabled '1'
\toption node 'rulenode'
\toption port '1081'

config subscribe_list 'sub_main'
\toption remark 'Main Feed'
\toption url 'https://example.com/subscription.txt'
\toption allowInsecure '0'
\toption auto_update '1'
\toption week_update '7'
\toption time_update '3'
\toption interval_update '2'
\toption user_agent 'passwall2'
\tlist filter_keep_list 'ru'
\tlist filter_keep_list 'moscow'

config nodes 'rulenode'
\toption remarks 'Rule Node'
\toption type 'Xray'
\toption protocol 'vmess'
\toption address 'edge.example.com'
\toption port '443'
\toption uuid '11111111-1111-1111-1111-111111111111'
"""

        result = import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()
        node = self.profile.nodes.get()
        subscription = self.profile.subscriptions.get()
        socks_service = self.profile.socks_services.get()

        self.assertEqual(result["warnings"], [])
        self.assertEqual(len(result["operator_actions"]), 1)
        self.assertEqual(result["operator_actions"][0]["code"], "review-imported-diff")
        self.assertIsInstance(result["snapshot"], Passwall2ImportSnapshot)
        self.assertEqual(self.profile.import_snapshots.count(), 1)
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertEqual(self.profile.main_node_id, node.id)
        self.assertEqual(self.profile.last_imported_uci, "")
        self.assertTrue(self.profile.prefer_nft)
        self.assertEqual(self.profile.tcp_proxy_way, "redirect")
        self.assertFalse(self.profile.ipv6_tproxy)
        self.assertFalse(self.profile.accept_icmp)
        self.assertEqual(self.profile.auto_detection_time, "tcping")
        self.assertFalse(self.profile.show_node_info)
        self.assertFalse(self.profile.packet_steering)
        self.assertEqual(node.uci_name, "rulenode")
        self.assertEqual(subscription.uci_name, "sub_main")
        self.assertEqual(subscription.filter_keep_list, "ru\nmoscow")
        self.assertEqual(socks_service.uci_name, "socksa")
        self.assertEqual(socks_service.port, 1081)
        self.assertEqual(socks_service.node_id, node.id)
        self.assertEqual(len(self.profile.raw_sections), 2)
        self.assertEqual(self.profile.raw_sections[0]["type"], "global_forwarding")
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
            ["prefer_nft", "tcp_proxy_way", "ipv6_tproxy"],
        )
        self.assertEqual(self.profile.raw_sections[1]["type"], "global_other")
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[1]["entries"]],
            ["empty_value"],
        )

        rendered = render_passwall2_profile(self.profile)
        self.assertEqual(rendered.splitlines().count("config global_forwarding"), 2)
        self.assertIn("\toption prefer_nft '1'", rendered)
        self.assertIn("\toption tcp_proxy_way 'redirect'", rendered)
        self.assertIn("\toption ipv6_tproxy '0'", rendered)
        self.assertIn("\toption accept_icmp '0'", rendered)
        self.assertIn("config global_other", rendered)
        self.assertIn("\toption auto_detection_time 'tcping'", rendered)
        self.assertIn("\toption show_node_info '0'", rendered)
        self.assertIn("\toption packet_steering '0'", rendered)
        self.assertIn("\toption empty_value ''", rendered)
        self.assertIn("config socks 'socksa'", rendered)
        self.assertIn("config nodes 'rulenode'", rendered)
        self.assertIn("config subscribe_list 'sub_main'", rendered)

        diff = self.profile.imported_config_diff
        self.assertIn("--- imported /etc/config/passwall2", diff)
        self.assertIn("+++ rendered Passwall2 draft (redacted review)", diff)
        self.assertIn("+\toption node_socks_port '1070'", diff)

    def test_import_global_maps_managed_fields_and_preserves_unsupported_fallback(self):
        uci_config = """config global
	option enabled '1'
	option localhost_proxy '0'
	option node 'rulenode'
	option remote_dns '8.8.8.8'
	option node_socks_port '2080'
	option log_node '0'

config nodes 'rulenode'
	option remarks 'Rule Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'edge.example.com'
	option port '443'
"""

        result = import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        self.assertEqual(result["warnings"], [])
        self.assertTrue(self.profile.enabled)
        self.assertFalse(self.profile.localhost_proxy)
        self.assertEqual(self.profile.remote_dns, "8.8.8.8")
        self.assertEqual(len(self.profile.raw_sections), 1)
        self.assertEqual(self.profile.raw_sections[0]["type"], "global")
        self.assertTrue(self.profile.raw_sections[0].get("managed_singleton_fallback"))
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
            ["node_socks_port", "log_node"],
        )

        rendered = render_passwall2_profile(self.profile)
        self.assertEqual(rendered.splitlines().count("config global"), 2)
        self.assertIn("\toption node_socks_port '1070'", rendered)
        self.assertIn("\toption node_socks_port '2080'", rendered)
        self.assertIn("\toption log_node '1'", rendered)
        self.assertIn("\toption log_node '0'", rendered)

    def test_single_global_fallback_does_not_block_staged_management(self):
        uci_config = """config global
	option enabled '1'
	option node 'rulenode'
	option node_socks_port '2080'

config nodes 'rulenode'
	option remarks 'Rule Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'edge.example.com'
	option port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()
        self.profile.management_mode = MANAGEMENT_MODE_STAGED

        self.profile.save()
        self.profile.refresh_from_db()

        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_STAGED)
        self.assertTrue(self.profile.raw_sections[0].get("managed_singleton_fallback"))
        self.profile.refresh_from_db()

        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_STAGED)
        self.assertTrue(self.profile.raw_sections[0].get("managed_singleton_fallback"))

    def test_import_creates_append_only_snapshots_and_redacts_sensitive_review(self):
        uci_config = """config global
	option enabled '1'
	option node 'secret_node'

config nodes 'secret_node'
	option remarks 'Secret Node'
	option type 'Xray'
	option protocol 'trojan'
	option address 'secret.example.com'
	option port '443'
	option password 'super-secret'
"""

        first = import_passwall2_uci(self.profile, uci_config)
        second = import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        self.assertEqual(self.profile.import_snapshots.count(), 2)
        latest_snapshot = self.profile.latest_import_snapshot
        self.assertEqual(second["snapshot"].pk, latest_snapshot.pk)
        self.assertTrue(latest_snapshot.contains_sensitive_values)
        self.assertIn("super-secret", latest_snapshot.raw_uci)
        self.assertNotIn("super-secret", latest_snapshot.redacted_uci)
        self.assertIn("[redacted]", latest_snapshot.redacted_uci)
        self.assertEqual(first["warnings"][-1]["code"], "sensitive-import-redacted")
        self.assertNotIn("super-secret", self.profile.imported_config_diff)
        self.assertFalse(latest_snapshot.has_unresolved_conflicts)
        self.assertEqual(latest_snapshot.unresolved_conflicts, [])
        self.assertEqual(latest_snapshot.conflict_resolution_state, "clean")

    def test_import_global_other_maps_managed_fields_and_preserves_raw_fallback(self):
        # Arrange
        uci_config = """config global
	option enabled '1'
	option node 'rulenode'

config global_other
	option auto_detection_time 'ping'
	option show_node_info '1'
	option packet_steering '1'
	option tcp_ping_method 'native'

config nodes 'rulenode'
	option remarks 'Rule Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'edge.example.com'
	option port '443'
	option uuid '11111111-1111-1111-1111-111111111111'
"""

        # Act
        result = import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        # Assert
        self.assertEqual(result["warnings"], [])
        self.assertEqual(self.profile.auto_detection_time, "ping")
        self.assertTrue(self.profile.show_node_info)
        self.assertTrue(self.profile.packet_steering)
        self.assertEqual(len(self.profile.raw_sections), 1)
        self.assertEqual(self.profile.raw_sections[0]["type"], "global_other")
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
            ["tcp_ping_method"],
        )
        self.assertNotIn(
            "auto_detection_time",
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
        )
        self.assertNotIn(
            "show_node_info",
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
        )
        self.assertNotIn(
            "packet_steering",
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
        )

        rendered = render_passwall2_profile(self.profile)
        self.assertEqual(rendered.splitlines().count("config global_other"), 2)
        self.assertIn("\toption auto_detection_time 'ping'", rendered)
        self.assertIn("\toption show_node_info '1'", rendered)
        self.assertIn("\toption packet_steering '1'", rendered)
        self.assertIn("\toption tcp_ping_method 'native'", rendered)

    def test_single_global_other_fallback_does_not_block_staged_management(self):
        uci_config = """config global
	option enabled '1'
	option node 'rulenode'

config global_other
	option auto_detection_time 'ping'
	option tcp_ping_method 'native'

config nodes 'rulenode'
	option remarks 'Rule Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'edge.example.com'
	option port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()
        self.profile.management_mode = MANAGEMENT_MODE_STAGED

        self.profile.save()
        self.profile.refresh_from_db()

        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_STAGED)
        self.assertTrue(self.profile.raw_sections[0].get("managed_singleton_fallback"))

    def test_import_global_forwarding_maps_accept_icmp_only(self):
        uci_config = """config global
	option enabled '1'
	option node 'rulenode'

config global_forwarding
	option accept_icmp '1'
	option prefer_nft '0'
	option tcp_redir_ports '1000:2000'

config nodes 'rulenode'
	option remarks 'Rule Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'edge.example.com'
	option port '443'
"""

        result = import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        self.assertEqual(result["warnings"], [])
        self.assertTrue(self.profile.accept_icmp)
        self.assertTrue(self.profile.prefer_nft)
        self.assertEqual(len(self.profile.raw_sections), 1)
        self.assertEqual(self.profile.raw_sections[0]["type"], "global_forwarding")
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
            ["prefer_nft", "tcp_redir_ports"],
        )
        self.assertNotIn(
            "accept_icmp",
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
        )

        rendered = render_passwall2_profile(self.profile)
        self.assertEqual(rendered.splitlines().count("config global_forwarding"), 2)
        self.assertIn("\toption accept_icmp '1'", rendered)
        self.assertIn("\toption prefer_nft '1'", rendered)
        self.assertIn("\toption prefer_nft '0'", rendered)
        self.assertIn("\toption tcp_redir_ports '1:65535'", rendered)
        self.assertIn("\toption tcp_redir_ports '1000:2000'", rendered)

    def test_single_global_forwarding_fallback_does_not_block_staged_management(self):
        uci_config = """config global
	option enabled '1'
	option node 'rulenode'

config global_forwarding
	option accept_icmp '1'
	option prefer_nft '0'

config nodes 'rulenode'
	option remarks 'Rule Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'edge.example.com'
	option port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()
        self.profile.management_mode = MANAGEMENT_MODE_STAGED

        self.profile.save()
        self.profile.refresh_from_db()

        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_STAGED)
        self.assertTrue(self.profile.raw_sections[0].get("managed_singleton_fallback"))

    def test_import_resets_missing_managed_singleton_fields_to_defaults(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Current Main Node",
            client_type="Xray",
            protocol="vmess",
            address="current-main-node.example.com",
            port=443,
        )
        self.profile.enabled = True
        self.profile.localhost_proxy = True
        self.profile.client_proxy = True
        self.profile.socks_enabled = True
        self.profile.acl_enable = True
        self.profile.main_node = node
        self.profile.direct_dns_protocol = "tcp"
        self.profile.direct_dns_query_strategy = "UseIPv6"
        self.profile.remote_dns_protocol = "udp"
        self.profile.remote_dns = "9.9.9.9"
        self.profile.remote_dns_query_strategy = "UseIP"
        self.profile.dns_hosts = "old.example.com 10.0.0.1"
        self.profile.loglevel = "warning"
        self.profile.auto_detection_time = "ping"
        self.profile.show_node_info = True
        self.profile.packet_steering = True
        self.profile.accept_icmp = True
        self.profile.save()
        uci_config = """config global
	option enabled '0'

config nodes 'onlynode'
	option remarks 'Only Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'only.example.com'
	option port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        self.assertFalse(self.profile.enabled)
        self.assertTrue(self.profile.localhost_proxy)
        self.assertTrue(self.profile.client_proxy)
        self.assertFalse(self.profile.socks_enabled)
        self.assertFalse(self.profile.acl_enable)
        self.assertEqual(self.profile.direct_dns_protocol, "auto")
        self.assertEqual(self.profile.direct_dns_query_strategy, "UseIP")
        self.assertEqual(self.profile.remote_dns_protocol, "tcp")
        self.assertEqual(self.profile.remote_dns, "1.1.1.1")
        self.assertEqual(self.profile.remote_dns_query_strategy, "UseIPv4")
        self.assertEqual(self.profile.dns_hosts, DEFAULT_DNS_HOSTS)
        self.assertEqual(self.profile.loglevel, "error")
        self.assertEqual(self.profile.auto_detection_time, "tcping")
        self.assertFalse(self.profile.show_node_info)
        self.assertFalse(self.profile.packet_steering)
        self.assertFalse(self.profile.accept_icmp)
        self.assertIsNone(self.profile.main_node)

    def test_import_resets_missing_global_forwarding_section_to_default(self):
        self.profile.accept_icmp = True
        self.profile.save()
        uci_config = """config global
	option enabled '0'

config nodes 'onlynode'
	option remarks 'Only Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'only.example.com'
	option port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        self.assertFalse(self.profile.accept_icmp)

    def test_import_resets_missing_global_other_section_to_defaults(self):
        self.profile.auto_detection_time = "ping"
        self.profile.show_node_info = True
        self.profile.packet_steering = True
        self.profile.save()
        uci_config = """config global
	option enabled '0'

config nodes 'onlynode'
	option remarks 'Only Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'only.example.com'
	option port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        self.assertEqual(self.profile.auto_detection_time, "tcping")
        self.assertFalse(self.profile.show_node_info)
        self.assertFalse(self.profile.packet_steering)

    def test_renderer_no_longer_uses_legacy_raw_accept_icmp_fallback_at_runtime(self):
        Passwall2Profile.objects.filter(pk=self.profile.pk).update(
            accept_icmp=False,
            raw_sections=[
                {
                    "type": "global_forwarding",
                    "name": "",
                    "entries": [
                        {"kind": "option", "key": "accept_icmp", "value": "1"},
                        {
                            "kind": "option",
                            "key": "tcp_redir_ports",
                            "value": "1000:2000",
                        },
                    ],
                }
            ],
        )
        self.profile.refresh_from_db()

        rendered = render_passwall2_profile(self.profile)

        self.assertEqual(rendered.splitlines().count("config global_forwarding"), 2)
        self.assertEqual(rendered.count("\toption accept_icmp '0'"), 1)
        self.assertEqual(rendered.count("\toption accept_icmp '1'"), 1)
        self.assertIn("\toption tcp_redir_ports '1000:2000'", rendered)

        latest_snapshot = Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
        )
        self.assertFalse(latest_snapshot.has_unresolved_conflicts)

        migrate_path = (
            "openwisp_vpn_plugin.migrations."
            "0014_normalize_legacy_accept_icmp_raw_sections"
        )
        migration_module = importlib.import_module(migrate_path)
        legacy_accept_icmp = migration_module._get_legacy_accept_icmp_value(
            self.profile.raw_sections,
            preserve_duplicate_conflicts=False,
        )
        normalized_raw_sections = migration_module._normalize_raw_sections(
            self.profile.raw_sections,
            preserve_duplicate_conflicts=False,
        )

        self.assertTrue(legacy_accept_icmp)
        self.assertEqual(
            normalized_raw_sections,
            [
                {
                    "type": "global_forwarding",
                    "name": "",
                    "entries": [
                        {
                            "kind": "option",
                            "key": "tcp_redir_ports",
                            "value": "1000:2000",
                        }
                    ],
                }
            ],
        )

    def test_legacy_accept_icmp_helpers_preserve_duplicate_global_forwarding_conflicts(
        self,
    ):
        raw_sections = [
            {
                "type": "global_forwarding",
                "name": "",
                "entries": [
                    {"kind": "option", "key": "accept_icmp", "value": "1"},
                    {
                        "kind": "option",
                        "key": "tcp_redir_ports",
                        "value": "1000:2000",
                    },
                ],
            }
        ]
        Passwall2Profile.objects.filter(pk=self.profile.pk).update(
            accept_icmp=False,
            raw_sections=raw_sections,
        )
        self.profile.refresh_from_db()
        latest_snapshot = Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
            has_unresolved_conflicts=True,
            conflict_resolution_state=Passwall2ImportSnapshot.CONFLICT_STATE_UNACKNOWLEDGED,
            unresolved_conflicts=[
                {
                    "kind": "duplicate-managed-singleton",
                    "section_type": "global_forwarding",
                    "code": "duplicate-imported-global_forwarding",
                }
            ],
        )

        migrate_path = (
            "openwisp_vpn_plugin.migrations."
            "0014_normalize_legacy_accept_icmp_raw_sections"
        )
        migration_module = importlib.import_module(migrate_path)

        preserve_duplicate_conflicts = (
            migration_module._has_duplicate_global_forwarding_conflict(
                latest_snapshot.unresolved_conflicts
            )
        )

        legacy_accept_icmp = migration_module._get_legacy_accept_icmp_value(
            self.profile.raw_sections,
            preserve_duplicate_conflicts=preserve_duplicate_conflicts,
        )
        normalized_raw_sections = migration_module._normalize_raw_sections(
            self.profile.raw_sections,
            preserve_duplicate_conflicts=preserve_duplicate_conflicts,
        )

        self.assertTrue(preserve_duplicate_conflicts)
        self.assertIsNone(legacy_accept_icmp)
        self.assertEqual(normalized_raw_sections, raw_sections)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.accept_icmp)
        self.assertEqual(self.profile.raw_sections, raw_sections)

    def test_import_reconciles_existing_children_without_destructive_replacement(self):
        existing_node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Existing Node",
            remarks="Existing Node",
            client_type="Xray",
            protocol="vmess",
            address="old.example.com",
            port=443,
            uci_name="existingnode",
        )
        preserved_node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Preserved Node",
            remarks="Preserved Node",
            client_type="Xray",
            protocol="vmess",
            address="preserved.example.com",
            port=444,
            uci_name="preservednode",
        )
        existing_subscription = Passwall2Subscription.objects.create(
            profile=self.profile,
            name="Existing Feed",
            url="https://old.example.com/sub.txt",
            uci_name="sub_main",
        )
        existing_socks = Passwall2SocksService.objects.create(
            profile=self.profile,
            name="Existing Socks",
            node=existing_node,
            port=1080,
            uci_name="socksa",
        )
        uci_config = """config global
	option enabled '1'
	option node 'existingnode'

config subscribe_list 'sub_main'
	option remark 'Existing Feed'
	option url 'https://new.example.com/sub.txt'

config socks 'socksa'
	option enabled '1'
	option node 'existingnode'
	option port '1081'

config nodes 'existingnode'
	option remarks 'Existing Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'new.example.com'
	option port '8443'
"""

        result = import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()
        existing_node.refresh_from_db()
        preserved_node.refresh_from_db()
        existing_subscription.refresh_from_db()
        existing_socks.refresh_from_db()

        self.assertEqual(existing_node.address, "new.example.com")
        self.assertEqual(existing_node.port, 8443)
        self.assertEqual(existing_subscription.url, "https://new.example.com/sub.txt")
        self.assertEqual(existing_socks.port, 1081)
        self.assertEqual(existing_socks.node_id, existing_node.id)
        self.assertTrue(self.profile.nodes.filter(pk=preserved_node.pk).exists())
        warning_codes = {warning["code"] for warning in result["warnings"]}
        self.assertIn("preserved-existing-nodes", warning_codes)
        self.assertEqual(
            result["reconcile_summary"]["nodes"]["counts"]["updated"],
            1,
        )
        self.assertEqual(
            result["reconcile_summary"]["nodes"]["counts"]["preserved"],
            1,
        )

    def test_import_warns_and_deduplicates_managed_global_sections(self):
        uci_config = """config global
\toption enabled '1'
\toption node 'firstnode'
\toption remote_dns '1.1.1.1'

config global
\toption enabled '0'
\toption node 'secondnode'
\toption remote_dns '8.8.8.8'

config nodes 'firstnode'
\toption remarks 'First Node'
\toption type 'Xray'
\toption protocol 'vmess'
\toption address 'first.example.com'
\toption port '443'
"""

        result = import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        self.assertEqual(len(result["warnings"]), 1)
        self.assertEqual(
            result["warnings"][0]["code"],
            "duplicate-imported-global",
        )
        self.assertEqual(self.profile.enabled, True)
        self.assertEqual(self.profile.remote_dns, "1.1.1.1")
        self.assertEqual(self.profile.main_node.uci_name, "firstnode")
        self.assertEqual(len(self.profile.raw_sections), 1)
        self.assertEqual(self.profile.raw_sections[0]["type"], "global")
        latest_snapshot = self.profile.latest_import_snapshot
        self.assertTrue(latest_snapshot.has_unresolved_conflicts)
        self.assertEqual(latest_snapshot.conflict_resolution_state, "unacknowledged")
        self.assertEqual(
            latest_snapshot.unresolved_conflicts[0]["code"],
            "duplicate-imported-global",
        )

        rendered = render_passwall2_profile(self.profile)
        self.assertEqual(rendered.splitlines().count("config global"), 2)

    def test_duplicate_managed_singletons_block_staged_or_live_management(self):
        uci_config = """config global
\toption enabled '1'
\toption node 'firstnode'
\toption remote_dns '1.1.1.1'

config global
\toption enabled '0'
\toption node 'secondnode'
\toption remote_dns '8.8.8.8'

config nodes 'firstnode'
\toption remarks 'First Node'
\toption type 'Xray'
\toption protocol 'vmess'
\toption address 'first.example.com'
\toption port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_STAGED,
                raw_sections=json.dumps(self.profile.raw_sections),
            ),
            instance=self.profile,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("management_mode", form.errors)

    def test_form_uses_instance_raw_sections_when_field_is_not_posted(self):
        self.profile.raw_sections = [{"type": "global", "name": "", "entries": []}]
        self.profile.save()
        form_data = self._build_profile_form_data(
            management_mode=MANAGEMENT_MODE_STAGED
        )
        form_data.pop("raw_sections", None)
        form = Passwall2ProfileAdminForm(
            data=form_data,
            instance=self.profile,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("management_mode", form.errors)

    def test_form_ignores_forged_raw_sections_post_value(self):
        self.profile.raw_sections = [{"type": "global", "name": "", "entries": []}]
        self.profile.save()
        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_STAGED,
                raw_sections=json.dumps([]),
            ),
            instance=self.profile,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("management_mode", form.errors)

    def test_duplicate_imported_global_forwarding_sections_are_preserved_and_blocked(
        self,
    ):
        uci_config = """config global
	option enabled '1'
	option node 'firstnode'

config global_forwarding
	option accept_icmp '1'
	option prefer_nft '1'
	option tcp_proxy_way 'redirect'

config global_forwarding
	option accept_icmp '0'
	option prefer_nft '0'
	option tcp_proxy_way 'tproxy'

config nodes 'firstnode'
	option remarks 'First Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'first.example.com'
	option port '443'
"""

        result = import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        self.assertEqual(len(result["warnings"]), 1)
        self.assertEqual(
            result["warnings"][0]["code"],
            "duplicate-imported-global_forwarding",
        )
        self.assertTrue(self.profile.accept_icmp)
        self.assertTrue(self.profile.prefer_nft)
        self.assertEqual(self.profile.tcp_proxy_way, "redirect")
        self.assertEqual(len(self.profile.raw_sections), 2)
        self.assertEqual(self.profile.raw_sections[0]["type"], "global_forwarding")
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
            ["prefer_nft", "tcp_proxy_way"],
        )
        self.assertEqual(self.profile.raw_sections[1]["type"], "global_forwarding")
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[1]["entries"]],
            ["accept_icmp", "prefer_nft", "tcp_proxy_way"],
        )

        rendered = render_passwall2_profile(self.profile)
        self.assertEqual(rendered.splitlines().count("config global_forwarding"), 3)
        self.assertEqual(rendered.count("\toption accept_icmp '1'"), 1)
        self.assertEqual(rendered.count("\toption accept_icmp '0'"), 1)

        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_STAGED,
                raw_sections=json.dumps(self.profile.raw_sections),
            ),
            instance=self.profile,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("management_mode", form.errors)

    def test_duplicate_imported_global_other_sections_are_preserved_and_blocked(self):
        uci_config = """config global
	option enabled '1'
	option node 'firstnode'

config global_other
	option auto_detection_time 'tcping'
	option show_node_info '1'
	option packet_steering '1'

config global_other
	option auto_detection_time 'ping'
	option show_node_info '0'
	option tcp_ping_method 'native'

config nodes 'firstnode'
	option remarks 'First Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'first.example.com'
	option port '443'
"""

        result = import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()

        self.assertEqual(len(result["warnings"]), 1)
        self.assertEqual(
            result["warnings"][0]["code"],
            "duplicate-imported-global_other",
        )
        self.assertEqual(self.profile.auto_detection_time, "tcping")
        self.assertTrue(self.profile.show_node_info)
        self.assertTrue(self.profile.packet_steering)
        self.assertEqual(len(self.profile.raw_sections), 1)
        self.assertEqual(self.profile.raw_sections[0]["type"], "global_other")
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
            ["auto_detection_time", "show_node_info", "tcp_ping_method"],
        )

        latest_snapshot = self.profile.latest_import_snapshot
        self.assertTrue(latest_snapshot.has_unresolved_conflicts)
        self.assertEqual(
            latest_snapshot.unresolved_conflicts[0]["code"],
            "duplicate-imported-global_other",
        )

        rendered = render_passwall2_profile(self.profile)
        self.assertEqual(rendered.splitlines().count("config global_other"), 2)
        self.assertIn("\toption packet_steering '1'", rendered)
        self.assertIn("\toption tcp_ping_method 'native'", rendered)

        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_STAGED,
                raw_sections=json.dumps(self.profile.raw_sections),
            ),
            instance=self.profile,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("management_mode", form.errors)

    def test_template_binding_policy_attaches_only_for_active_managed_profile(self):
        decision = evaluate_template_binding(
            has_profile=True,
            profile_is_management_enabled=True,
            device_is_deactivated=False,
            config_is_deactivating=False,
            has_deactivation_lock=False,
            has_template=False,
            config_has_data=True,
            config_status="applied",
        )

        self.assertEqual(decision["reason"], "management-enabled")
        self.assertTrue(decision["should_attach"])
        self.assertEqual(decision["template_action"], "attached")
        self.assertFalse(decision["should_set_config_deactivated"])

    def test_template_binding_policy_detaches_and_deactivates_empty_config(self):
        decision = evaluate_template_binding(
            has_profile=True,
            profile_is_management_enabled=True,
            device_is_deactivated=True,
            config_is_deactivating=False,
            has_deactivation_lock=False,
            has_template=True,
            config_has_data=False,
            config_status="modified",
        )

        self.assertEqual(decision["reason"], "device-deactivated")
        self.assertFalse(decision["should_attach"])
        self.assertEqual(decision["template_action"], "detached")
        self.assertTrue(decision["should_set_config_deactivated"])

    def test_import_conflict_policy_reports_duplicate_singleton_warnings(self):
        decision = evaluate_import_conflicts(
            {
                "global": [{"type": "global"}, {"type": "global"}],
                "global_forwarding": [
                    {"type": "global_forwarding"},
                    {"type": "global_forwarding"},
                ],
            }
        )

        self.assertEqual(len(decision["warnings"]), 2)
        self.assertEqual(decision["warnings"][0]["level"], "warning")
        self.assertEqual(len(decision["unresolved_conflicts"]), 2)
        self.assertEqual(
            decision["unresolved_conflicts"][0]["kind"],
            "duplicate-managed-singleton",
        )
        self.assertEqual(
            decision["operator_actions"][0]["code"], "review-imported-diff"
        )

    def test_shared_baseline_eligibility_policy_allows_clean_device_bound_profile(self):
        decision = evaluate_shared_baseline_eligibility(
            latest_import_snapshot_contains_sensitive_values=False,
            latest_import_snapshot_has_unresolved_conflicts=False,
            legacy_import_review_fallback_without_snapshot=False,
            raw_sections=[],
            latest_import_unresolved_conflicts=[],
        )

        self.assertTrue(decision["is_eligible"])
        self.assertEqual(decision["blocked_reasons"], [])
        self.assertEqual(decision["codes"], [])

    def test_profile_shared_baseline_eligibility_blocks_sensitive_latest_snapshot(self):
        Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
            contains_sensitive_values=True,
        )

        decision = self.profile.shared_baseline_eligibility

        self.assertFalse(decision["is_eligible"])
        self.assertIn("sensitive-import-snapshot", decision["codes"])

    def test_shared_baseline_eligibility_policy_blocks_legacy_import_fallback_without_snapshot(
        self,
    ):
        decision = evaluate_shared_baseline_eligibility(
            latest_import_snapshot_contains_sensitive_values=False,
            latest_import_snapshot_has_unresolved_conflicts=False,
            legacy_import_review_fallback_without_snapshot=True,
            raw_sections=[],
            latest_import_unresolved_conflicts=[],
        )

        self.assertFalse(decision["is_eligible"])
        self.assertEqual(
            decision["codes"],
            ["legacy-import-review-fallback-without-snapshot"],
        )
        self.assertEqual(
            decision["blocked_reasons"][0]["details"]["source"],
            "legacy-last-imported-uci-fallback",
        )

    def test_profile_shared_baseline_eligibility_blocks_unresolved_conflicts_even_if_acknowledged(
        self,
    ):
        admin_user = self._create_admin_user()
        Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
            has_unresolved_conflicts=True,
            unresolved_conflicts=[
                {
                    "code": "duplicate-imported-global",
                    "kind": "duplicate-managed-singleton",
                    "section_type": "global",
                }
            ],
            conflict_resolution_state=Passwall2ImportSnapshot.CONFLICT_STATE_ACKNOWLEDGED,
            conflict_acknowledged_by=admin_user,
            conflict_acknowledged_at=timezone.now(),
            conflict_acknowledgement_reason="Acknowledged only for current device review.",
        )

        decision = self.profile.shared_baseline_eligibility

        self.assertFalse(decision["is_eligible"])
        self.assertIn("unresolved-import-conflicts", decision["codes"])
        self.assertIn(
            "duplicate-singleton-or-raw-managed-ambiguity",
            decision["codes"],
        )

    def test_profile_shared_baseline_eligibility_blocks_raw_content_and_ambiguity(
        self,
    ):
        Passwall2Profile.objects.filter(pk=self.profile.pk).update(
            raw_sections=[
                {
                    "type": "global_forwarding",
                    "name": "",
                    "entries": [
                        {"kind": "option", "key": "accept_icmp", "value": "1"},
                        {
                            "kind": "option",
                            "key": "tcp_redir_ports",
                            "value": "1000:2000",
                        },
                    ],
                }
            ]
        )
        self.profile.refresh_from_db()

        decision = self.profile.shared_baseline_eligibility

        self.assertFalse(decision["is_eligible"])
        self.assertIn("device-local-preserved-raw-content", decision["codes"])
        self.assertIn(
            "duplicate-singleton-or-raw-managed-ambiguity",
            decision["codes"],
        )

    def test_profile_shared_baseline_eligibility_blocks_legacy_imported_profile_without_snapshot_history(
        self,
    ):
        Passwall2Profile.objects.filter(pk=self.profile.pk).update(
            last_imported_uci="config global\n\toption enabled '1'\n"
        )
        self.profile.refresh_from_db()

        decision = self.profile.shared_baseline_eligibility

        self.assertFalse(decision["is_eligible"])
        self.assertIn(
            "legacy-import-review-fallback-without-snapshot",
            decision["codes"],
        )
        self.assertEqual(
            decision["blocked_reasons"][0]["details"]["source"],
            "legacy-last-imported-uci-fallback",
        )

    def test_publication_policy_requires_main_node_when_enabled(self):
        decision = evaluate_profile_publication_requirements(
            profile_is_enabled=True,
            has_main_node=False,
        )

        self.assertEqual(len(decision["blocked_errors"]), 1)
        self.assertEqual(decision["blocked_errors"][0]["code"], "main-node-required")

    def test_publication_policy_rejects_disabled_main_node(self):
        decision = evaluate_profile_publication_requirements(
            profile_is_enabled=False,
            has_main_node=True,
            main_node_belongs_to_profile=True,
            main_node_is_enabled=False,
        )

        self.assertEqual(len(decision["blocked_errors"]), 1)
        self.assertEqual(decision["blocked_errors"][0]["code"], "main-node-disabled")

    def test_config_refresh_policy_blocks_while_deactivation_lock_is_set(self):
        decision = evaluate_config_refresh(
            has_profile=True,
            profile_is_management_enabled=True,
            device_is_deactivated=False,
            config_is_deactivating=False,
            has_deactivation_lock=True,
        )

        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "deactivation-lock")

    def test_reenable_policy_clears_deactivation_lock_only_from_disabled(self):
        self.assertTrue(
            should_clear_deactivation_lock(
                previous_management_mode=MANAGEMENT_MODE_DISABLED,
                current_management_mode=MANAGEMENT_MODE_STAGED,
            )
        )
        self.assertFalse(
            should_clear_deactivation_lock(
                previous_management_mode=MANAGEMENT_MODE_STAGED,
                current_management_mode=MANAGEMENT_MODE_LIVE,
            )
        )

    def test_config_deactivation_lock_policy_requires_managed_profile_or_template(
        self,
    ):
        self.assertFalse(
            should_lock_passwall2_sync(
                profile_is_management_enabled=False,
                has_template=False,
            )
        )
        self.assertTrue(
            should_lock_passwall2_sync(
                profile_is_management_enabled=True,
                has_template=False,
            )
        )
        self.assertTrue(
            should_lock_passwall2_sync(
                profile_is_management_enabled=False,
                has_template=True,
            )
        )

    def test_management_mode_transition_policy_requires_confirmation_after_staging(
        self,
    ):
        transition = evaluate_management_mode_transition(
            requested_management_mode=MANAGEMENT_MODE_LIVE,
            raw_sections=[],
            original_management_mode=MANAGEMENT_MODE_STAGED,
        )

        self.assertEqual(transition["blocked_errors"], [])
        self.assertTrue(transition["requires_live_confirmation"])
        self.assertEqual(len(transition["operator_actions"]), 1)
        self.assertEqual(
            transition["operator_actions"][0]["code"],
            "confirm-live-takeover",
        )

    def test_management_mode_transition_policy_blocks_unresolved_import_conflicts(
        self,
    ):
        transition = evaluate_management_mode_transition(
            requested_management_mode=MANAGEMENT_MODE_STAGED,
            raw_sections=[],
            original_management_mode=MANAGEMENT_MODE_DISABLED,
            has_unresolved_import_conflicts=True,
        )

        self.assertEqual(len(transition["blocked_errors"]), 1)
        self.assertEqual(
            transition["blocked_errors"][0]["code"],
            "unresolved-import-conflicts",
        )

    def test_model_validation_blocks_live_without_staged_transition(self):
        self.profile.management_mode = MANAGEMENT_MODE_LIVE

        with self.assertRaises(ValidationError) as error:
            self.profile.full_clean()

        self.assertIn("management_mode", error.exception.message_dict)

    def test_save_blocks_live_without_staged_transition(self):
        self.profile.management_mode = MANAGEMENT_MODE_LIVE

        with self.assertRaises(ValidationError) as error:
            self.profile.save()

        self.assertIn("management_mode", error.exception.message_dict)

    def test_save_blocks_staged_with_duplicate_managed_singletons(self):
        self.profile.raw_sections = [{"type": "global", "name": "", "entries": []}]
        self.profile.management_mode = MANAGEMENT_MODE_STAGED

        with self.assertRaises(ValidationError) as error:
            self.profile.save()

        self.assertIn("management_mode", error.exception.message_dict)

    def test_save_blocks_staged_with_duplicate_global_other_singletons(self):
        self.profile.raw_sections = [
            {"type": "global_other", "name": "", "entries": []},
            {"type": "global_other", "name": "secondary", "entries": []},
        ]
        self.profile.management_mode = MANAGEMENT_MODE_STAGED

        with self.assertRaises(ValidationError) as error:
            self.profile.save()

        self.assertIn("management_mode", error.exception.message_dict)

    def test_save_blocks_staged_with_stored_unresolved_import_conflicts(self):
        Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
            has_unresolved_conflicts=True,
            conflict_resolution_state="unacknowledged",
            unresolved_conflicts=[
                {
                    "code": "preserved-existing-nodes",
                    "kind": "preserved-existing-managed-sections",
                    "message": "Preserved existing nodes require review.",
                    "count": 1,
                    "items": [{"uci_name": "preservednode", "label": "Preserved Node"}],
                }
            ],
        )
        self.profile.management_mode = MANAGEMENT_MODE_STAGED

        with self.assertRaises(ValidationError) as error:
            self.profile.save()

        self.assertIn("management_mode", error.exception.message_dict)

    def test_import_persists_preserved_existing_objects_as_unresolved_conflicts(self):
        Passwall2Node.objects.create(
            profile=self.profile,
            name="Preserved Node",
            remarks="Preserved Node",
            client_type="Xray",
            protocol="vmess",
            address="preserved.example.com",
            port=444,
            uci_name="preservednode",
        )
        uci_config = """config global
\toption enabled '1'
\toption node 'existingnode'

config nodes 'existingnode'
\toption remarks 'Existing Node'
\toption type 'Xray'
\toption protocol 'vmess'
\toption address 'new.example.com'
\toption port '8443'
"""

        import_passwall2_uci(self.profile, uci_config)
        latest_snapshot = self.profile.latest_import_snapshot

        self.assertTrue(latest_snapshot.has_unresolved_conflicts)
        self.assertEqual(
            latest_snapshot.unresolved_conflicts[0]["code"],
            "preserved-existing-nodes",
        )
        self.assertEqual(latest_snapshot.unresolved_conflicts[0]["count"], 1)

    def test_import_reloads_latest_profile_row_before_saving(self):
        stale_profile = Passwall2Profile.objects.get(pk=self.profile.pk)
        Passwall2Profile.objects.filter(pk=self.profile.pk).update(
            notes="Preserve this newer note from the database row.",
        )
        uci_config = """config global
	option enabled '1'
	option node 'importnode'

config nodes 'importnode'
	option remarks 'Imported Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'import.example.com'
	option port '443'
"""

        import_passwall2_uci(stale_profile, uci_config)
        self.profile.refresh_from_db()

        self.assertEqual(
            self.profile.notes,
            "Preserve this newer note from the database row.",
        )

    def test_non_staff_user_cannot_acknowledge_latest_import_conflicts(self):
        non_staff_user = self._create_admin_user(superuser=False)
        non_staff_user.is_staff = False
        non_staff_user.save(update_fields=["is_staff"])
        uci_config = """config global
	option enabled '1'
	option node 'firstnode'

config global
	option enabled '0'
	option node 'secondnode'

config nodes 'firstnode'
	option remarks 'First Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'first.example.com'
	option port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()
        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_STAGED,
                acknowledge_latest_import_conflicts="on",
                latest_import_conflict_acknowledgement_reason=(
                    "Attempted acknowledgement without admin privileges."
                ),
            ),
            instance=self.profile,
            request_user=non_staff_user,
        )

        self.assertFalse(form.is_valid())
        self.assertIn(
            "A staff admin user is required",
            form.errors["acknowledge_latest_import_conflicts"][0],
        )

    def test_save_model_rechecks_staff_permission_before_acknowledging_conflicts(self):
        from django.contrib import admin

        admin_user = self._create_admin_user()
        uci_config = """config global
	option enabled '1'
	option node 'firstnode'

config global
	option enabled '0'
	option node 'secondnode'

config nodes 'firstnode'
	option remarks 'First Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'first.example.com'
	option port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()
        latest_snapshot = self.profile.latest_import_snapshot
        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_STAGED,
                acknowledge_latest_import_conflicts="on",
                latest_import_conflict_acknowledgement_reason=(
                    "Reviewed duplicate singleton fallback before save-time permission change."
                ),
            ),
            instance=self.profile,
            request_user=admin_user,
        )

        self.assertTrue(form.is_valid(), form.errors)
        admin_user.is_staff = False
        admin_user.save(update_fields=["is_staff"])
        request = self.request_factory.post(
            "/admin/openwisp_vpn_plugin/passwall2profile/"
        )
        request.user = admin_user
        model_admin = Passwall2ProfileAdmin(Passwall2Profile, admin.site)
        profile = form.save(commit=False)

        with self.assertRaises(ValidationError) as error:
            model_admin.save_model(request, profile, form, change=True)

        self.assertEqual(
            error.exception.code,
            LATEST_IMPORT_CONFLICTS_PERMISSION_DENIED_ON_SAVE_CODE,
        )
        self.profile.refresh_from_db()
        latest_snapshot.refresh_from_db()
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertEqual(
            latest_snapshot.conflict_resolution_state,
            latest_snapshot.CONFLICT_STATE_UNACKNOWLEDGED,
        )

    def test_acknowledged_latest_conflicts_allow_staged_and_live_transition(self):
        from django.contrib import admin

        admin_user = self._create_admin_user()
        uci_config = """config global
	option enabled '1'
	option node 'firstnode'

config global
	option enabled '0'
	option node 'secondnode'

config nodes 'firstnode'
	option remarks 'First Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'first.example.com'
	option port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()
        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_STAGED,
                acknowledge_latest_import_conflicts="on",
                latest_import_conflict_acknowledgement_reason=(
                    "Reviewed duplicate singleton fallback and keeping this slice device-bound."
                ),
            ),
            instance=self.profile,
            request_user=admin_user,
        )

        self.assertTrue(form.is_valid(), form.errors)
        request = self.request_factory.post(
            "/admin/openwisp_vpn_plugin/passwall2profile/"
        )
        request.user = admin_user
        self._attach_messages(request)
        model_admin = Passwall2ProfileAdmin(Passwall2Profile, admin.site)
        profile = form.save(commit=False)
        model_admin.save_model(request, profile, form, change=True)
        latest_snapshot = profile.latest_import_snapshot
        profile.refresh_from_db()
        latest_snapshot.refresh_from_db()

        self.assertEqual(latest_snapshot.conflict_resolution_state, "acknowledged")
        self.assertEqual(latest_snapshot.conflict_acknowledged_by_id, admin_user.id)
        self.assertTrue(latest_snapshot.conflict_acknowledged_at)
        self.assertIn(
            "Reviewed duplicate singleton",
            latest_snapshot.conflict_acknowledgement_reason,
        )
        self.assertFalse(profile.has_blocking_import_conflicts)

        profile.management_mode = MANAGEMENT_MODE_LIVE
        profile._original_management_mode = MANAGEMENT_MODE_STAGED
        profile._confirm_live_takeover = True
        profile.full_clean()

    def test_acknowledgement_save_fails_closed_if_latest_snapshot_changes(self):
        from django.contrib import admin

        admin_user = self._create_admin_user()
        conflicting_uci = """config global
	option enabled '1'
	option node 'firstnode'

config global
	option enabled '0'
	option node 'secondnode'

config nodes 'firstnode'
	option remarks 'First Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'first.example.com'
	option port '443'
"""

        original_snapshot = import_passwall2_uci(self.profile, conflicting_uci)[
            "snapshot"
        ]
        self.profile.refresh_from_db()
        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_STAGED,
                acknowledge_latest_import_conflicts="on",
                latest_import_conflict_acknowledgement_reason=(
                    "Reviewed duplicate singleton fallback and keeping this slice device-bound."
                ),
            ),
            instance=self.profile,
            request_user=admin_user,
        )

        self.assertTrue(form.is_valid(), form.errors)

        newer_snapshot = import_passwall2_uci(self.profile, conflicting_uci)["snapshot"]
        request = self.request_factory.post(
            "/admin/openwisp_vpn_plugin/passwall2profile/"
        )
        request.user = admin_user
        model_admin = Passwall2ProfileAdmin(Passwall2Profile, admin.site)
        profile = form.save(commit=False)

        with self.assertRaisesMessage(
            ValidationError, "latest import conflicts changed"
        ):
            model_admin.save_model(request, profile, form, change=True)

        self.profile.refresh_from_db()
        original_snapshot.refresh_from_db()
        newer_snapshot.refresh_from_db()

        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertEqual(
            original_snapshot.conflict_resolution_state,
            original_snapshot.CONFLICT_STATE_UNACKNOWLEDGED,
        )
        self.assertEqual(
            newer_snapshot.conflict_resolution_state,
            newer_snapshot.CONFLICT_STATE_UNACKNOWLEDGED,
        )

    def test_changeform_view_converts_latest_snapshot_save_race_into_admin_message(
        self,
    ):
        request = self.request_factory.post(
            f"/admin/openwisp_vpn_plugin/passwall2profile/{self.profile.pk}/change/"
        )
        request.user = self._create_admin_user()
        self._attach_messages(request)
        model_admin = Passwall2ProfileAdmin(Passwall2Profile, admin.site)

        with mock.patch.object(
            admin.ModelAdmin,
            "changeform_view",
            side_effect=ValidationError(
                "The latest import conflicts changed while saving.",
                code=LATEST_IMPORT_CONFLICTS_CHANGED_ON_SAVE_CODE,
            ),
        ):
            response = model_admin.changeform_view(
                request,
                object_id=str(self.profile.pk),
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, request.get_full_path())
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertEqual(
            stored_messages,
            ["The latest import conflicts changed while saving."],
        )

    def test_changeform_view_converts_no_longer_blocking_ack_message(self):
        request = self.request_factory.post(
            f"/admin/openwisp_vpn_plugin/passwall2profile/{self.profile.pk}/change/"
        )
        request.user = self._create_admin_user()
        self._attach_messages(request)
        model_admin = Passwall2ProfileAdmin(Passwall2Profile, admin.site)

        with mock.patch.object(
            admin.ModelAdmin,
            "changeform_view",
            side_effect=ValidationError(
                "The latest import conflicts no longer require acknowledgement.",
                code=LATEST_IMPORT_CONFLICTS_NO_LONGER_BLOCKING_ON_SAVE_CODE,
            ),
        ):
            response = model_admin.changeform_view(
                request,
                object_id=str(self.profile.pk),
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, request.get_full_path())
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertEqual(
            stored_messages,
            ["The latest import conflicts no longer require acknowledgement."],
        )

    def test_changeform_view_converts_acknowledgement_permission_error_into_message(
        self,
    ):
        request = self.request_factory.post(
            f"/admin/openwisp_vpn_plugin/passwall2profile/{self.profile.pk}/change/"
        )
        request.user = self._create_admin_user()
        self._attach_messages(request)
        model_admin = Passwall2ProfileAdmin(Passwall2Profile, admin.site)

        with mock.patch.object(
            admin.ModelAdmin,
            "changeform_view",
            side_effect=ValidationError(
                "A staff admin user is required to acknowledge the latest import conflicts.",
                code=LATEST_IMPORT_CONFLICTS_PERMISSION_DENIED_ON_SAVE_CODE,
            ),
        ):
            response = model_admin.changeform_view(
                request,
                object_id=str(self.profile.pk),
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, request.get_full_path())
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertEqual(
            stored_messages,
            [
                "A staff admin user is required to acknowledge the latest import conflicts."
            ],
        )

    def test_new_conflicting_import_reblocks_after_previous_acknowledgement(self):
        admin_user = self._create_admin_user()
        conflicting_uci = """config global
	option enabled '1'
	option node 'firstnode'

config global
	option enabled '0'
	option node 'secondnode'

config nodes 'firstnode'
	option remarks 'First Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'first.example.com'
	option port '443'
"""

        first = import_passwall2_uci(self.profile, conflicting_uci)
        first["snapshot"].acknowledge_conflicts(
            actor=admin_user,
            reason="Reviewed duplicate singleton fallback for this device.",
        )
        second = import_passwall2_uci(self.profile, conflicting_uci)
        self.profile.refresh_from_db()

        self.assertEqual(first["snapshot"].conflict_resolution_state, "acknowledged")
        self.assertEqual(second["snapshot"].conflict_resolution_state, "unacknowledged")
        self.assertTrue(self.profile.has_blocking_import_conflicts)

    def test_direct_snapshot_acknowledgement_requires_staff_actor(self):
        non_staff_user = self._create_admin_user(superuser=False)
        non_staff_user.is_staff = False
        non_staff_user.save(update_fields=["is_staff"])
        conflicting_uci = """config global
	option enabled '1'
	option node 'firstnode'

config global
	option enabled '0'
	option node 'secondnode'

config nodes 'firstnode'
	option remarks 'First Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'first.example.com'
	option port '443'
"""

        snapshot = import_passwall2_uci(self.profile, conflicting_uci)["snapshot"]

        with self.assertRaisesMessage(ValidationError, "staff admin user"):
            snapshot.acknowledge_conflicts(
                actor=non_staff_user,
                reason="Attempted direct acknowledgement without admin rights.",
            )

        snapshot.refresh_from_db()
        self.assertEqual(
            snapshot.conflict_resolution_state,
            snapshot.CONFLICT_STATE_UNACKNOWLEDGED,
        )

    def test_direct_snapshot_acknowledgement_requires_latest_snapshot(self):
        admin_user = self._create_admin_user()
        conflicting_uci = """config global
	option enabled '1'
	option node 'firstnode'

config global
	option enabled '0'
	option node 'secondnode'

config nodes 'firstnode'
	option remarks 'First Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'first.example.com'
	option port '443'
"""

        first_snapshot = import_passwall2_uci(self.profile, conflicting_uci)["snapshot"]
        latest_snapshot = import_passwall2_uci(self.profile, conflicting_uci)[
            "snapshot"
        ]

        with self.assertRaisesMessage(
            ValidationError, "Only the latest import snapshot"
        ):
            first_snapshot.acknowledge_conflicts(
                actor=admin_user,
                reason="Attempted to acknowledge a stale snapshot.",
            )

        first_snapshot.refresh_from_db()
        latest_snapshot.refresh_from_db()
        self.assertEqual(
            first_snapshot.conflict_resolution_state,
            first_snapshot.CONFLICT_STATE_UNACKNOWLEDGED,
        )
        self.assertEqual(
            latest_snapshot.conflict_resolution_state,
            latest_snapshot.CONFLICT_STATE_UNACKNOWLEDGED,
        )

    def test_create_profile_request_records_accepted_staged_intent_without_transition(
        self,
    ):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Requested Stage Node",
            client_type="Xray",
            protocol="vmess",
            address="stage-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)

        result = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )
        self.profile.refresh_from_db()
        config.refresh_from_db()
        request_record = result["request"]

        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertEqual(request_record.request_type, MANAGEMENT_MODE_STAGED)
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(config.templates.filter(pk=template.pk).exists())
        self.assertEqual(
            request_record.profile_state_snapshot["management_mode"],
            MANAGEMENT_MODE_DISABLED,
        )
        self.assertEqual(
            request_record.gate_outcome_snapshot["requested_management_mode"],
            MANAGEMENT_MODE_STAGED,
        )
        self.assertFalse(request_record.gate_outcome_snapshot["is_blocked"])

    def test_create_profile_request_requires_saved_profile_instance(self):
        unsaved_profile = Passwall2Profile(device=self.device)

        with self.assertRaisesMessage(
            ValidationError,
            "existing Passwall2 device profile instance",
        ):
            create_passwall2_profile_request(
                unsaved_profile,
                MANAGEMENT_MODE_STAGED,
            )

    def test_create_apply_job_requires_saved_request_record_instance(self):
        unsaved_request = Passwall2ProfileRequest(
            profile=self.profile,
            request_type=MANAGEMENT_MODE_STAGED,
            status=Passwall2ProfileRequest.STATUS_ACCEPTED,
            profile_state_snapshot={},
            gate_outcome_snapshot={},
        )

        with self.assertRaisesMessage(
            ValidationError,
            "existing Passwall2 request record instance",
        ):
            create_passwall2_profile_apply_job(unsaved_request)

    def test_create_profile_request_records_blocked_live_intent_without_bypass(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Requested Live Node",
            client_type="Xray",
            protocol="vmess",
            address="live-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)

        result = create_passwall2_profile_request(self.profile, MANAGEMENT_MODE_LIVE)
        self.profile.refresh_from_db()
        config.refresh_from_db()
        request_record = result["request"]

        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_BLOCKED)
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(config.templates.filter(pk=template.pk).exists())
        self.assertTrue(request_record.gate_outcome_snapshot["is_blocked"])
        self.assertIn(
            "live-requires-staged", request_record.gate_outcome_snapshot["codes"]
        )

    def test_create_profile_request_blocks_live_intent_on_unsupported_backend(self):
        Config.objects.create(
            device=self.device,
            backend=UNSUPPORTED_BACKEND,
            config={},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Unsupported Live Request Node",
            client_type="Xray",
            protocol="vmess",
            address="unsupported-live-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()

        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_LIVE,
        )["request"]

        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_BLOCKED)
        self.assertIn(
            "unsupported-backend",
            request_record.gate_outcome_snapshot["codes"],
        )
        self.assertEqual(
            request_record.gate_outcome_snapshot["config_refresh"],
            {"allowed": False, "reason": "unsupported-backend"},
        )
        self.assertEqual(
            request_record.gate_outcome_snapshot["lifecycle_gate_outcome"][
                "requested_management_mode"
            ],
            MANAGEMENT_MODE_LIVE,
        )

    def test_create_profile_request_blocks_live_intent_without_service_confirmation(
        self,
    ):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Live Confirm Node",
            client_type="Xray",
            protocol="vmess",
            address="live-confirm.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()

        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_LIVE,
        )["request"]

        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_BLOCKED)
        self.assertIn(
            "confirm-live-takeover",
            request_record.gate_outcome_snapshot["codes"],
        )

    def test_create_profile_request_accepts_live_intent_with_service_confirmation(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Confirmed Live Node",
            client_type="Xray",
            protocol="vmess",
            address="confirmed-live.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()

        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_LIVE,
            confirm_live_takeover=True,
        )["request"]

        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertNotIn(
            "confirm-live-takeover",
            request_record.gate_outcome_snapshot["codes"],
        )
        self.assertEqual(
            request_record.gate_outcome_snapshot["operator_actions"],
            [],
        )
        self.assertEqual(
            request_record.gate_outcome_snapshot["transition"]["operator_actions"],
            [],
        )

    def test_create_profile_request_records_blocked_unresolved_import_conflicts(self):
        Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
            has_unresolved_conflicts=True,
            conflict_resolution_state="unacknowledged",
            unresolved_conflicts=[
                {
                    "code": "preserved-existing-nodes",
                    "kind": "preserved-existing-managed-sections",
                    "message": "Preserved existing nodes require review.",
                    "count": 1,
                    "items": [{"uci_name": "preservednode", "label": "Preserved Node"}],
                }
            ],
        )

        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]

        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_BLOCKED)
        self.assertIn(
            "unresolved-import-conflicts",
            request_record.gate_outcome_snapshot["codes"],
        )
        self.assertTrue(
            request_record.profile_state_snapshot["has_blocking_import_conflicts"]
        )

    def test_create_profile_request_accepts_acknowledged_latest_import_conflicts(self):
        admin_user = self._create_admin_user()
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        uci_config = """config global
	option enabled '1'
	option node 'firstnode'
	option remote_dns '1.1.1.1'

config global
	option enabled '0'
	option node 'secondnode'
	option remote_dns '8.8.8.8'

config nodes 'firstnode'
	option remarks 'First Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'first.example.com'
	option port '443'
"""

        import_passwall2_uci(self.profile, uci_config)
        self.profile.refresh_from_db()
        latest_snapshot = self.profile.latest_import_snapshot
        latest_snapshot.acknowledge_conflicts(
            actor=admin_user,
            reason="Accepted for current device staged/live request flow review.",
        )

        staged_request = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]

        self.assertEqual(staged_request.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertNotIn(
            "unresolved-import-conflicts",
            staged_request.gate_outcome_snapshot["codes"],
        )
        self.assertNotIn(
            "duplicate-managed-singletons",
            staged_request.gate_outcome_snapshot["codes"],
        )

        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()

        live_request = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_LIVE,
            confirm_live_takeover=True,
        )["request"]

        self.assertEqual(live_request.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertNotIn(
            "unresolved-import-conflicts",
            live_request.gate_outcome_snapshot["codes"],
        )
        self.assertNotIn(
            "duplicate-managed-singletons",
            live_request.gate_outcome_snapshot["codes"],
        )

    def test_profile_request_records_are_append_only(self):
        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        request_record.status = Passwall2ProfileRequest.STATUS_BLOCKED

        with self.assertRaises(ValidationError) as error:
            request_record.save()

        self.assertIn("append-only", str(error.exception))

    def test_request_clean_blocks_invalid_config_refresh_shape(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Accepted Request Node",
            client_type="Xray",
            protocol="vmess",
            address="accepted-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        valid_request = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        self.assertEqual(valid_request.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertFalse(valid_request.gate_outcome_snapshot["is_blocked"])
        invalid_request = Passwall2ProfileRequest(
            profile=self.profile,
            request_type=MANAGEMENT_MODE_STAGED,
            status=Passwall2ProfileRequest.STATUS_ACCEPTED,
            profile_state_snapshot=valid_request.profile_state_snapshot,
            gate_outcome_snapshot={
                **valid_request.gate_outcome_snapshot,
                "config_refresh": {"allowed": True},
            },
        )

        with self.assertRaises(ValidationError) as error:
            invalid_request.full_clean()

        self.assertIn("gate_outcome_snapshot", error.exception.message_dict)

    def test_request_clean_blocks_mismatched_lifecycle_gate_snapshot(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Accepted Request Node",
            client_type="Xray",
            protocol="vmess",
            address="accepted-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        valid_request = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        self.assertEqual(valid_request.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertFalse(valid_request.gate_outcome_snapshot["is_blocked"])
        invalid_request = Passwall2ProfileRequest(
            profile=self.profile,
            request_type=MANAGEMENT_MODE_STAGED,
            status=Passwall2ProfileRequest.STATUS_ACCEPTED,
            profile_state_snapshot=valid_request.profile_state_snapshot,
            gate_outcome_snapshot={
                **valid_request.gate_outcome_snapshot,
                "lifecycle_gate_outcome": {
                    **valid_request.gate_outcome_snapshot["lifecycle_gate_outcome"],
                    "config_refresh": {"allowed": False, "reason": "tampered"},
                },
            },
        )

        with self.assertRaises(ValidationError) as error:
            invalid_request.full_clean()

        self.assertIn("gate_outcome_snapshot", error.exception.message_dict)

    def test_request_clean_blocks_accepted_record_without_lifecycle_evidence(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Accepted Request Node",
            client_type="Xray",
            protocol="vmess",
            address="accepted-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        valid_request = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        self.assertEqual(valid_request.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertFalse(valid_request.gate_outcome_snapshot["is_blocked"])
        invalid_request = Passwall2ProfileRequest(
            profile=self.profile,
            request_type=MANAGEMENT_MODE_STAGED,
            status=Passwall2ProfileRequest.STATUS_ACCEPTED,
            profile_state_snapshot=valid_request.profile_state_snapshot,
            gate_outcome_snapshot={
                **valid_request.gate_outcome_snapshot,
                "config_refresh": {},
                "lifecycle_gate_outcome": {},
            },
        )

        with self.assertRaises(ValidationError) as error:
            invalid_request.full_clean()

        self.assertIn("gate_outcome_snapshot", error.exception.message_dict)

    def test_request_clean_blocks_accepted_record_with_blocked_lifecycle_snapshot(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Accepted Request Node",
            client_type="Xray",
            protocol="vmess",
            address="accepted-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        valid_request = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        self.assertEqual(valid_request.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertFalse(valid_request.gate_outcome_snapshot["is_blocked"])
        invalid_request = Passwall2ProfileRequest(
            profile=self.profile,
            request_type=MANAGEMENT_MODE_STAGED,
            status=Passwall2ProfileRequest.STATUS_ACCEPTED,
            profile_state_snapshot=valid_request.profile_state_snapshot,
            gate_outcome_snapshot={
                **valid_request.gate_outcome_snapshot,
                "lifecycle_gate_outcome": {
                    **valid_request.gate_outcome_snapshot["lifecycle_gate_outcome"],
                    "is_blocked": True,
                    "codes": ["tampered"],
                    "blocked_errors": [
                        {
                            "level": "blocked",
                            "code": "tampered",
                            "message": "Tampered lifecycle gate.",
                        }
                    ],
                },
            },
        )

        with self.assertRaises(ValidationError) as error:
            invalid_request.full_clean()

        self.assertIn("gate_outcome_snapshot", error.exception.message_dict)

    def test_request_clean_blocks_accepted_record_with_top_level_blocked_codes(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Accepted Request Node",
            client_type="Xray",
            protocol="vmess",
            address="accepted-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        valid_request = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        self.assertEqual(valid_request.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertFalse(valid_request.gate_outcome_snapshot["is_blocked"])
        invalid_request = Passwall2ProfileRequest(
            profile=self.profile,
            request_type=MANAGEMENT_MODE_STAGED,
            status=Passwall2ProfileRequest.STATUS_ACCEPTED,
            profile_state_snapshot=valid_request.profile_state_snapshot,
            gate_outcome_snapshot={
                **valid_request.gate_outcome_snapshot,
                "codes": ["tampered"],
                "blocked_errors": [
                    {
                        "level": "blocked",
                        "code": "tampered",
                        "message": "Tampered top-level gate.",
                    }
                ],
            },
        )

        with self.assertRaises(ValidationError) as error:
            invalid_request.full_clean()

        self.assertIn("gate_outcome_snapshot", error.exception.message_dict)

    def test_apply_job_executes_accepted_staged_request_via_existing_publish_path(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Apply Job Node",
            client_type="Xray",
            protocol="vmess",
            address="apply-job.example.com",
            port=443,
        )
        admin_user = self._create_admin_user()
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)

        result = create_and_execute_passwall2_profile_apply_job(
            self.profile,
            requested_by=admin_user,
        )

        self.profile.refresh_from_db()
        config.refresh_from_db()
        request_record = result["request"]
        apply_job = result["apply_job"]

        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertEqual(apply_job.status, Passwall2ProfileApplyJob.STATUS_APPLIED)
        self.assertEqual(apply_job.request_id, request_record.pk)
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_STAGED)
        self.assertFalse(self.profile.publishes_to_live_path)
        self.assertEqual(self.profile.target_path, PASSWALL2_STAGING_TEMPLATE_PATH)
        self.assertTrue(config.templates.filter(pk=template.pk).exists())
        self.assertEqual(config.status, "modified")
        self.assertIsNotNone(apply_job.started_at)
        self.assertIsNotNone(apply_job.completed_at)
        self.assertEqual(
            apply_job.status_context["current_gate_outcome"][
                "requested_management_mode"
            ],
            MANAGEMENT_MODE_STAGED,
        )
        self.assertEqual(
            apply_job.status_context["lifecycle_gate_outcome"]["config_refresh"],
            {"allowed": True, "reason": "ok"},
        )
        recovery_record = result["recovery_record"]
        self.assertIsInstance(recovery_record, Passwall2ProfileRecoveryRecord)
        self.assertEqual(recovery_record.profile_id, self.profile.pk)
        self.assertEqual(recovery_record.request_id, request_record.pk)
        self.assertEqual(recovery_record.apply_job_id, apply_job.pk)
        self.assertEqual(recovery_record.actor_id, admin_user.pk)
        self.assertEqual(
            recovery_record.management_mode_before,
            MANAGEMENT_MODE_DISABLED,
        )
        self.assertEqual(
            recovery_record.target_path_before,
            PASSWALL2_STAGING_TEMPLATE_PATH,
        )
        self.assertEqual(
            recovery_record.rendered_config_hash_before,
            request_record.profile_state_snapshot["rendered_config_sha256"],
        )
        self.assertIn(
            f"Accepted staged request {request_record.pk}",
            recovery_record.recovery_source_summary,
        )
        self.assertEqual(recovery_record.rollout_result, None)
        self.assertEqual(recovery_record.rollout_job, None)

    def test_execute_apply_job_requires_saved_apply_job_instance(self):
        unsaved_request = Passwall2ProfileRequest(
            profile=self.profile,
            request_type=MANAGEMENT_MODE_STAGED,
            status=Passwall2ProfileRequest.STATUS_ACCEPTED,
            profile_state_snapshot={},
            gate_outcome_snapshot={},
        )
        unsaved_apply_job = Passwall2ProfileApplyJob(request=unsaved_request)

        with self.assertRaisesMessage(
            ValidationError,
            "existing Passwall2 staged apply job instance",
        ):
            execute_passwall2_profile_apply_job(unsaved_apply_job)

    def test_recovery_record_payload_requires_saved_instances(self):
        unsaved_profile = Passwall2Profile(device=self.device)

        with self.assertRaisesMessage(
            ValidationError,
            "existing Passwall2 device profile instance",
        ):
            build_passwall2_profile_recovery_record_payload(profile=unsaved_profile)

        with self.assertRaisesMessage(
            ValidationError,
            "existing Passwall2 device profile instance",
        ):
            record_passwall2_profile_recovery_record(profile=unsaved_profile)

        saved_profile = self.profile
        unsaved_request = Passwall2ProfileRequest(
            profile=saved_profile,
            request_type=MANAGEMENT_MODE_STAGED,
            status=Passwall2ProfileRequest.STATUS_ACCEPTED,
            profile_state_snapshot={},
            gate_outcome_snapshot={},
        )
        with self.assertRaisesMessage(
            ValidationError,
            "existing Passwall2 request record instance",
        ):
            build_passwall2_profile_recovery_record_payload(
                profile=saved_profile,
                request_record=unsaved_request,
            )

        saved_request = create_passwall2_profile_request(
            saved_profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        unsaved_apply_job = Passwall2ProfileApplyJob(request=saved_request)
        with self.assertRaisesMessage(
            ValidationError,
            "existing Passwall2 staged apply job instance",
        ):
            build_passwall2_profile_recovery_record_payload(
                profile=saved_profile,
                request_record=saved_request,
                apply_job=unsaved_apply_job,
            )

    def test_apply_job_blocks_when_device_is_deactivated(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Deactivated Apply Node",
            client_type="Xray",
            protocol="vmess",
            address="deactivated-apply.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        apply_job = create_passwall2_profile_apply_job(request_record)["apply_job"]
        self.device.deactivate()

        result = execute_passwall2_profile_apply_job(apply_job)

        self.profile.refresh_from_db()
        config.refresh_from_db()
        apply_job.refresh_from_db()
        self.assertEqual(
            result["apply_job"].status, Passwall2ProfileApplyJob.STATUS_BLOCKED
        )
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(config.templates.exists())
        self.assertIn(
            "device-deactivated",
            apply_job.status_context["lifecycle_gate_outcome"]["codes"],
        )
        self.assertEqual(
            apply_job.status_context["current_gate_outcome"][
                "requested_management_mode"
            ],
            MANAGEMENT_MODE_STAGED,
        )
        self.assertEqual(self.profile.recovery_records.count(), 0)

    def test_apply_job_blocks_when_config_disappears_after_request_acceptance(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="No Config Apply Node",
            client_type="Xray",
            protocol="vmess",
            address="no-config-apply.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        apply_job = create_passwall2_profile_apply_job(request_record)["apply_job"]
        config.delete()

        result = execute_passwall2_profile_apply_job(apply_job)

        self.profile.refresh_from_db()
        apply_job.refresh_from_db()
        self.assertEqual(
            result["apply_job"].status, Passwall2ProfileApplyJob.STATUS_BLOCKED
        )
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertIn(
            "no-config",
            apply_job.status_context["lifecycle_gate_outcome"]["codes"],
        )
        self.assertEqual(
            apply_job.status_context["lifecycle_gate_outcome"]["config_refresh"],
            {"allowed": False, "reason": "no-config"},
        )
        self.assertEqual(self.profile.recovery_records.count(), 0)

    def test_apply_job_blocks_when_backend_changes_after_request_acceptance(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Unsupported Backend Apply Node",
            client_type="Xray",
            protocol="vmess",
            address="unsupported-backend.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        apply_job = create_passwall2_profile_apply_job(request_record)["apply_job"]
        config.backend = UNSUPPORTED_BACKEND
        config.save(update_fields=["backend"])

        result = execute_passwall2_profile_apply_job(apply_job)

        self.profile.refresh_from_db()
        config.refresh_from_db()
        apply_job.refresh_from_db()
        self.assertEqual(
            result["apply_job"].status, Passwall2ProfileApplyJob.STATUS_BLOCKED
        )
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(config.templates.exists())
        self.assertIn(
            "unsupported-backend",
            apply_job.status_context["lifecycle_gate_outcome"]["codes"],
        )
        self.assertEqual(
            apply_job.status_context["lifecycle_gate_outcome"]["config_refresh"],
            {"allowed": False, "reason": "unsupported-backend"},
        )
        self.assertEqual(self.profile.recovery_records.count(), 0)

    def test_create_profile_request_blocks_staged_intent_on_unsupported_backend(self):
        Config.objects.create(
            device=self.device,
            backend=UNSUPPORTED_BACKEND,
            config={},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Unsupported Backend Request Node",
            client_type="Xray",
            protocol="vmess",
            address="unsupported-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()

        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]

        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_BLOCKED)
        self.assertIn(
            "unsupported-backend",
            request_record.gate_outcome_snapshot["codes"],
        )
        self.assertEqual(
            request_record.gate_outcome_snapshot["config_refresh"],
            {"allowed": False, "reason": "unsupported-backend"},
        )

    def test_create_profile_request_blocks_staged_intent_without_config_row(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="No Config Request Node",
            client_type="Xray",
            protocol="vmess",
            address="no-config-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()

        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]

        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_BLOCKED)
        self.assertIn(
            "no-config",
            request_record.gate_outcome_snapshot["codes"],
        )
        self.assertEqual(
            request_record.gate_outcome_snapshot["config_refresh"],
            {"allowed": False, "reason": "no-config"},
        )

    def test_create_and_execute_apply_job_stops_before_apply_on_unsupported_backend(
        self,
    ):
        Config.objects.create(
            device=self.device,
            backend=UNSUPPORTED_BACKEND,
            config={},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Unsupported Backend Wrapper Node",
            client_type="Xray",
            protocol="vmess",
            address="unsupported-wrapper.example.com",
            port=443,
        )
        admin_user = self._create_admin_user()
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()

        result = create_and_execute_passwall2_profile_apply_job(
            self.profile,
            requested_by=admin_user,
        )

        self.profile.refresh_from_db()
        self.assertEqual(
            result["request"].status,
            Passwall2ProfileRequest.STATUS_BLOCKED,
        )
        self.assertIn(
            "unsupported-backend",
            result["request"].gate_outcome_snapshot["codes"],
        )
        self.assertIsNone(result["apply_job"])
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)

    def test_apply_job_blocks_when_config_is_deactivating(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Deactivating Config Node",
            client_type="Xray",
            protocol="vmess",
            address="config-deactivating.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        apply_job = create_passwall2_profile_apply_job(request_record)["apply_job"]
        config.status = "deactivating"
        config.save()

        result = execute_passwall2_profile_apply_job(apply_job)

        self.profile.refresh_from_db()
        config.refresh_from_db()
        apply_job.refresh_from_db()
        self.assertEqual(
            result["apply_job"].status, Passwall2ProfileApplyJob.STATUS_BLOCKED
        )
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(config.templates.exists())
        self.assertIn(
            "config-deactivating",
            apply_job.status_context["lifecycle_gate_outcome"]["codes"],
        )
        self.assertEqual(
            apply_job.status_context["lifecycle_gate_outcome"]["config_refresh"],
            {"allowed": False, "reason": "config-deactivating"},
        )
        self.assertEqual(self.profile.recovery_records.count(), 0)

    def test_apply_job_blocks_when_deactivation_lock_is_set(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Locked Apply Node",
            client_type="Xray",
            protocol="vmess",
            address="locked-apply.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        apply_job = create_passwall2_profile_apply_job(request_record)["apply_job"]
        self.assertTrue(set_passwall2_deactivation_lock(config, locked=True))
        config.save()

        result = execute_passwall2_profile_apply_job(apply_job)

        self.profile.refresh_from_db()
        config.refresh_from_db()
        apply_job.refresh_from_db()
        self.assertEqual(
            result["apply_job"].status, Passwall2ProfileApplyJob.STATUS_BLOCKED
        )
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(config.templates.exists())
        self.assertIn(
            "deactivation-lock",
            apply_job.status_context["lifecycle_gate_outcome"]["codes"],
        )
        self.assertEqual(
            apply_job.status_context["lifecycle_gate_outcome"]["config_refresh"],
            {"allowed": False, "reason": "deactivation-lock"},
        )
        self.assertEqual(self.profile.recovery_records.count(), 0)

    def test_apply_job_creation_rejects_blocked_request_without_side_effects(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)
        Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
            has_unresolved_conflicts=True,
            conflict_resolution_state="unacknowledged",
            unresolved_conflicts=[
                {
                    "code": "preserved-existing-nodes",
                    "kind": "preserved-existing-managed-sections",
                    "message": "Preserved existing nodes require review.",
                    "count": 1,
                    "items": [{"uci_name": "blockednode", "label": "Blocked Node"}],
                }
            ],
        )
        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]

        with self.assertRaises(ValidationError) as error:
            create_passwall2_profile_apply_job(request_record)

        self.profile.refresh_from_db()
        config.refresh_from_db()
        self.assertIn("accepted request record", str(error.exception))
        self.assertFalse(Passwall2ProfileApplyJob.objects.exists())
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(config.templates.filter(pk=template.pk).exists())

    def test_apply_job_blocks_on_request_state_drift_without_publish_side_effects(
        self,
    ):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Rechecked Node",
            client_type="Xray",
            protocol="vmess",
            address="rechecked.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)
        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        apply_job = create_passwall2_profile_apply_job(request_record)["apply_job"]
        Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
            has_unresolved_conflicts=True,
            conflict_resolution_state="unacknowledged",
            unresolved_conflicts=[
                {
                    "code": "preserved-existing-nodes",
                    "kind": "preserved-existing-managed-sections",
                    "message": "Preserved existing nodes require review.",
                    "count": 1,
                    "items": [{"uci_name": "delayedblock", "label": "Delayed Block"}],
                }
            ],
        )

        result = execute_passwall2_profile_apply_job(apply_job)

        self.profile.refresh_from_db()
        config.refresh_from_db()
        apply_job.refresh_from_db()
        self.assertEqual(result["request"].pk, request_record.pk)
        self.assertEqual(apply_job.status, Passwall2ProfileApplyJob.STATUS_BLOCKED)
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(config.templates.filter(pk=template.pk).exists())
        self.assertIn(
            "request-state-drift",
            apply_job.status_context["current_gate_outcome"]["codes"],
        )
        self.assertEqual(
            apply_job.status_context["current_gate_outcome"]["config_refresh"],
            {},
        )
        self.assertEqual(
            apply_job.status_context["current_gate_outcome"]["lifecycle_gate_outcome"],
            {},
        )
        self.assertIsNotNone(apply_job.started_at)
        self.assertIsNotNone(apply_job.completed_at)

    def test_apply_job_blocks_when_rendered_profile_changes_after_acceptance(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Rendered Drift Node",
            client_type="Xray",
            protocol="vmess",
            address="rendered-drift.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.remote_dns = "1.1.1.1"
        self.profile.save()
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)
        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        apply_job = create_passwall2_profile_apply_job(request_record)["apply_job"]
        self.profile.remote_dns = "8.8.8.8"
        self.profile.save()

        execute_passwall2_profile_apply_job(apply_job)

        self.profile.refresh_from_db()
        config.refresh_from_db()
        apply_job.refresh_from_db()
        self.assertEqual(apply_job.status, Passwall2ProfileApplyJob.STATUS_BLOCKED)
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(config.templates.filter(pk=template.pk).exists())
        self.assertIn(
            "request-state-drift",
            apply_job.status_context["current_gate_outcome"]["codes"],
        )

    def test_apply_job_does_not_create_recovery_record_when_profile_save_blocks(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Recovery Block Node",
            client_type="Xray",
            protocol="vmess",
            address="recovery-block.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        request_record = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        apply_job = create_passwall2_profile_apply_job(request_record)["apply_job"]

        with mock.patch.object(
            Passwall2Profile,
            "save",
            autospec=True,
            side_effect=ValidationError({"management_mode": ["forced block"]}),
        ):
            result = execute_passwall2_profile_apply_job(apply_job)

        apply_job.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(
            result["apply_job"].status, Passwall2ProfileApplyJob.STATUS_BLOCKED
        )
        self.assertEqual(
            apply_job.status_context["lifecycle_gate_outcome"]["config_refresh"],
            {"allowed": True, "reason": "ok"},
        )
        self.assertEqual(self.profile.recovery_records.count(), 0)
        self.assertFalse(Passwall2ProfileRecoveryRecord.objects.exists())

    def test_create_package_upgrade_operation_creates_custom_connection_command(self):
        admin_user = self._create_admin_user()
        self._create_ssh_device_connection()

        with self._patch_command_schedule() as schedule_command:
            result = create_passwall2_package_upgrade_operation(
                self.profile,
                requested_by=admin_user,
            )

        operation = result["operation"]
        command = result["command"]
        self.assertEqual(Passwall2PackageUpgradeOperation.objects.count(), 1)
        self.assertEqual(operation.command_id, command.pk)
        self.assertEqual(operation.profile_id, self.profile.pk)
        self.assertEqual(operation.requested_by_id, admin_user.pk)
        self.assertEqual(operation.package_manager, PASSWALL2_PACKAGE_MANAGER_OPKG)
        self.assertEqual(
            operation.target_packages,
            list(PASSWALL2_PACKAGE_UPGRADE_TARGET_PACKAGES),
        )
        self.assertEqual(command.device_id, self.device.pk)
        self.assertEqual(command.connection.device_id, self.device.pk)
        self.assertEqual(command.type, "custom")
        self.assertEqual(command.status, "in-progress")
        self.assertEqual(command.input["command"], operation.command_text)
        self.assertIn("luci-app-passwall2", operation.command_text)
        self.assertIn("xray-core", operation.command_text)
        self.assertIn("sing-box", operation.command_text)
        self.assertIn("opkg upgrade $installed_packages", operation.command_text)
        schedule_command.assert_called_once()

    def test_create_package_status_snapshot_creates_custom_connection_command(self):
        admin_user = self._create_admin_user()
        self._create_ssh_device_connection()

        with self._patch_command_schedule() as schedule_command:
            result = create_passwall2_package_status_snapshot(
                self.profile,
                requested_by=admin_user,
            )

        snapshot = result["snapshot"]
        command = result["command"]
        self.assertEqual(Passwall2PackageStatusSnapshot.objects.count(), 1)
        self.assertEqual(snapshot.command_id, command.pk)
        self.assertEqual(snapshot.profile_id, self.profile.pk)
        self.assertEqual(snapshot.requested_by_id, admin_user.pk)
        self.assertEqual(snapshot.package_manager, PASSWALL2_PACKAGE_MANAGER_OPKG)
        self.assertEqual(
            snapshot.target_packages,
            list(PASSWALL2_PACKAGE_UPGRADE_TARGET_PACKAGES),
        )
        self.assertEqual(command.type, "custom")
        self.assertEqual(command.status, "in-progress")
        self.assertEqual(command.input["command"], snapshot.command_text)
        self.assertIn("opkg list-upgradable", snapshot.command_text)
        self.assertIn(
            "UPGRADABLE|$pkg|$current_version|$new_version", snapshot.command_text
        )
        schedule_command.assert_called_once()

    def test_create_router_config_import_operation_creates_custom_connection_command(
        self,
    ):
        admin_user = self._create_admin_user()
        self._create_ssh_device_connection()

        with self._patch_command_schedule() as schedule_command:
            result = create_passwall2_router_config_import_operation(
                self.profile,
                requested_by=admin_user,
            )

        operation = result["operation"]
        command = result["command"]
        self.assertEqual(Passwall2RouterConfigImportOperation.objects.count(), 1)
        self.assertEqual(operation.command_id, command.pk)
        self.assertEqual(operation.profile_id, self.profile.pk)
        self.assertEqual(operation.requested_by_id, admin_user.pk)
        self.assertEqual(
            operation.status, Passwall2RouterConfigImportOperation.STATUS_PENDING
        )
        self.assertEqual(operation.source_path, PASSWALL2_TEMPLATE_PATH)
        self.assertEqual(command.type, "custom")
        self.assertEqual(command.status, "in-progress")
        self.assertEqual(command.input["command"], operation.command_text)
        self.assertIn('cat "$SOURCE_PATH"', operation.command_text)
        self.assertIn("BEGIN_MARKER", operation.command_text)
        schedule_command.assert_called_once()

    def test_router_config_import_operation_processes_successful_command_output(self):
        uci_config = """config global
\toption enabled '1'
\toption node 'presentnode'

config nodes 'presentnode'
\toption remarks 'Present Node'
\toption type 'Xray'
\toption protocol 'vmess'
\toption address 'present.example.com'
\toption port '443'
"""
        self._create_ssh_device_connection()

        with self._patch_command_schedule():
            operation = create_passwall2_router_config_import_operation(self.profile)[
                "operation"
            ]

        operation.command.status = "success"
        operation.command.output = "\n".join(
            [
                "header",
                "__OPENWISP_PASSWALL2_BEGIN__",
                uci_config.strip(),
                "__OPENWISP_PASSWALL2_END__",
                "footer",
            ]
        )
        operation.command.save(update_fields=("status", "output"))

        operation.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(
            operation.status,
            Passwall2RouterConfigImportOperation.STATUS_IMPORTED,
        )
        self.assertTrue(operation.processed_at)
        self.assertIsNotNone(operation.import_snapshot_id)
        self.assertEqual(
            operation.import_snapshot.source,
            PASSWALL2_ROUTER_CONFIG_IMPORT_SOURCE,
        )
        self.assertTrue(self.profile.enabled)
        self.assertEqual(self.profile.main_node.uci_name, "presentnode")
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)

    def test_router_config_import_operation_fails_when_markers_are_missing(self):
        self._create_ssh_device_connection()

        with self._patch_command_schedule():
            operation = create_passwall2_router_config_import_operation(self.profile)[
                "operation"
            ]

        operation.command.status = "success"
        operation.command.output = "config global\n\toption enabled '1'\n"
        operation.command.save(update_fields=("status", "output"))

        operation.refresh_from_db()
        self.assertEqual(
            operation.status,
            Passwall2RouterConfigImportOperation.STATUS_FAILED,
        )
        self.assertIn("expected Passwall2 config markers", operation.status_message)
        self.assertIsNone(operation.import_snapshot_id)

    def test_create_router_config_import_operation_requires_enabled_ssh_connection(
        self,
    ):
        with self.assertRaisesMessage(
            ValidationError,
            "enabled SSH device connection",
        ):
            create_passwall2_router_config_import_operation(self.profile)

        self.assertFalse(Passwall2RouterConfigImportOperation.objects.exists())

    def test_create_router_config_import_operation_requires_reachable_management_address(
        self,
    ):
        self._create_ssh_device_connection(management_ip=None)

        with self.assertRaisesMessage(
            ValidationError,
            "management IP or fallback last IP",
        ):
            create_passwall2_router_config_import_operation(self.profile)

        self.assertFalse(Passwall2RouterConfigImportOperation.objects.exists())

    def test_create_router_config_import_operation_blocks_duplicate_in_progress_command(
        self,
    ):
        self._create_ssh_device_connection()

        with self._patch_command_schedule():
            first_result = create_passwall2_router_config_import_operation(self.profile)

        self.assertEqual(first_result["command"].status, "in-progress")
        with self.assertRaisesMessage(
            ValidationError,
            "already in progress",
        ):
            create_passwall2_router_config_import_operation(self.profile)

        self.assertEqual(Passwall2RouterConfigImportOperation.objects.count(), 1)

    def test_package_status_snapshot_parses_installed_and_upgradable_packages(self):
        self._create_ssh_device_connection()

        with self._patch_command_schedule():
            snapshot = create_passwall2_package_status_snapshot(self.profile)[
                "snapshot"
            ]

        snapshot.command.status = "success"
        snapshot.command.output = "\n".join(
            [
                "INSTALLED|luci-app-passwall2|25.100.1",
                "UPGRADABLE|luci-app-passwall2|25.100.1|25.100.2",
                "INSTALLED|xray-core|1.8.20",
                "UPGRADABLE|xray-core|none|none",
                "INSTALLED|sing-box|missing",
                "UPGRADABLE|sing-box|none|none",
            ]
        )
        snapshot.command.save(update_fields=("status", "output"))

        self.assertEqual(
            snapshot.installed_packages["luci-app-passwall2"],
            "25.100.1",
        )
        self.assertEqual(snapshot.installed_packages["sing-box"], "missing")
        self.assertEqual(
            snapshot.upgradable_packages["luci-app-passwall2"],
            {
                "current_version": "25.100.1",
                "new_version": "25.100.2",
            },
        )
        self.assertEqual(snapshot.upgradable_package_names, ["luci-app-passwall2"])
        self.assertTrue(snapshot.has_upgradable_packages)

    def test_create_package_status_snapshot_requires_enabled_ssh_connection(self):
        with self.assertRaisesMessage(
            ValidationError,
            "enabled SSH device connection",
        ):
            create_passwall2_package_status_snapshot(self.profile)

        self.assertFalse(Passwall2PackageStatusSnapshot.objects.exists())

    def test_create_package_status_snapshot_requires_reachable_management_address(
        self,
    ):
        self._create_ssh_device_connection(management_ip=None)

        with self.assertRaisesMessage(
            ValidationError,
            "management IP or fallback last IP",
        ):
            create_passwall2_package_status_snapshot(self.profile)

        self.assertFalse(Passwall2PackageStatusSnapshot.objects.exists())

    def test_create_package_status_snapshot_blocks_duplicate_in_progress_command(self):
        self._create_ssh_device_connection()

        with self._patch_command_schedule():
            first_result = create_passwall2_package_status_snapshot(self.profile)

        self.assertEqual(first_result["command"].status, "in-progress")
        with self.assertRaisesMessage(
            ValidationError,
            "already in progress",
        ):
            create_passwall2_package_status_snapshot(self.profile)

        self.assertEqual(Passwall2PackageStatusSnapshot.objects.count(), 1)

    def test_package_status_snapshot_records_are_append_only(self):
        self._create_ssh_device_connection()

        with self._patch_command_schedule():
            snapshot = create_passwall2_package_status_snapshot(self.profile)[
                "snapshot"
            ]

        snapshot.command_text = "echo tampered"
        with self.assertRaises(ValidationError) as error:
            snapshot.save()

        self.assertIn("append-only", str(error.exception))

    def test_create_package_upgrade_operation_requires_enabled_ssh_connection(self):
        with self.assertRaisesMessage(
            ValidationError,
            "enabled SSH device connection",
        ):
            create_passwall2_package_upgrade_operation(self.profile)

        self.assertFalse(Passwall2PackageUpgradeOperation.objects.exists())

    def test_create_package_upgrade_operation_requires_reachable_management_address(
        self,
    ):
        self._create_ssh_device_connection(management_ip=None)

        with self.assertRaisesMessage(
            ValidationError,
            "management IP or fallback last IP",
        ):
            create_passwall2_package_upgrade_operation(self.profile)

        self.assertFalse(Passwall2PackageUpgradeOperation.objects.exists())

    def test_create_package_upgrade_operation_blocks_duplicate_in_progress_command(
        self,
    ):
        self._create_ssh_device_connection()

        with self._patch_command_schedule():
            first_result = create_passwall2_package_upgrade_operation(self.profile)

        self.assertEqual(first_result["command"].status, "in-progress")
        with self.assertRaisesMessage(
            ValidationError,
            "already in progress",
        ):
            create_passwall2_package_upgrade_operation(self.profile)

        self.assertEqual(Passwall2PackageUpgradeOperation.objects.count(), 1)

    def test_package_upgrade_operation_records_are_append_only(self):
        self._create_ssh_device_connection()

        with self._patch_command_schedule():
            operation = create_passwall2_package_upgrade_operation(self.profile)[
                "operation"
            ]

        operation.command_text = "echo tampered"
        with self.assertRaises(ValidationError) as error:
            operation.save()

        self.assertIn("append-only", str(error.exception))

    def test_create_package_batch_job_queues_status_refreshes_for_explicit_profiles(
        self,
    ):
        admin_user = self._create_admin_user()
        _, second_profile = self._create_device_with_profile("package-batch-router")
        self._create_ssh_device_connection()
        self._create_ssh_device_connection(
            device=second_profile.device,
            management_ip="192.0.2.11",
        )

        with self._patch_command_schedule():
            result = create_passwall2_package_batch_job(
                [self.profile, second_profile],
                operation_type=Passwall2PackageBatchJob.OPERATION_TYPE_STATUS_REFRESH,
                requested_by=admin_user,
            )

        batch_job = result["batch_job"]
        first_result, second_result = batch_job.results.order_by("position")
        self.assertEqual(batch_job.requested_by_id, admin_user.pk)
        self.assertEqual(batch_job.status, Passwall2PackageBatchJob.STATUS_QUEUED)
        self.assertEqual(batch_job.status_context["queued_count"], 2)
        self.assertEqual(batch_job.status_context["blocked_count"], 0)
        self.assertEqual(batch_job.results.count(), 2)
        self.assertEqual(first_result.status, Passwall2PackageBatchResult.STATUS_QUEUED)
        self.assertEqual(
            second_result.status,
            Passwall2PackageBatchResult.STATUS_QUEUED,
        )
        self.assertIsNotNone(first_result.status_snapshot_id)
        self.assertEqual(second_result.status_snapshot.profile_id, second_profile.pk)
        self.assertEqual(Passwall2PackageStatusSnapshot.objects.count(), 2)

    def test_create_package_batch_job_partially_queues_upgrades_only_for_fresh_updates(
        self,
    ):
        admin_user = self._create_admin_user()
        _, second_profile = self._create_device_with_profile("package-upgrade-router")
        self._create_ssh_device_connection()
        self._create_ssh_device_connection(
            device=second_profile.device,
            management_ip="192.0.2.12",
        )

        with self._patch_command_schedule():
            snapshot = create_passwall2_package_status_snapshot(
                self.profile,
                requested_by=admin_user,
            )["snapshot"]
        snapshot.command.status = "success"
        snapshot.command.output = "\n".join(
            [
                "INSTALLED|luci-app-passwall2|25.100.1",
                "UPGRADABLE|luci-app-passwall2|25.100.1|25.100.2",
                "INSTALLED|xray-core|1.8.20",
                "UPGRADABLE|xray-core|none|none",
                "INSTALLED|sing-box|1.11.0",
                "UPGRADABLE|sing-box|none|none",
            ]
        )
        snapshot.command.save(update_fields=("status", "output"))

        with self._patch_command_schedule():
            result = create_passwall2_package_batch_job(
                [self.profile, second_profile],
                operation_type=Passwall2PackageBatchJob.OPERATION_TYPE_UPGRADE,
                requested_by=admin_user,
            )

        batch_job = result["batch_job"]
        first_result, second_result = batch_job.results.order_by("position")
        self.assertEqual(batch_job.status, Passwall2PackageBatchJob.STATUS_PARTIAL)
        self.assertEqual(batch_job.status_context["queued_count"], 1)
        self.assertEqual(batch_job.status_context["blocked_count"], 1)
        self.assertEqual(first_result.status, Passwall2PackageBatchResult.STATUS_QUEUED)
        self.assertIsNotNone(first_result.upgrade_operation_id)
        self.assertEqual(
            second_result.status,
            Passwall2PackageBatchResult.STATUS_BLOCKED,
        )
        self.assertIn(
            "Refresh router package status first",
            second_result.status_message,
        )
        self.assertEqual(Passwall2PackageUpgradeOperation.objects.count(), 1)

    def test_rollout_executes_only_explicit_apply_jobs_stops_on_first_block_and_resumes(
        self,
    ):
        admin_user = self._create_admin_user()
        _, second_profile = self._create_device_with_profile("rollout-router-2")
        _, third_profile = self._create_device_with_profile("rollout-router-3")

        first_apply_job = self._create_staged_apply_job(
            self.profile, remote_dns="1.1.1.1"
        )
        second_apply_job = self._create_staged_apply_job(
            second_profile, remote_dns="2.2.2.2"
        )
        third_apply_job = self._create_staged_apply_job(
            third_profile, remote_dns="3.3.3.3"
        )
        second_profile.remote_dns = "9.9.9.9"
        second_profile.save()

        rollout = create_passwall2_profile_rollout_job(
            [first_apply_job, second_apply_job, third_apply_job],
            created_by=admin_user,
        )["rollout_job"]

        first_run = execute_passwall2_profile_rollout_job(
            rollout, executed_by=admin_user
        )

        rollout.refresh_from_db()
        first_result, second_result, third_result = rollout.results.order_by("position")
        first_apply_job.refresh_from_db()
        second_apply_job.refresh_from_db()
        third_apply_job.refresh_from_db()
        self.profile.refresh_from_db()
        second_profile.refresh_from_db()
        third_profile.refresh_from_db()

        self.assertEqual(first_run["rollout_job"].pk, rollout.pk)
        self.assertEqual(rollout.status, Passwall2ProfileRolloutJob.STATUS_BLOCKED)
        self.assertEqual(
            first_result.status, Passwall2ProfileRolloutResult.STATUS_APPLIED
        )
        self.assertEqual(
            second_result.status, Passwall2ProfileRolloutResult.STATUS_BLOCKED
        )
        self.assertEqual(
            third_result.status, Passwall2ProfileRolloutResult.STATUS_PENDING
        )
        self.assertEqual(
            first_apply_job.status, Passwall2ProfileApplyJob.STATUS_APPLIED
        )
        self.assertEqual(
            second_apply_job.status, Passwall2ProfileApplyJob.STATUS_BLOCKED
        )
        self.assertEqual(
            third_apply_job.status, Passwall2ProfileApplyJob.STATUS_PENDING
        )
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_STAGED)
        self.assertEqual(second_profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertEqual(third_profile.management_mode, MANAGEMENT_MODE_DISABLED)

        second_profile.remote_dns = "2.2.2.2"
        second_profile.save()

        resumed = resume_passwall2_profile_rollout_job(rollout, executed_by=admin_user)

        rollout.refresh_from_db()
        first_result, second_result, third_result = rollout.results.order_by("position")
        second_apply_job.refresh_from_db()
        third_apply_job.refresh_from_db()
        second_profile.refresh_from_db()
        third_profile.refresh_from_db()

        self.assertEqual(
            resumed["rollout_job"].status, Passwall2ProfileRolloutJob.STATUS_COMPLETED
        )
        self.assertEqual(rollout.status, Passwall2ProfileRolloutJob.STATUS_COMPLETED)
        self.assertEqual(
            second_result.status, Passwall2ProfileRolloutResult.STATUS_APPLIED
        )
        self.assertEqual(
            third_result.status, Passwall2ProfileRolloutResult.STATUS_APPLIED
        )
        self.assertEqual(
            second_apply_job.status, Passwall2ProfileApplyJob.STATUS_APPLIED
        )
        self.assertEqual(
            third_apply_job.status, Passwall2ProfileApplyJob.STATUS_APPLIED
        )
        self.assertEqual(second_profile.management_mode, MANAGEMENT_MODE_STAGED)
        self.assertEqual(third_profile.management_mode, MANAGEMENT_MODE_STAGED)
        first_recovery = first_apply_job.recovery_record
        second_recovery = second_apply_job.recovery_record
        third_recovery = third_apply_job.recovery_record
        self.assertEqual(first_recovery.rollout_result.pk, first_result.pk)
        self.assertEqual(second_recovery.rollout_result.pk, second_result.pk)
        self.assertEqual(third_recovery.rollout_result.pk, third_result.pk)
        self.assertEqual(first_recovery.rollout_job.pk, rollout.pk)
        self.assertEqual(second_recovery.rollout_job.pk, rollout.pk)
        self.assertEqual(third_recovery.rollout_job.pk, rollout.pk)
        self.assertEqual(Passwall2ProfileRecoveryRecord.objects.count(), 3)

    def test_rollout_creation_rejects_duplicate_profile_targets(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Duplicate Rollout Node",
            client_type="Xray",
            protocol="vmess",
            address="duplicate-rollout.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()
        first_request = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        second_request = create_passwall2_profile_request(
            self.profile,
            MANAGEMENT_MODE_STAGED,
        )["request"]
        first_apply_job = create_passwall2_profile_apply_job(first_request)["apply_job"]
        second_apply_job = create_passwall2_profile_apply_job(second_request)[
            "apply_job"
        ]

        with self.assertRaisesMessage(
            ValidationError,
            "same device profile more than once",
        ):
            create_passwall2_profile_rollout_job(
                [first_apply_job, second_apply_job],
            )

        self.assertFalse(Passwall2ProfileRolloutJob.objects.exists())
        self.assertFalse(Passwall2ProfileRolloutResult.objects.exists())

    def test_resume_rollout_requires_saved_rollout_job_instance(self):
        unsaved_rollout = Passwall2ProfileRolloutJob(
            status=Passwall2ProfileRolloutJob.STATUS_PENDING,
        )

        with self.assertRaisesMessage(
            ValidationError,
            "existing Passwall2 rollout job instance",
        ):
            resume_passwall2_profile_rollout_job(unsaved_rollout)

    def test_create_rollout_requires_saved_apply_job_instances(self):
        unsaved_request = Passwall2ProfileRequest(
            profile=self.profile,
            request_type=MANAGEMENT_MODE_STAGED,
            status=Passwall2ProfileRequest.STATUS_ACCEPTED,
            profile_state_snapshot={},
            gate_outcome_snapshot={},
        )
        unsaved_apply_job = Passwall2ProfileApplyJob(request=unsaved_request)

        with self.assertRaisesMessage(
            ValidationError,
            "saved staged apply job instances",
        ):
            create_passwall2_profile_rollout_job([unsaved_apply_job])

    def test_rollout_creation_rejects_duplicate_apply_job_ids(self):
        apply_job = self._create_staged_apply_job(
            self.profile,
            remote_dns="1.1.1.1",
        )

        with self.assertRaisesMessage(
            ValidationError,
            "same staged apply job more than once",
        ):
            create_passwall2_profile_rollout_job([apply_job, apply_job])

        self.assertFalse(Passwall2ProfileRolloutJob.objects.exists())
        self.assertFalse(Passwall2ProfileRolloutResult.objects.exists())

    def test_rollout_creation_rejects_apply_job_already_attached_to_rollout_result(
        self,
    ):
        admin_user = self._create_admin_user()
        apply_job = self._create_staged_apply_job(
            self.profile,
            remote_dns="1.1.1.1",
        )
        first_rollout = create_passwall2_profile_rollout_job(
            [apply_job],
            created_by=admin_user,
        )["rollout_job"]

        with self.assertRaisesMessage(
            ValidationError,
            "may belong to only one rollout result",
        ):
            create_passwall2_profile_rollout_job([apply_job])

        self.assertEqual(Passwall2ProfileRolloutJob.objects.count(), 1)
        self.assertEqual(Passwall2ProfileRolloutResult.objects.count(), 1)
        self.assertEqual(first_rollout.results.get().apply_job_id, apply_job.pk)

    def test_rollout_unexpected_errors_do_not_store_raw_exception_text(self):
        admin_user = self._create_admin_user()
        apply_job = self._create_staged_apply_job(
            self.profile,
            remote_dns="1.1.1.1",
        )
        rollout = create_passwall2_profile_rollout_job(
            [apply_job],
            created_by=admin_user,
        )["rollout_job"]

        with mock.patch.object(
            services_module,
            "execute_passwall2_profile_apply_job",
            side_effect=RuntimeError("super-secret-runtime-error"),
        ):
            result = execute_passwall2_profile_rollout_job(
                rollout,
                executed_by=admin_user,
            )

        rollout.refresh_from_db()
        rollout_result = rollout.results.get()
        self.assertEqual(
            result["rollout_job"].status,
            Passwall2ProfileRolloutJob.STATUS_ERROR,
        )
        self.assertEqual(rollout.status, Passwall2ProfileRolloutJob.STATUS_ERROR)
        self.assertEqual(
            rollout_result.status,
            Passwall2ProfileRolloutResult.STATUS_ERROR,
        )
        self.assertEqual(
            rollout_result.status_context["error"],
            {
                "code": "unexpected-rollout-execution-error",
                "error_type": "RuntimeError",
            },
        )
        self.assertNotIn(
            "super-secret-runtime-error",
            json.dumps(rollout_result.status_context),
        )

    def test_recovery_record_references_sensitive_snapshot_without_copying_secret_text(
        self,
    ):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        secret_uci = """config global
	option enabled '1'
	option node 'secret_node'

config nodes 'secret_node'
	option remarks 'Secret Node'
	option type 'Xray'
	option protocol 'trojan'
	option address 'secret.example.com'
	option port '443'
	option password 'super-secret'
"""
        import_passwall2_uci(self.profile, secret_uci)
        node = self.profile.nodes.get()
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()

        result = create_and_execute_passwall2_profile_apply_job(self.profile)

        recovery_record = result["recovery_record"]
        latest_snapshot = self.profile.latest_import_snapshot
        self.assertEqual(recovery_record.latest_import_snapshot_id, latest_snapshot.pk)
        self.assertEqual(
            recovery_record.known_good_source_reference,
            f"import_snapshot:{latest_snapshot.pk}",
        )
        self.assertIn(
            f"Latest import snapshot {latest_snapshot.pk}",
            recovery_record.recovery_source_summary,
        )
        self.assertNotIn("super-secret", recovery_record.recovery_source_summary)

    def test_rollout_halt_and_resume_preserves_pending_results(self):
        admin_user = self._create_admin_user()
        _, second_profile = self._create_device_with_profile("halted-rollout-router")
        first_apply_job = self._create_staged_apply_job(
            self.profile, remote_dns="4.4.4.4"
        )
        second_apply_job = self._create_staged_apply_job(
            second_profile, remote_dns="5.5.5.5"
        )

        rollout = create_passwall2_profile_rollout_job(
            [first_apply_job, second_apply_job],
            created_by=admin_user,
        )["rollout_job"]

        halt_passwall2_profile_rollout_job(rollout, halted_by=admin_user)

        rollout.refresh_from_db()
        first_result, second_result = rollout.results.order_by("position")
        self.assertEqual(rollout.status, Passwall2ProfileRolloutJob.STATUS_HALTED)
        self.assertTrue(rollout.halt_requested)
        self.assertEqual(
            first_result.status, Passwall2ProfileRolloutResult.STATUS_PENDING
        )
        self.assertEqual(
            second_result.status, Passwall2ProfileRolloutResult.STATUS_PENDING
        )

        resumed = resume_passwall2_profile_rollout_job(rollout, executed_by=admin_user)

        rollout.refresh_from_db()
        first_result, second_result = rollout.results.order_by("position")
        self.profile.refresh_from_db()
        second_profile.refresh_from_db()
        self.assertEqual(
            resumed["rollout_job"].status, Passwall2ProfileRolloutJob.STATUS_COMPLETED
        )
        self.assertEqual(rollout.status, Passwall2ProfileRolloutJob.STATUS_COMPLETED)
        self.assertFalse(rollout.halt_requested)
        self.assertEqual(
            first_result.status, Passwall2ProfileRolloutResult.STATUS_APPLIED
        )
        self.assertEqual(
            second_result.status, Passwall2ProfileRolloutResult.STATUS_APPLIED
        )
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_STAGED)
        self.assertEqual(second_profile.management_mode, MANAGEMENT_MODE_STAGED)

    def test_rollout_resume_recovers_stranded_running_job_without_active_results(self):
        admin_user = self._create_admin_user()
        _, second_profile = self._create_device_with_profile("resume-stranded-router")
        first_apply_job = self._create_staged_apply_job(
            self.profile,
            remote_dns="4.4.4.4",
        )
        second_apply_job = self._create_staged_apply_job(
            second_profile,
            remote_dns="5.5.5.5",
        )
        rollout = create_passwall2_profile_rollout_job(
            [first_apply_job, second_apply_job],
            created_by=admin_user,
        )["rollout_job"]
        rollout.status = Passwall2ProfileRolloutJob.STATUS_RUNNING
        rollout.started_at = timezone.now()
        rollout.status_message = "Simulated stranded running rollout"
        rollout.save()
        self.assertEqual(
            rollout.results.filter(
                status=Passwall2ProfileRolloutResult.STATUS_RUNNING
            ).count(),
            0,
        )
        self.assertEqual(
            Passwall2ProfileApplyJob.objects.filter(
                pk__in=[first_apply_job.pk, second_apply_job.pk],
                status=Passwall2ProfileApplyJob.STATUS_RUNNING,
            ).count(),
            0,
        )

        resumed = resume_passwall2_profile_rollout_job(rollout, executed_by=admin_user)

        rollout.refresh_from_db()
        first_apply_job.refresh_from_db()
        second_apply_job.refresh_from_db()
        self.assertEqual(
            resumed["rollout_job"].status, Passwall2ProfileRolloutJob.STATUS_COMPLETED
        )
        self.assertEqual(rollout.status, Passwall2ProfileRolloutJob.STATUS_COMPLETED)
        self.assertEqual(
            first_apply_job.status, Passwall2ProfileApplyJob.STATUS_APPLIED
        )
        self.assertEqual(
            second_apply_job.status, Passwall2ProfileApplyJob.STATUS_APPLIED
        )

    def test_rollout_resume_still_rejects_actively_running_job(self):
        admin_user = self._create_admin_user()
        apply_job = self._create_staged_apply_job(
            self.profile,
            remote_dns="6.6.6.6",
        )
        rollout = create_passwall2_profile_rollout_job(
            [apply_job],
            created_by=admin_user,
        )["rollout_job"]
        rollout.status = Passwall2ProfileRolloutJob.STATUS_RUNNING
        rollout.started_at = timezone.now()
        rollout.save()
        rollout_result = rollout.results.get()
        rollout_result.status = Passwall2ProfileRolloutResult.STATUS_RUNNING
        rollout_result.started_at = timezone.now()
        rollout_result.save()

        with self.assertRaisesMessage(
            ValidationError,
            "Running rollout jobs cannot be resumed.",
        ):
            resume_passwall2_profile_rollout_job(rollout, executed_by=admin_user)

    def test_rollout_resume_rejects_running_apply_job_even_without_running_result(self):
        admin_user = self._create_admin_user()
        apply_job = self._create_staged_apply_job(
            self.profile,
            remote_dns="7.7.7.7",
        )
        rollout = create_passwall2_profile_rollout_job(
            [apply_job],
            created_by=admin_user,
        )["rollout_job"]
        rollout.status = Passwall2ProfileRolloutJob.STATUS_RUNNING
        rollout.started_at = timezone.now()
        rollout.save()
        apply_job.status = Passwall2ProfileApplyJob.STATUS_RUNNING
        apply_job.started_at = timezone.now()
        apply_job.save()

        with self.assertRaisesMessage(
            ValidationError,
            "Running rollout jobs cannot be resumed.",
        ):
            resume_passwall2_profile_rollout_job(rollout, executed_by=admin_user)

    def test_import_persists_missing_selected_main_node_as_explicit_conflict(self):
        uci_config = """config global
	option enabled '0'
	option node 'missingnode'

config nodes 'presentnode'
	option remarks 'Present Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'present.example.com'
	option port '443'
"""

        result = import_passwall2_uci(self.profile, uci_config)
        latest_snapshot = result["snapshot"]

        self.assertTrue(latest_snapshot.has_unresolved_conflicts)
        self.assertIn(
            "selected-main-node-not-imported",
            [conflict["code"] for conflict in latest_snapshot.unresolved_conflicts],
        )
        self.assertEqual(latest_snapshot.conflict_resolution_state, "unacknowledged")

    def test_import_missing_selected_main_node_fails_closed_to_disabled_but_keeps_snapshot(
        self,
    ):
        uci_config = """config global
	option enabled '1'
	option node 'missingnode'

config nodes 'presentnode'
	option remarks 'Present Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'present.example.com'
	option port '443'
"""

        result = import_passwall2_uci(self.profile, uci_config)
        latest_snapshot = result["snapshot"]
        self.profile.refresh_from_db()

        self.assertFalse(self.profile.enabled)
        self.assertIsNone(self.profile.main_node)
        self.assertTrue(self.profile.nodes.filter(uci_name="presentnode").exists())
        self.assertTrue(latest_snapshot.has_unresolved_conflicts)
        self.assertEqual(latest_snapshot.conflict_resolution_state, "unacknowledged")
        self.assertIn(
            "selected-main-node-not-imported",
            [conflict["code"] for conflict in latest_snapshot.unresolved_conflicts],
        )

    def test_admin_review_exposes_stored_unresolved_import_conflicts_read_only(self):
        from django.contrib import admin

        from .admin import Passwall2ProfileAdmin

        Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
            has_unresolved_conflicts=True,
            conflict_resolution_state="unacknowledged",
            unresolved_conflicts=[
                {
                    "code": "preserved-existing-nodes",
                    "kind": "preserved-existing-managed-sections",
                    "message": "Preserved existing nodes require review.",
                    "count": 1,
                    "items": [{"uci_name": "preservednode", "label": "Preserved Node"}],
                }
            ],
        )
        model_admin = Passwall2ProfileAdmin(Passwall2Profile, admin.site)

        status = model_admin.import_conflict_status(self.profile)
        details = model_admin.import_conflict_items(self.profile)

        self.assertIn("1 unresolved conflict", str(status))
        self.assertIn("preserved-existing-nodes", str(details))
        self.assertIn("Preserved Node", str(details))

    def test_import_snapshot_admin_is_hidden_from_non_superusers(self):
        from django.contrib import admin

        from .admin import Passwall2ImportSnapshotAdmin

        superuser = self._create_admin_user()
        staff_user = self._create_admin_user(superuser=False)
        model_admin = Passwall2ImportSnapshotAdmin(Passwall2ImportSnapshot, admin.site)
        super_request = self.request_factory.get("/")
        super_request.user = superuser
        staff_request = self.request_factory.get("/")
        staff_request.user = staff_user

        self.assertTrue(model_admin.has_module_permission(super_request))
        self.assertTrue(model_admin.has_view_permission(super_request))
        self.assertFalse(model_admin.has_module_permission(staff_request))
        self.assertFalse(model_admin.has_view_permission(staff_request))

    def test_newer_clean_import_clears_latest_conflict_state_without_erasing_history(
        self,
    ):
        from django.contrib import admin

        from .admin import Passwall2ProfileAdmin

        # Arrange
        conflicting_uci = """config global
	option enabled '1'
	option node 'secret_node'

config global
	option enabled '0'
	option node 'secret_node'

config nodes 'secret_node'
	option remarks 'Secret Node'
	option type 'Xray'
	option protocol 'trojan'
	option address 'secret.example.com'
	option port '443'
	option password 'super-secret'
"""
        clean_uci = """config global
	option enabled '1'
	option node 'secret_node'

config nodes 'secret_node'
	option remarks 'Secret Node'
	option type 'Xray'
	option protocol 'trojan'
	option address 'secret.example.com'
	option port '443'
	option password 'newer-secret'
"""
        model_admin = Passwall2ProfileAdmin(Passwall2Profile, admin.site)

        # Act
        conflicting_result = import_passwall2_uci(self.profile, conflicting_uci)
        conflicting_snapshot = conflicting_result["snapshot"]
        clean_result = import_passwall2_uci(self.profile, clean_uci)
        clean_snapshot = clean_result["snapshot"]
        self.profile.refresh_from_db()
        staged_validation_profile = Passwall2Profile.objects.get(pk=self.profile.pk)
        staged_form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_STAGED,
            ),
            instance=staged_validation_profile,
        )
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        self.profile.management_mode = MANAGEMENT_MODE_LIVE
        self.profile._confirm_live_takeover = True
        self.profile.save()
        import_conflict_status = str(model_admin.import_conflict_status(self.profile))
        import_conflict_items = str(model_admin.import_conflict_items(self.profile))
        imported_config_status = str(model_admin.imported_config_status(self.profile))
        takeover_diff = str(model_admin.takeover_diff(self.profile))

        # Assert
        self.assertEqual(self.profile.import_snapshots.count(), 2)
        self.assertTrue(
            self.profile.import_snapshots.filter(pk=conflicting_snapshot.pk).exists()
        )
        self.assertTrue(conflicting_snapshot.has_unresolved_conflicts)
        self.assertEqual(
            conflicting_snapshot.conflict_resolution_state, "unacknowledged"
        )
        self.assertEqual(
            conflicting_snapshot.unresolved_conflicts[0]["code"],
            "duplicate-imported-global",
        )
        self.assertIn("super-secret", conflicting_snapshot.raw_uci)
        self.assertNotIn("super-secret", conflicting_snapshot.redacted_uci)
        self.assertEqual(self.profile.latest_import_snapshot.pk, clean_snapshot.pk)
        self.assertFalse(clean_snapshot.has_unresolved_conflicts)
        self.assertEqual(clean_snapshot.unresolved_conflicts, [])
        self.assertEqual(clean_snapshot.conflict_resolution_state, "clean")
        self.assertIn("newer-secret", clean_snapshot.raw_uci)
        self.assertNotIn("newer-secret", clean_snapshot.redacted_uci)
        self.assertIn("[redacted]", clean_snapshot.redacted_uci)
        self.assertFalse(self.profile.has_unresolved_import_conflicts)
        self.assertTrue(staged_form.is_valid(), staged_form.errors)
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_LIVE)
        self.assertIn(
            "Latest import snapshot stores no unresolved conflicts",
            import_conflict_status,
        )
        self.assertEqual(
            import_conflict_items,
            "No unresolved import conflicts are stored for the latest snapshot.",
        )
        self.assertIn("Imported baseline snapshot stored", imported_config_status)
        self.assertNotIn("super-secret", self.profile.imported_review_uci)
        self.assertNotIn("newer-secret", self.profile.imported_review_uci)
        self.assertIn("[redacted]", self.profile.imported_review_uci)
        self.assertNotIn("super-secret", takeover_diff)
        self.assertNotIn("newer-secret", takeover_diff)
        self.assertIn("rendered Passwall2 draft (redacted review)", takeover_diff)

    def test_model_validation_blocks_live_after_staged_transition_without_confirmation(
        self,
    ):
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        self.profile.management_mode = MANAGEMENT_MODE_LIVE

        with self.assertRaises(ValidationError) as error:
            self.profile.full_clean()

        self.assertIn("management_mode", error.exception.message_dict)

    def test_model_validation_allows_live_after_staged_transition_with_confirmation(
        self,
    ):
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        self.profile.management_mode = MANAGEMENT_MODE_LIVE
        self.profile._confirm_live_takeover = True

        self.profile.full_clean()

    def test_direct_live_confirmation_flag_is_one_shot_after_save(self):
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        self.profile.management_mode = MANAGEMENT_MODE_LIVE
        self.profile._confirm_live_takeover = True
        self.profile.save()

        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        self.profile.management_mode = MANAGEMENT_MODE_LIVE

        with self.assertRaises(ValidationError) as error:
            self.profile.save()

        self.assertIn("management_mode", error.exception.message_dict)

    def test_direct_live_confirmation_flag_clears_after_failed_save(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Live Save Node",
            client_type="Xray",
            protocol="vmess",
            address="live-save-node.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        self.profile.management_mode = MANAGEMENT_MODE_LIVE
        self.profile.main_node = None
        self.profile._confirm_live_takeover = True

        with self.assertRaises(ValidationError):
            self.profile.save()

        self.assertFalse(getattr(self.profile, "_confirm_live_takeover", True))

    def test_existing_devices_are_backfilled_with_missing_profiles(self):
        self.profile.delete()

        created_profiles = ensure_profiles_for_existing_devices()

        self.assertEqual(created_profiles, 1)
        self.assertTrue(Passwall2Profile.objects.filter(device=self.device).exists())

    def test_deleting_profile_detaches_managed_template(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Cleanup Node",
            client_type="Xray",
            protocol="vmess",
            address="cleanup.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        sync_template_binding_for_device(self.device)
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)
        self.assertTrue(config.templates.filter(pk=template.pk).exists())

        config.set_status_applied()
        self.profile.delete()
        config.refresh_from_db()

        self.assertFalse(config.templates.filter(pk=template.pk).exists())
        self.assertEqual(config.status, "modified")

    def test_import_view_shows_validation_errors_instead_of_500(self):
        from django.contrib import admin

        from .admin import Passwall2ProfileAdmin

        admin_user = self._create_admin_user()
        request = self.request_factory.post(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_import_uci",
                args=[self.profile.pk],
            ),
            data={"uci_config": "config global\n\toption enabled"},
        )
        request.user = admin_user
        response = Passwall2ProfileAdmin(
            Passwall2Profile,
            admin.site,
        ).import_uci_view(request, str(self.profile.pk))
        response.render()

        self.assertEqual(response.status_code, 200)
        self.assertIn("Invalid option/list line", response.content.decode())

    def test_profile_admin_exposes_narrow_m6_controls(self):
        controls = str(
            Passwall2ProfileAdmin(
                Passwall2Profile,
                admin.site,
            ).request_controls(self.profile)
        )

        self.assertIn("Record staged request", controls)
        self.assertIn("Record live request", controls)
        self.assertIn("Apply staged now", controls)

    def test_profile_admin_exposes_package_upgrade_control(self):
        controls = str(
            Passwall2ProfileAdmin(
                Passwall2Profile,
                admin.site,
            ).package_upgrade_controls(self.profile)
        )

        self.assertIn("Upgrade router packages", controls)
        self.assertIn("Refresh router package status", controls)

    def test_profile_admin_exposes_full_uci_editor_control(self):
        controls = str(
            Passwall2ProfileAdmin(
                Passwall2Profile,
                admin.site,
            ).import_link(self.profile)
        )

        self.assertIn("Open full UCI editor", controls)
        self.assertIn("Fetch live UCI from router", controls)

    def test_record_staged_request_view_creates_request_record(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Admin Requested Stage Node",
            client_type="Xray",
            protocol="vmess",
            address="admin-stage-request.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()

        admin_user = self._create_admin_user()
        request = self.request_factory.post(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_record_staged_request",
                args=[self.profile.pk],
            )
        )
        request.user = admin_user
        self._attach_messages(request)

        response = Passwall2ProfileAdmin(
            Passwall2Profile,
            admin.site,
        ).record_staged_request_view(request, str(self.profile.pk))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_change",
                args=[self.profile.pk],
            ),
        )
        request_record = self.profile.request_records.get()
        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertEqual(request_record.request_type, MANAGEMENT_MODE_STAGED)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertIn("Recorded staged request", stored_messages[0])

    def test_apply_staged_now_view_executes_staged_path(self):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        config.set_status_applied()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Admin Apply Node",
            client_type="Xray",
            protocol="vmess",
            address="admin-apply.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_DISABLED
        self.profile.save()

        admin_user = self._create_admin_user()
        request = self.request_factory.post(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_apply_staged_now",
                args=[self.profile.pk],
            )
        )
        request.user = admin_user
        self._attach_messages(request)

        response = Passwall2ProfileAdmin(
            Passwall2Profile,
            admin.site,
        ).apply_staged_now_view(request, str(self.profile.pk))

        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        config.refresh_from_db()
        request_record = self.profile.request_records.get()
        apply_job = request_record.apply_job
        self.assertEqual(request_record.status, Passwall2ProfileRequest.STATUS_ACCEPTED)
        self.assertEqual(apply_job.status, Passwall2ProfileApplyJob.STATUS_APPLIED)
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_STAGED)
        self.assertEqual(self.profile.recovery_records.count(), 1)
        self.assertEqual(config.status, "modified")
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertIn("Staged apply completed", stored_messages[0])

    def test_upgrade_packages_now_view_creates_package_upgrade_operation(self):
        admin_user = self._create_admin_user()
        self._create_ssh_device_connection()
        request = self.request_factory.post(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_upgrade_packages_now",
                args=[self.profile.pk],
            )
        )
        request.user = admin_user
        self._attach_messages(request)

        with self._patch_command_schedule():
            response = Passwall2ProfileAdmin(
                Passwall2Profile,
                admin.site,
            ).upgrade_packages_now_view(request, str(self.profile.pk))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_change",
                args=[self.profile.pk],
            ),
        )
        operation = self.profile.package_upgrade_operations.get()
        self.assertEqual(operation.requested_by_id, admin_user.pk)
        self.assertEqual(operation.command.type, "custom")
        self.assertEqual(operation.command.status, "in-progress")
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertIn("Queued router package upgrade", stored_messages[0])

    def test_refresh_package_status_view_creates_package_status_snapshot(self):
        admin_user = self._create_admin_user()
        self._create_ssh_device_connection()
        request = self.request_factory.post(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_refresh_package_status",
                args=[self.profile.pk],
            )
        )
        request.user = admin_user
        self._attach_messages(request)

        with self._patch_command_schedule():
            response = Passwall2ProfileAdmin(
                Passwall2Profile,
                admin.site,
            ).refresh_package_status_view(request, str(self.profile.pk))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_change",
                args=[self.profile.pk],
            ),
        )
        snapshot = self.profile.package_status_snapshots.get()
        self.assertEqual(snapshot.requested_by_id, admin_user.pk)
        self.assertEqual(snapshot.command.type, "custom")
        self.assertEqual(snapshot.command.status, "in-progress")
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertIn("Queued router package status refresh", stored_messages[0])

    def test_import_live_uci_view_creates_router_config_import_operation(self):
        admin_user = self._create_admin_user()
        self._create_ssh_device_connection()
        request = self.request_factory.post(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_import_live_uci",
                args=[self.profile.pk],
            )
        )
        request.user = admin_user
        self._attach_messages(request)

        with self._patch_command_schedule():
            response = Passwall2ProfileAdmin(
                Passwall2Profile,
                admin.site,
            ).import_live_uci_view(request, str(self.profile.pk))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_change",
                args=[self.profile.pk],
            ),
        )
        operation = self.profile.router_config_import_operations.get()
        self.assertEqual(operation.requested_by_id, admin_user.pk)
        self.assertEqual(operation.command.type, "custom")
        self.assertEqual(operation.command.status, "in-progress")
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertIn("Queued live router Passwall2 import", stored_messages[0])

    def test_full_uci_editor_view_prefills_rendered_config_for_superuser(self):
        admin_user = self._create_admin_user()
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Full Editor Node",
            client_type="Xray",
            protocol="vmess",
            address="full-editor.example.com",
            port=443,
            extra_options={"uuid": "11111111-1111-1111-1111-111111111111"},
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.save()
        request = self.request_factory.get(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_edit_full_uci",
                args=[self.profile.pk],
            )
        )
        request.user = admin_user

        response = Passwall2ProfileAdmin(
            Passwall2Profile,
            admin.site,
        ).edit_full_uci_view(request, str(self.profile.pk))
        response.render()

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Review or edit full Passwall2 config", content)
        self.assertIn("config nodes", content)
        self.assertIn("full-editor.example.com", content)
        self.assertIn("11111111-1111-1111-1111-111111111111", content)

    def test_full_uci_editor_view_requires_superuser(self):
        staff_user = self._create_admin_user(superuser=False)
        request = self.request_factory.get(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_edit_full_uci",
                args=[self.profile.pk],
            )
        )
        request.user = staff_user
        self._attach_messages(request)

        response = Passwall2ProfileAdmin(
            Passwall2Profile,
            admin.site,
        ).edit_full_uci_view(request, str(self.profile.pk))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_change",
                args=[self.profile.pk],
            ),
        )
        self.assertEqual(self.profile.import_snapshots.count(), 0)

    def test_full_uci_editor_view_imports_full_config_into_draft(self):
        admin_user = self._create_admin_user()
        request = self.request_factory.post(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_edit_full_uci",
                args=[self.profile.pk],
            ),
            data={
                "uci_config": """config global
\toption enabled '1'
\toption node 'fullnode'

config nodes 'fullnode'
\toption remarks 'Full Node'
\toption type 'Xray'
\toption protocol 'vmess'
\toption address 'full-node.example.com'
\toption port '443'

config global_rules
\toption geoip_update '0'
"""
            },
        )
        request.user = admin_user
        self._attach_messages(request)

        response = Passwall2ProfileAdmin(
            Passwall2Profile,
            admin.site,
        ).edit_full_uci_view(request, str(self.profile.pk))

        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(
            self.profile.latest_import_snapshot.source, PASSWALL2_FULL_UCI_EDITOR_SOURCE
        )
        self.assertTrue(
            any(
                section["type"] == "global_rules"
                for section in self.profile.raw_sections
            )
        )
        self.assertEqual(self.profile.main_node.uci_name, "fullnode")
        self.assertIn("config global_rules", self.profile.rendered_config)
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertIn(
            "Full Passwall2 config imported into draft mode", stored_messages[0]
        )

    def test_full_uci_editor_view_can_suppress_default_static_sections(self):
        admin_user = self._create_admin_user()
        request = self.request_factory.post(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_edit_full_uci",
                args=[self.profile.pk],
            ),
            data={
                "uci_config": """config global
\toption enabled '0'
"""
            },
        )
        request.user = admin_user
        self._attach_messages(request)

        response = Passwall2ProfileAdmin(
            Passwall2Profile,
            admin.site,
        ).edit_full_uci_view(request, str(self.profile.pk))

        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        global_rules_marker = next(
            section
            for section in self.profile.raw_sections
            if section["type"] == "global_rules"
        )
        self.assertTrue(global_rules_marker[SUPPRESS_DEFAULT_STATIC_SECTION_MARKER])
        self.assertNotIn("config global_rules", self.profile.rendered_config)

    def test_full_uci_editor_view_shows_validation_errors_instead_of_500(self):
        admin_user = self._create_admin_user()
        request = self.request_factory.post(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profile_edit_full_uci",
                args=[self.profile.pk],
            ),
            data={"uci_config": "config global\n\toption enabled"},
        )
        request.user = admin_user

        response = Passwall2ProfileAdmin(
            Passwall2Profile,
            admin.site,
        ).edit_full_uci_view(request, str(self.profile.pk))
        response.render()

        self.assertEqual(response.status_code, 200)
        self.assertIn("Invalid option/list line", response.content.decode())

    def test_profile_admin_action_queues_package_status_batch_job(self):
        _, second_profile = self._create_device_with_profile("package-admin-router")
        admin_user = self._create_admin_user()
        self._create_ssh_device_connection()
        self._create_ssh_device_connection(
            device=second_profile.device,
            management_ip="192.0.2.13",
        )
        request = self.request_factory.post(
            "/admin/openwisp_vpn_plugin/passwall2profile/"
        )
        request.user = admin_user
        self._attach_messages(request)
        model_admin = Passwall2ProfileAdmin(
            Passwall2Profile,
            admin.site,
        )

        with self._patch_command_schedule():
            response = model_admin.queue_package_status_refresh_for_selected_profiles(
                request,
                Passwall2Profile.objects.filter(
                    pk__in=[self.profile.pk, second_profile.pk]
                ).order_by("pk"),
            )

        batch_job = Passwall2PackageBatchJob.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(batch_job.results.count(), 2)
        self.assertEqual(
            response.url,
            reverse(
                "admin:openwisp_vpn_plugin_passwall2packagebatchjob_change",
                args=[batch_job.pk],
            ),
        )
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertIn("2 queued, 0 blocked, 0 errors", stored_messages[0])

    def test_profile_admin_action_queues_package_upgrade_batch_job_partially(self):
        _, second_profile = self._create_device_with_profile(
            "package-upgrade-admin-router"
        )
        admin_user = self._create_admin_user()
        self._create_ssh_device_connection()
        self._create_ssh_device_connection(
            device=second_profile.device,
            management_ip="192.0.2.14",
        )
        with self._patch_command_schedule():
            snapshot = create_passwall2_package_status_snapshot(
                self.profile,
                requested_by=admin_user,
            )["snapshot"]
        snapshot.command.status = "success"
        snapshot.command.output = "\n".join(
            [
                "INSTALLED|luci-app-passwall2|25.100.1",
                "UPGRADABLE|luci-app-passwall2|25.100.1|25.100.2",
                "INSTALLED|xray-core|1.8.20",
                "UPGRADABLE|xray-core|none|none",
                "INSTALLED|sing-box|1.11.0",
                "UPGRADABLE|sing-box|none|none",
            ]
        )
        snapshot.command.save(update_fields=("status", "output"))
        request = self.request_factory.post(
            "/admin/openwisp_vpn_plugin/passwall2profile/"
        )
        request.user = admin_user
        self._attach_messages(request)
        model_admin = Passwall2ProfileAdmin(
            Passwall2Profile,
            admin.site,
        )

        with self._patch_command_schedule():
            response = model_admin.queue_package_upgrade_for_selected_profiles(
                request,
                Passwall2Profile.objects.filter(
                    pk__in=[self.profile.pk, second_profile.pk]
                ).order_by("pk"),
            )

        batch_job = Passwall2PackageBatchJob.objects.get(
            operation_type=Passwall2PackageBatchJob.OPERATION_TYPE_UPGRADE
        )
        queued_result = batch_job.results.get(profile=self.profile)
        blocked_result = batch_job.results.get(profile=second_profile)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(batch_job.status, Passwall2PackageBatchJob.STATUS_PARTIAL)
        self.assertEqual(
            queued_result.status,
            Passwall2PackageBatchResult.STATUS_QUEUED,
        )
        self.assertIsNotNone(queued_result.upgrade_operation_id)
        self.assertEqual(
            blocked_result.status,
            Passwall2PackageBatchResult.STATUS_BLOCKED,
        )
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertIn("1 queued, 1 blocked, 0 errors", stored_messages[0])

    def test_profile_admin_latest_package_fleet_summary_marks_stale_status(self):
        self._create_ssh_device_connection()

        with self._patch_command_schedule():
            snapshot = create_passwall2_package_status_snapshot(self.profile)[
                "snapshot"
            ]
        snapshot.command.status = "success"
        snapshot.command.output = "\n".join(
            [
                "INSTALLED|luci-app-passwall2|25.100.1",
                "UPGRADABLE|luci-app-passwall2|none|none",
                "INSTALLED|xray-core|1.8.20",
                "UPGRADABLE|xray-core|none|none",
                "INSTALLED|sing-box|1.11.0",
                "UPGRADABLE|sing-box|none|none",
            ]
        )
        snapshot.command.save(update_fields=("status", "output"))
        stale_created = timezone.now() - timedelta(hours=25)
        Passwall2PackageStatusSnapshot.objects.filter(pk=snapshot.pk).update(
            created=stale_created
        )
        snapshot.refresh_from_db()

        summary = str(
            Passwall2ProfileAdmin(
                Passwall2Profile,
                admin.site,
            ).latest_package_fleet_summary(self.profile)
        )

        self.assertIn("stale", summary)
        self.assertIn("pw2=25.100.1", summary)

    def test_baseline_revision_admin_materialize_view_materializes_selected_profiles(
        self,
    ):
        baseline_revision = Passwall2BaselineRevision.objects.create(
            name="Admin baseline",
            target_scope=Passwall2BaselineRevision.TARGET_SCOPE_GLOBAL,
            auto_detection_time="ping",
            show_node_info=True,
            packet_steering=True,
            accept_icmp=True,
        )
        admin_user = self._create_admin_user()
        request = self.request_factory.post(
            reverse(
                "admin:openwisp_vpn_plugin_passwall2baselinerevision_materialize",
                args=[baseline_revision.pk],
            ),
            data={"target_profiles": [str(self.profile.pk)]},
        )
        request.user = admin_user
        self._attach_messages(request)

        response = Passwall2BaselineRevisionAdmin(
            Passwall2BaselineRevision,
            admin.site,
        ).materialize_view(request, str(baseline_revision.pk))

        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.auto_detection_time, "ping")
        self.assertTrue(self.profile.show_node_info)
        self.assertTrue(self.profile.packet_steering)
        self.assertTrue(self.profile.accept_icmp)
        self.assertEqual(
            self.profile.baseline_materialization_audits.count(),
            1,
        )
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertIn("1 materialized, 0 blocked", stored_messages[0])

    def test_apply_job_admin_action_creates_rollout_job_from_selected_apply_jobs(self):
        _, second_profile = self._create_device_with_profile("rollout-admin-router")
        first_apply_job = self._create_staged_apply_job(
            self.profile, remote_dns="1.1.1.1"
        )
        second_apply_job = self._create_staged_apply_job(
            second_profile,
            remote_dns="8.8.8.8",
        )
        admin_user = self._create_admin_user()
        request = self.request_factory.post(
            "/admin/openwisp_vpn_plugin/passwall2profileapplyjob/"
        )
        request.user = admin_user
        self._attach_messages(request)
        model_admin = Passwall2ProfileApplyJobAdmin(
            Passwall2ProfileApplyJob,
            admin.site,
        )

        response = model_admin.create_rollout_job_from_selected_apply_jobs(
            request,
            Passwall2ProfileApplyJob.objects.filter(
                pk__in=[first_apply_job.pk, second_apply_job.pk]
            ).order_by("pk"),
        )

        rollout_job = Passwall2ProfileRolloutJob.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(rollout_job.results.count(), 2)
        self.assertEqual(
            response.url,
            reverse(
                "admin:openwisp_vpn_plugin_passwall2profilerolloutjob_change",
                args=[rollout_job.pk],
            ),
        )
        stored_messages = [str(message) for message in get_messages(request)]
        self.assertIn("Created rollout job", stored_messages[0])

    def test_invalid_import_fails_closed_without_replacing_existing_children(self):
        existing_node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Existing Node",
            client_type="Xray",
            protocol="vmess",
            address="existing.example.com",
            port=443,
        )
        self.profile.main_node = existing_node
        self.profile.last_imported_uci = "config global\n\toption enabled '1'\n"
        self.profile.save()
        existing_snapshot = Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
        )

        with self.assertRaisesMessage(ValidationError, "Invalid option/list line"):
            import_passwall2_uci(self.profile, "config global\n\toption enabled\n")

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.main_node_id, existing_node.id)
        self.assertEqual(
            self.profile.last_imported_uci, "config global\n\toption enabled '1'\n"
        )
        self.assertEqual(self.profile.nodes.count(), 1)
        self.assertTrue(self.profile.nodes.filter(pk=existing_node.pk).exists())
        self.assertEqual(self.profile.import_snapshots.count(), 1)
        self.assertEqual(self.profile.latest_import_snapshot.pk, existing_snapshot.pk)

    def test_import_zero_node_port_fails_closed_without_silent_coercion(self):
        existing_node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Existing Node",
            client_type="Xray",
            protocol="vmess",
            address="existing.example.com",
            port=443,
        )
        self.profile.main_node = existing_node
        self.profile.save()
        existing_snapshot = Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
        )
        invalid_uci = """config global
	option enabled '1'
	option node 'badnode'

config nodes 'badnode'
	option remarks 'Bad Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'bad.example.com'
	option port '0'
"""

        with self.assertRaises(ValidationError) as error:
            import_passwall2_uci(self.profile, invalid_uci)

        self.assertIn("greater than or equal to 1", str(error.exception))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.main_node_id, existing_node.id)
        self.assertEqual(self.profile.nodes.count(), 1)
        self.assertTrue(self.profile.nodes.filter(pk=existing_node.pk).exists())
        self.assertEqual(self.profile.import_snapshots.count(), 1)
        self.assertEqual(self.profile.latest_import_snapshot.pk, existing_snapshot.pk)

    def test_import_missing_node_port_fails_closed_without_silent_coercion(self):
        existing_node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Existing Node",
            client_type="Xray",
            protocol="vmess",
            address="existing.example.com",
            port=443,
        )
        self.profile.main_node = existing_node
        self.profile.save()
        existing_snapshot = Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
        )
        invalid_uci = """config global
	option enabled '1'
	option node 'badnode'

config nodes 'badnode'
	option remarks 'Bad Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'bad.example.com'
"""

        with self.assertRaises(ValidationError) as error:
            import_passwall2_uci(self.profile, invalid_uci)

        self.assertIn("greater than or equal to 1", str(error.exception))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.main_node_id, existing_node.id)
        self.assertEqual(self.profile.nodes.count(), 1)
        self.assertTrue(self.profile.nodes.filter(pk=existing_node.pk).exists())
        self.assertEqual(self.profile.import_snapshots.count(), 1)
        self.assertEqual(self.profile.latest_import_snapshot.pk, existing_snapshot.pk)

    def test_import_invalid_boolean_fails_closed_without_silent_coercion(self):
        existing_node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Existing Node",
            client_type="Xray",
            protocol="vmess",
            address="existing.example.com",
            port=443,
        )
        self.profile.main_node = existing_node
        self.profile.save()
        existing_snapshot = Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
        )
        invalid_uci = """config global
	option enabled '1'
	option node 'existingnode'

config global_forwarding
	option accept_icmp 'maybe'

config nodes 'existingnode'
	option remarks 'Existing Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'existing.example.com'
	option port '443'
"""

        with self.assertRaises(ValidationError) as error:
            import_passwall2_uci(self.profile, invalid_uci)

        self.assertIn('Invalid boolean value "maybe"', str(error.exception))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.main_node_id, existing_node.id)
        self.assertFalse(self.profile.accept_icmp)
        self.assertEqual(self.profile.import_snapshots.count(), 1)
        self.assertEqual(self.profile.latest_import_snapshot.pk, existing_snapshot.pk)

    def test_socks_service_form_limits_node_choices_to_profile_nodes(self):
        other_device = Device.objects.create(
            organization=self.organization,
            name="other-router",
            mac_address="00:11:22:33:44:66",
            model="",
            os="OpenWrt 23.05",
            system="",
            notes="",
        )
        other_profile = other_device.passwall2_profile
        local_node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Local Node",
            client_type="Xray",
            protocol="vmess",
            address="local.example.com",
            port=443,
        )
        Passwall2Node.objects.create(
            profile=other_profile,
            name="Foreign Node",
            client_type="Xray",
            protocol="vmess",
            address="foreign.example.com",
            port=443,
        )

        form = Passwall2SocksServiceAdminForm(
            instance=Passwall2SocksService(profile=self.profile),
            profile=self.profile,
        )

        self.assertEqual(list(form.fields["node"].queryset), [local_node])

    def test_live_mode_requires_staged_transition_first(self):
        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_LIVE,
                confirm_live_takeover="on",
            ),
            instance=self.profile,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("management_mode", form.errors)

    def test_live_mode_requires_explicit_takeover_confirmation_after_staging(self):
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(management_mode=MANAGEMENT_MODE_LIVE),
            instance=self.profile,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("confirm_live_takeover", form.errors)

    def test_live_mode_accepts_explicit_takeover_confirmation_after_staging(self):
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_LIVE,
                confirm_live_takeover="on",
            ),
            instance=self.profile,
        )

        self.assertTrue(form.is_valid(), form.errors)

    def test_profile_form_exposes_managed_profile_fields_only(self):
        self.profile.auto_detection_time = "ping"
        self.profile.show_node_info = True
        self.profile.packet_steering = True
        self.profile.accept_icmp = True
        self.profile.raw_sections = [
            {
                "type": "global_other",
                "name": "",
                "entries": [
                    {"kind": "option", "key": "tcp_ping_method", "value": "native"},
                ],
            }
        ]
        self.profile.save()

        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                auto_detection_time="ping",
                show_node_info="on",
                packet_steering="on",
                accept_icmp="on",
                raw_sections=json.dumps(self.profile.raw_sections),
            ),
            instance=self.profile,
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertIn("auto_detection_time", form.fields)
        self.assertIn("show_node_info", form.fields)
        self.assertIn("packet_steering", form.fields)
        self.assertIn("accept_icmp", form.fields)
        self.assertNotIn("tcp_ping_method", form.fields)
        updated_profile = form.save(commit=False)
        self.assertEqual(updated_profile.auto_detection_time, "ping")
        self.assertTrue(updated_profile.show_node_info)
        self.assertTrue(updated_profile.packet_steering)
        self.assertTrue(updated_profile.accept_icmp)
        self.assertEqual(updated_profile.raw_sections, self.profile.raw_sections)

    def test_profile_save_blocks_raw_section_name_with_invalid_characters(self):
        self.profile.raw_sections = [
            {
                "type": "custom_section",
                "name": "bad-name!",
                "entries": [{"kind": "option", "key": "enabled", "value": "1"}],
            }
        ]

        with self.assertRaises(ValidationError) as error:
            self.profile.save()

        self.assertIn("raw_sections", error.exception.message_dict)

    def test_profile_save_blocks_raw_section_value_with_newline(self):
        self.profile.raw_sections = [
            {
                "type": "custom_section",
                "name": "safe_name",
                "entries": [
                    {
                        "kind": "option",
                        "key": "payload",
                        "value": "safe\nconfig injected",
                    }
                ],
            }
        ]

        with self.assertRaises(ValidationError) as error:
            self.profile.save()

        self.assertIn("raw_sections", error.exception.message_dict)

    def test_profile_save_blocks_raw_section_value_with_carriage_return(self):
        self.profile.raw_sections = [
            {
                "type": "custom_section",
                "name": "safe_name",
                "entries": [
                    {
                        "kind": "option",
                        "key": "payload",
                        "value": "safe\rconfig injected",
                    }
                ],
            }
        ]

        with self.assertRaises(ValidationError) as error:
            self.profile.save()

        self.assertIn("raw_sections", error.exception.message_dict)

    def test_import_fails_closed_on_invalid_preserved_raw_section_name(self):
        existing_node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Existing Node",
            client_type="Xray",
            protocol="vmess",
            address="existing.example.com",
            port=443,
        )
        self.profile.main_node = existing_node
        self.profile.save()
        existing_snapshot = Passwall2ImportSnapshot.objects.create(
            profile=self.profile,
            raw_uci="config global\n\toption enabled '1'\n",
            redacted_uci="config global\n\toption enabled '1'\n",
            source="manual_admin_import",
        )
        invalid_uci = """config global
	option enabled '1'
	option node 'existingnode'

config customsection 'bad-name!'
	option custom '1'

config nodes 'existingnode'
	option remarks 'Existing Node'
	option type 'Xray'
	option protocol 'vmess'
	option address 'existing.example.com'
	option port '443'
"""

        with self.assertRaises(ValidationError) as error:
            import_passwall2_uci(self.profile, invalid_uci)

        self.assertIn(
            "Raw section names must contain only letters", str(error.exception)
        )
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.main_node_id, existing_node.id)
        self.assertEqual(self.profile.import_snapshots.count(), 1)
        self.assertEqual(self.profile.latest_import_snapshot.pk, existing_snapshot.pk)

    def test_direct_node_save_runs_full_clean_for_invalid_extra_options(self):
        with self.assertRaises(ValidationError) as error:
            Passwall2Node(
                profile=self.profile,
                name="Invalid Node",
                client_type="Xray",
                protocol="vmess",
                address="invalid-node.example.com",
                port=443,
                extra_options={"bad-key!": "value"},
            ).save()

        self.assertIn("extra_options", error.exception.message_dict)

    def test_direct_node_save_blocks_extra_option_value_with_newline(self):
        with self.assertRaises(ValidationError) as error:
            Passwall2Node(
                profile=self.profile,
                name="Injected Node",
                client_type="Xray",
                protocol="vmess",
                address="injected-node.example.com",
                port=443,
                extra_options={"payload": "safe\nconfig injected"},
            ).save()

        self.assertIn("extra_options", error.exception.message_dict)

    def test_direct_node_save_blocks_extra_option_collision_with_modeled_key(self):
        with self.assertRaises(ValidationError) as error:
            Passwall2Node(
                profile=self.profile,
                name="Collision Node",
                client_type="Xray",
                protocol="vmess",
                address="collision-node.example.com",
                port=443,
                extra_options={"address": "override.example.com"},
            ).save()

        self.assertIn("extra_options", error.exception.message_dict)

    def test_direct_node_save_blocks_duplicate_profile_uci_name(self):
        Passwall2Node.objects.create(
            profile=self.profile,
            name="Existing Node",
            client_type="Xray",
            protocol="vmess",
            address="existing-node.example.com",
            port=443,
            uci_name="sharednode",
        )

        with self.assertRaises(ValidationError) as error:
            Passwall2Node(
                profile=self.profile,
                name="Duplicate Node",
                client_type="Xray",
                protocol="vmess",
                address="duplicate-node.example.com",
                port=443,
                uci_name="sharednode",
            ).save()

        self.assertIn("uci_name", error.exception.message_dict)

    def test_direct_node_save_normalizes_trimmed_uci_name(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Trimmed Node",
            client_type="Xray",
            protocol="vmess",
            address="trimmed-node.example.com",
            port=443,
            uci_name=" trimmednode ",
        )

        self.assertEqual(node.uci_name, "trimmednode")

    def test_direct_node_save_blocks_invalid_uci_name_characters(self):
        with self.assertRaises(ValidationError) as error:
            Passwall2Node(
                profile=self.profile,
                name="Invalid UCI Name Node",
                client_type="Xray",
                protocol="vmess",
                address="invalid-uci-node.example.com",
                port=443,
                uci_name="bad-name!",
            ).save()

        self.assertIn("uci_name", error.exception.message_dict)

    def test_direct_subscription_save_runs_full_clean_for_invalid_url(self):
        with self.assertRaises(ValidationError) as error:
            Passwall2Subscription(
                profile=self.profile,
                name="Invalid Subscription",
                url="not-a-valid-url",
            ).save()

        self.assertIn("url", error.exception.message_dict)

    def test_direct_subscription_save_blocks_duplicate_profile_uci_name(self):
        Passwall2Subscription.objects.create(
            profile=self.profile,
            name="Existing Subscription",
            url="https://example.com/sub-1.txt",
            uci_name="sharedsubscription",
        )

        with self.assertRaises(ValidationError) as error:
            Passwall2Subscription(
                profile=self.profile,
                name="Duplicate Subscription",
                url="https://example.com/sub-2.txt",
                uci_name="sharedsubscription",
            ).save()

        self.assertIn("uci_name", error.exception.message_dict)

    def test_direct_subscription_save_blocks_trimmed_duplicate_profile_uci_name(self):
        Passwall2Subscription.objects.create(
            profile=self.profile,
            name="Existing Trimmed Subscription",
            url="https://example.com/sub-existing.txt",
            uci_name="sharedsubscription",
        )

        with self.assertRaises(ValidationError) as error:
            Passwall2Subscription(
                profile=self.profile,
                name="Duplicate Trimmed Subscription",
                url="https://example.com/sub-duplicate.txt",
                uci_name=" sharedsubscription ",
            ).save()

        self.assertIn("uci_name", error.exception.message_dict)

    def test_direct_subscription_save_blocks_extra_option_collision_with_modeled_key(
        self,
    ):
        with self.assertRaises(ValidationError) as error:
            Passwall2Subscription(
                profile=self.profile,
                name="Collision Subscription",
                url="https://example.com/sub.txt",
                extra_options={"url": "https://override.example.com/sub.txt"},
            ).save()

        self.assertIn("extra_options", error.exception.message_dict)

    def test_direct_socks_service_save_blocks_cross_profile_node(self):
        other_device = Device.objects.create(
            organization=self.organization,
            name=f"cross-profile-router-{uuid4().hex[:8]}",
            mac_address=f"00:11:22:44:{uuid4().hex[:2]}:{uuid4().hex[2:4]}",
            model="",
            os="OpenWrt 23.05",
            system="",
            notes="",
        )
        foreign_node = Passwall2Node.objects.create(
            profile=other_device.passwall2_profile,
            name="Foreign Node",
            client_type="Xray",
            protocol="vmess",
            address="foreign-node.example.com",
            port=443,
        )

        with self.assertRaises(ValidationError) as error:
            Passwall2SocksService(
                profile=self.profile,
                node=foreign_node,
                port=1080,
                enabled=True,
            ).save()

        self.assertIn("node", error.exception.message_dict)

    def test_direct_socks_service_save_blocks_disabled_node(self):
        disabled_node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Disabled Socks Node",
            client_type="Xray",
            protocol="vmess",
            address="disabled-socks-node.example.com",
            port=443,
            enabled=False,
        )

        with self.assertRaises(ValidationError) as error:
            Passwall2SocksService(
                profile=self.profile,
                node=disabled_node,
                port=1080,
                enabled=True,
            ).save()

        self.assertIn("node", error.exception.message_dict)

    def test_direct_socks_service_save_rechecks_latest_node_state(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Fresh Then Disabled Node",
            client_type="Xray",
            protocol="vmess",
            address="fresh-then-disabled-node.example.com",
            port=443,
        )
        stale_node = Passwall2Node.objects.get(pk=node.pk)
        service = Passwall2SocksService(
            profile=self.profile,
            node=stale_node,
            port=1080,
            enabled=True,
        )
        Passwall2Node.objects.filter(pk=node.pk).update(enabled=False)

        with self.assertRaises(ValidationError) as error:
            service.save()

        self.assertIn("node", error.exception.message_dict)

    def test_direct_node_save_blocks_disabling_selected_enabled_main_node(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Primary Node",
            client_type="Xray",
            protocol="vmess",
            address="primary-node.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.save()
        node.enabled = False

        with self.assertRaises(ValidationError) as error:
            node.save()

        self.assertIn("enabled", error.exception.message_dict)

    def test_direct_node_save_rechecks_latest_profile_state_before_disabling_main_node(
        self,
    ):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Stale Primary Node",
            client_type="Xray",
            protocol="vmess",
            address="stale-primary-node.example.com",
            port=443,
        )
        stale_node = Passwall2Node.objects.get(pk=node.pk)
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.save()
        stale_node.enabled = False

        with self.assertRaises(ValidationError) as error:
            stale_node.save()

        self.assertIn("enabled", error.exception.message_dict)

    def test_direct_node_delete_blocks_selected_enabled_main_node(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Delete Guard Node",
            client_type="Xray",
            protocol="vmess",
            address="delete-guard-node.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.save()

        with self.assertRaisesMessage(
            ValidationError, "Select a different primary node"
        ):
            node.delete()

    def test_direct_node_save_blocks_disabling_node_used_by_enabled_socks_service(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Socks Referenced Node",
            client_type="Xray",
            protocol="vmess",
            address="socks-referenced-node.example.com",
            port=443,
        )
        Passwall2SocksService.objects.create(
            profile=self.profile,
            node=node,
            port=1080,
            enabled=True,
        )
        node.enabled = False

        with self.assertRaises(ValidationError) as error:
            node.save()

        self.assertIn("enabled", error.exception.message_dict)

    def test_direct_node_delete_blocks_node_used_by_enabled_socks_service(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Delete Socks Guard Node",
            client_type="Xray",
            protocol="vmess",
            address="delete-socks-guard-node.example.com",
            port=443,
        )
        Passwall2SocksService.objects.create(
            profile=self.profile,
            node=node,
            port=1080,
            enabled=True,
        )

        with self.assertRaisesMessage(
            ValidationError,
            "Disable or reassign enabled socks services before deleting this node.",
        ):
            node.delete()

    def test_direct_socks_service_save_blocks_duplicate_profile_uci_name(self):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Shared Socks Node",
            client_type="Xray",
            protocol="vmess",
            address="shared-socks-node.example.com",
            port=443,
        )
        Passwall2SocksService.objects.create(
            profile=self.profile,
            node=node,
            port=1080,
            enabled=True,
            uci_name="sharedsocks",
        )

        with self.assertRaises(ValidationError) as error:
            Passwall2SocksService(
                profile=self.profile,
                node=node,
                port=1081,
                enabled=True,
                uci_name="sharedsocks",
            ).save()

        self.assertIn("uci_name", error.exception.message_dict)

    def test_direct_socks_service_save_blocks_extra_option_collision_with_modeled_key(
        self,
    ):
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Collision Socks Node",
            client_type="Xray",
            protocol="vmess",
            address="collision-socks-node.example.com",
            port=443,
        )

        with self.assertRaises(ValidationError) as error:
            Passwall2SocksService(
                profile=self.profile,
                node=node,
                port=1080,
                enabled=True,
                extra_options={"port": 2080},
            ).save()

        self.assertIn("extra_options", error.exception.message_dict)

    def test_m4_managed_subset_is_exposed_only_on_full_profile_admin(self):
        # Arrange
        managed_subset = {
            "auto_detection_time",
            "show_node_info",
            "packet_steering",
            "accept_icmp",
        }

        # Act
        full_admin_fields = set(Passwall2ProfileAdmin.fields)
        inline_fields = set(Passwall2ProfileInline.fields)

        # Assert
        self.assertTrue(managed_subset.issubset(full_admin_fields))
        self.assertTrue(managed_subset.isdisjoint(inline_fields))
        self.assertNotIn("prefer_nft", full_admin_fields)
        self.assertNotIn("tcp_proxy_way", full_admin_fields)
        self.assertNotIn("ipv6_tproxy", full_admin_fields)

    def test_enabled_profile_requires_main_node(self):
        self.profile.enabled = True
        with self.assertRaisesMessage(
            ValidationError,
            "Choose a primary node before enabling Passwall2.",
        ):
            self.profile.full_clean()


class Passwall2M5BaselineRuntimeTests(TransactionTestCase):
    def setUp(self):
        unique = uuid4().hex[:8]
        self.organization = Organization.objects.create(
            name="Baseline Org",
            slug=f"baseline-org-{unique}",
        )
        self.device_group = DeviceGroup.objects.create(
            organization=self.organization,
            name=f"Baseline Group {unique}",
        )
        self.device = Device.objects.create(
            organization=self.organization,
            group=self.device_group,
            name=f"baseline-router-{unique}",
            mac_address=f"10:20:30:40:{unique[:2]}:{unique[2:4]}",
            model="",
            os="OpenWrt 23.05",
            system="",
            notes="",
        )
        self.profile = self.device.passwall2_profile
        self.baseline_revision = Passwall2BaselineRevision.objects.create(
            name="M5 narrow baseline",
            target_scope=Passwall2BaselineRevision.TARGET_SCOPE_GLOBAL,
            auto_detection_time="ping",
            show_node_info=True,
            packet_steering=True,
            accept_icmp=True,
        )
        self.second_device = Device.objects.create(
            organization=self.organization,
            group=self.device_group,
            name=f"baseline-router-2-{unique}",
            mac_address=f"10:20:30:41:{unique[:2]}:{unique[2:4]}",
            model="",
            os="OpenWrt 23.05",
            system="",
            notes="",
        )
        self.second_profile = self.second_device.passwall2_profile
        self.other_organization = Organization.objects.create(
            name="Other Baseline Org",
            slug=f"other-baseline-org-{unique}",
        )
        self.other_device_group = DeviceGroup.objects.create(
            organization=self.other_organization,
            name=f"Other Baseline Group {unique}",
        )
        self.other_device = Device.objects.create(
            organization=self.other_organization,
            group=self.other_device_group,
            name=f"baseline-router-3-{unique}",
            mac_address=f"10:20:30:42:{unique[:2]}:{unique[2:4]}",
            model="",
            os="OpenWrt 23.05",
            system="",
            notes="",
        )
        self.other_profile = self.other_device.passwall2_profile

    def test_m5_baseline_materializes_eligible_profile_into_draft_only(self):
        result = materialize_baseline_revision_to_profile_draft(
            self.baseline_revision,
            self.profile,
        )
        self.profile.refresh_from_db()
        audit_entry = self.profile.baseline_materialization_audits.get()

        self.assertEqual(result["profile"].pk, self.profile.pk)
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertEqual(self.profile.auto_detection_time, "ping")
        self.assertTrue(self.profile.show_node_info)
        self.assertTrue(self.profile.packet_steering)
        self.assertTrue(self.profile.accept_icmp)
        self.assertEqual(
            audit_entry.status,
            Passwall2BaselineMaterializationAudit.STATUS_MATERIALIZED,
        )
        self.assertEqual(audit_entry.management_mode_before, MANAGEMENT_MODE_DISABLED)
        self.assertEqual(audit_entry.management_mode_after, MANAGEMENT_MODE_DISABLED)
        self.assertEqual(
            audit_entry.baseline_payload,
            {
                "auto_detection_time": "ping",
                "show_node_info": True,
                "packet_steering": True,
                "accept_icmp": True,
            },
        )
        self.assertEqual(audit_entry.materialized_fields, result["materialized_fields"])
        self.assertEqual(audit_entry.blocked_codes, [])

    def test_m5_baseline_revision_defaults_fail_closed_without_organization(self):
        with self.assertRaisesMessage(
            ValidationError,
            "Choose an organization before using organization-scoped baseline materialization.",
        ):
            Passwall2BaselineRevision.objects.create(name="Default safe baseline")

    def test_m5_org_scoped_device_group_must_match_baseline_organization(self):
        with self.assertRaisesMessage(
            ValidationError,
            "Organization-scoped baseline revisions may only pin a device group from the same organization.",
        ):
            Passwall2BaselineRevision.objects.create(
                name="Invalid org-group baseline",
                target_scope=Passwall2BaselineRevision.TARGET_SCOPE_ORGANIZATION,
                organization=self.organization,
                device_group=self.other_device_group,
            )

    def test_m5_baseline_materialization_blocks_ineligible_profile(self):
        Passwall2Profile.objects.filter(pk=self.profile.pk).update(
            raw_sections=[
                {
                    "type": "global_other",
                    "name": "",
                    "entries": [
                        {
                            "kind": "option",
                            "key": "tcp_ping_method",
                            "value": "native",
                        }
                    ],
                }
            ]
        )
        self.profile.refresh_from_db()

        with self.assertRaisesMessage(
            ValidationError,
            "This device profile is not eligible for shared-baseline draft materialization.",
        ):
            materialize_baseline_revision_to_profile_draft(
                self.baseline_revision,
                self.profile,
            )

        audit_entry = self.profile.baseline_materialization_audits.get()
        self.assertEqual(
            audit_entry.status,
            Passwall2BaselineMaterializationAudit.STATUS_BLOCKED,
        )
        self.assertEqual(audit_entry.materialized_fields, [])
        self.assertEqual(
            audit_entry.blocked_codes,
            [
                "device-local-preserved-raw-content",
                "duplicate-singleton-or-raw-managed-ambiguity",
            ],
        )
        self.assertEqual(audit_entry.management_mode_before, MANAGEMENT_MODE_DISABLED)
        self.assertEqual(audit_entry.management_mode_after, MANAGEMENT_MODE_DISABLED)

    def test_m5_baseline_materialization_never_directly_publishes_to_staged_live_or_router(
        self,
    ):
        config = Config.objects.create(
            device=self.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Managed Node",
            client_type="Xray",
            protocol="vmess",
            address="managed.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        config.refresh_from_db()
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)
        self.assertTrue(config.templates.filter(pk=template.pk).exists())

        materialize_baseline_revision_to_profile_draft(
            self.baseline_revision,
            self.profile,
        )
        self.profile.refresh_from_db()
        config.refresh_from_db()

        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(self.profile.is_management_enabled)
        self.assertFalse(config.templates.filter(pk=template.pk).exists())
        self.assertEqual(self.profile.target_path, PASSWALL2_STAGING_TEMPLATE_PATH)

    def test_m5_batch_baseline_materialization_returns_per_profile_results(self):
        Passwall2Profile.objects.filter(pk=self.second_profile.pk).update(
            raw_sections=[
                {
                    "type": "global_other",
                    "name": "",
                    "entries": [
                        {
                            "kind": "option",
                            "key": "tcp_ping_method",
                            "value": "native",
                        }
                    ],
                }
            ]
        )
        self.second_profile.refresh_from_db()

        result = materialize_baseline_revision_to_profiles_draft(
            self.baseline_revision,
            [self.profile, self.second_profile],
        )
        self.profile.refresh_from_db()
        self.second_profile.refresh_from_db()

        self.assertEqual(result["baseline_revision"].pk, self.baseline_revision.pk)
        self.assertEqual(len(result["results"]), 2)

        eligible_result = result["results"][0]
        self.assertEqual(eligible_result["status"], "materialized")
        self.assertEqual(eligible_result["profile"].pk, self.profile.pk)
        self.assertEqual(
            eligible_result["materialized_fields"],
            [
                "auto_detection_time",
                "show_node_info",
                "packet_steering",
                "accept_icmp",
            ],
        )
        self.assertEqual(
            eligible_result["management_mode"],
            MANAGEMENT_MODE_DISABLED,
        )
        self.assertEqual(eligible_result["blocked_reasons"], [])
        self.assertEqual(eligible_result["codes"], [])
        self.assertEqual(self.profile.auto_detection_time, "ping")
        self.assertTrue(self.profile.show_node_info)
        self.assertTrue(self.profile.packet_steering)
        self.assertTrue(self.profile.accept_icmp)
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)

        blocked_result = result["results"][1]
        self.assertEqual(blocked_result["status"], "blocked")
        self.assertEqual(blocked_result["profile"].pk, self.second_profile.pk)
        self.assertEqual(blocked_result["materialized_fields"], [])
        self.assertIn(
            "device-local-preserved-raw-content",
            blocked_result["codes"],
        )
        self.assertEqual(
            blocked_result["management_mode"],
            MANAGEMENT_MODE_DISABLED,
        )
        self.assertTrue(blocked_result["blocked_reasons"])
        self.assertEqual(self.second_profile.auto_detection_time, "tcping")
        self.assertFalse(self.second_profile.show_node_info)
        self.assertFalse(self.second_profile.packet_steering)
        self.assertFalse(self.second_profile.accept_icmp)
        self.assertEqual(self.second_profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertEqual(self.profile.baseline_materialization_audits.count(), 1)
        self.assertEqual(self.second_profile.baseline_materialization_audits.count(), 1)

    def test_m5_batch_baseline_materialization_rejects_duplicate_profiles(self):
        with self.assertRaisesMessage(
            ValidationError,
            "cannot include the same device profile more than once",
        ):
            materialize_baseline_revision_to_profiles_draft(
                self.baseline_revision,
                [self.profile, self.profile],
            )

        self.assertEqual(self.profile.baseline_materialization_audits.count(), 0)

    def test_m5_single_profile_materialization_reloads_latest_profile_state(self):
        stale_profile = Passwall2Profile.objects.get(pk=self.profile.pk)
        Passwall2Profile.objects.filter(pk=self.profile.pk).update(
            notes="Keep this newer note while materializing the baseline.",
        )

        materialize_baseline_revision_to_profile_draft(
            self.baseline_revision,
            stale_profile,
        )
        self.profile.refresh_from_db()

        self.assertEqual(
            self.profile.notes,
            "Keep this newer note while materializing the baseline.",
        )
        self.assertEqual(self.profile.auto_detection_time, "ping")
        self.assertTrue(self.profile.show_node_info)
        self.assertTrue(self.profile.packet_steering)
        self.assertTrue(self.profile.accept_icmp)

    def test_m5_baseline_materialization_audit_records_are_append_only(self):
        audit_entry = materialize_baseline_revision_to_profile_draft(
            self.baseline_revision,
            self.profile,
        )["profile"].baseline_materialization_audits.get()
        audit_entry.status = Passwall2BaselineMaterializationAudit.STATUS_BLOCKED

        with self.assertRaises(ValidationError) as error:
            audit_entry.save()

        self.assertIn("append-only", str(error.exception))

    def test_m5_batch_baseline_materialization_keeps_staged_profile_draft_only(self):
        config = Config.objects.create(
            device=self.profile.device,
            backend=OPENWRT_BACKEND,
            config={},
        )
        node = Passwall2Node.objects.create(
            profile=self.profile,
            name="Managed Node",
            client_type="Xray",
            protocol="vmess",
            address="managed.example.com",
            port=443,
        )
        self.profile.main_node = node
        self.profile.enabled = True
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        config.refresh_from_db()
        template = Template.objects.get(name=PASSWALL2_TEMPLATE_NAME)
        self.assertTrue(config.templates.filter(pk=template.pk).exists())

        result = materialize_baseline_revision_to_profiles_draft(
            self.baseline_revision,
            [self.profile],
        )
        self.profile.refresh_from_db()
        config.refresh_from_db()

        self.assertEqual(result["results"][0]["status"], "materialized")
        self.assertEqual(self.profile.management_mode, MANAGEMENT_MODE_DISABLED)
        self.assertFalse(self.profile.is_management_enabled)
        self.assertFalse(config.templates.filter(pk=template.pk).exists())
        self.assertEqual(self.profile.target_path, PASSWALL2_STAGING_TEMPLATE_PATH)

    def test_m5_global_scope_allows_explicit_cross_organization_target(self):
        result = materialize_baseline_revision_to_profiles_draft(
            self.baseline_revision,
            [self.other_profile],
        )
        self.other_profile.refresh_from_db()

        self.assertEqual(result["results"][0]["status"], "materialized")
        self.assertEqual(self.other_profile.auto_detection_time, "ping")
        self.assertTrue(self.other_profile.show_node_info)
        self.assertTrue(self.other_profile.packet_steering)
        self.assertTrue(self.other_profile.accept_icmp)
        self.assertEqual(self.other_profile.management_mode, MANAGEMENT_MODE_DISABLED)

    def test_m5_global_scope_device_group_allow_list_blocks_out_of_group_target(self):
        scoped_revision = Passwall2BaselineRevision.objects.create(
            name="M5 group baseline",
            target_scope=Passwall2BaselineRevision.TARGET_SCOPE_GLOBAL,
            device_group=self.device_group,
            auto_detection_time="ping",
            show_node_info=True,
            packet_steering=True,
            accept_icmp=True,
        )

        result = materialize_baseline_revision_to_profiles_draft(
            scoped_revision,
            [self.profile, self.other_profile],
        )
        self.profile.refresh_from_db()
        self.other_profile.refresh_from_db()

        allowed_result = result["results"][0]
        self.assertEqual(allowed_result["status"], "materialized")
        self.assertEqual(allowed_result["codes"], [])
        self.assertEqual(self.profile.auto_detection_time, "ping")
        self.assertTrue(self.profile.show_node_info)
        self.assertTrue(self.profile.packet_steering)
        self.assertTrue(self.profile.accept_icmp)

        blocked_result = result["results"][1]
        self.assertEqual(blocked_result["status"], "blocked")
        self.assertIn(
            "baseline-target-not-in-allowed-device-group",
            blocked_result["codes"],
        )
        self.assertEqual(blocked_result["materialized_fields"], [])
        self.assertEqual(
            blocked_result["management_mode"],
            MANAGEMENT_MODE_DISABLED,
        )
        self.assertEqual(self.other_profile.auto_detection_time, "tcping")
        self.assertFalse(self.other_profile.show_node_info)
        self.assertFalse(self.other_profile.packet_steering)
        self.assertFalse(self.other_profile.accept_icmp)

    def test_m5_organization_scope_blocks_cross_org_targets_without_writes(self):
        scoped_revision = Passwall2BaselineRevision.objects.create(
            name="M5 org baseline",
            target_scope=Passwall2BaselineRevision.TARGET_SCOPE_ORGANIZATION,
            organization=self.organization,
            auto_detection_time="ping",
            show_node_info=True,
            packet_steering=True,
            accept_icmp=True,
        )

        result = materialize_baseline_revision_to_profiles_draft(
            scoped_revision,
            [self.profile, self.other_profile],
        )
        self.profile.refresh_from_db()
        self.other_profile.refresh_from_db()

        allowed_result = result["results"][0]
        self.assertEqual(allowed_result["status"], "materialized")
        self.assertEqual(allowed_result["codes"], [])
        self.assertEqual(self.profile.auto_detection_time, "ping")
        self.assertTrue(self.profile.show_node_info)
        self.assertTrue(self.profile.packet_steering)
        self.assertTrue(self.profile.accept_icmp)

        blocked_result = result["results"][1]
        self.assertEqual(blocked_result["status"], "blocked")
        self.assertIn("baseline-target-out-of-scope", blocked_result["codes"])
        self.assertEqual(blocked_result["materialized_fields"], [])
        self.assertEqual(
            blocked_result["management_mode"],
            MANAGEMENT_MODE_DISABLED,
        )
        self.assertEqual(self.other_profile.auto_detection_time, "tcping")
        self.assertFalse(self.other_profile.show_node_info)
        self.assertFalse(self.other_profile.packet_steering)
        self.assertFalse(self.other_profile.accept_icmp)

    def test_m5_organization_scope_device_group_allow_list_blocks_same_org_out_of_group_target(
        self,
    ):
        unique = uuid4().hex[:8]
        ungrouped_device = Device.objects.create(
            organization=self.organization,
            name=f"baseline-router-4-{unique}",
            mac_address=f"10:20:30:43:{unique[:2]}:{unique[2:4]}",
            model="",
            os="OpenWrt 23.05",
            system="",
            notes="",
        )
        ungrouped_profile = ungrouped_device.passwall2_profile
        scoped_revision = Passwall2BaselineRevision.objects.create(
            name="M5 org group baseline",
            target_scope=Passwall2BaselineRevision.TARGET_SCOPE_ORGANIZATION,
            organization=self.organization,
            device_group=self.device_group,
            auto_detection_time="ping",
            show_node_info=True,
            packet_steering=True,
            accept_icmp=True,
        )

        result = materialize_baseline_revision_to_profiles_draft(
            scoped_revision,
            [self.profile, ungrouped_profile],
        )
        self.profile.refresh_from_db()
        ungrouped_profile.refresh_from_db()

        self.assertEqual(result["results"][0]["status"], "materialized")
        blocked_result = result["results"][1]
        self.assertEqual(blocked_result["status"], "blocked")
        self.assertIn(
            "baseline-target-not-in-allowed-device-group",
            blocked_result["codes"],
        )
        self.assertEqual(blocked_result["materialized_fields"], [])
        self.assertEqual(
            blocked_result["management_mode"],
            MANAGEMENT_MODE_DISABLED,
        )
        self.assertEqual(ungrouped_profile.auto_detection_time, "tcping")
        self.assertFalse(ungrouped_profile.show_node_info)
        self.assertFalse(ungrouped_profile.packet_steering)
        self.assertFalse(ungrouped_profile.accept_icmp)

    @unittest.skip(
        "Blocked future-contract scaffold only: broader M5 runtime baseline materialization is not implemented yet; any future baseline must still materialize only into per-device drafts."
    )
    def test_future_m5_baseline_materializes_only_into_device_drafts(self):
        # Arrange
        # Future M5 baseline inputs and a target device draft will be defined later.

        # Act
        # Future baseline materialization API will be invoked here.

        # Assert
        # The resulting materialization must exist only as a per-device draft.
        pass

    @unittest.skip(
        "Blocked future-contract scaffold only: broader M5 runtime baseline publication flow is not implemented yet; any future baseline may not publish directly to staged/live or routers."
    )
    def test_future_m5_baseline_cannot_publish_directly_to_staged_live_or_routers(self):
        # Arrange
        # Future M5 baseline publication attempt inputs will be defined later.

        # Act
        # Future direct publication attempt will be exercised here.

        # Assert
        # Direct baseline publication to staged/live or routers must be rejected.
        pass

    @unittest.skip(
        "Blocked future-contract scaffold only: broader M5 shared-baseline input validation is not implemented yet; imported secrets, raw imported UCI, unresolved conflicts, and device-local preserved raw content are forbidden shared inputs."
    )
    def test_future_m5_baseline_forbids_sensitive_conflicted_and_device_local_shared_inputs(
        self,
    ):
        # Arrange
        # Future shared-baseline candidate inputs will include forbidden imported data.

        # Act
        # Future shared-baseline validation will be invoked here.

        # Assert
        # Shared baseline creation must reject forbidden imported and device-local inputs.
        pass

    @unittest.skip(
        "Blocked future-contract scaffold only: broader M5 precedence resolution is not implemented yet; baseline defaults -> cohort adjustments -> device overrides -> device-local preserved raw applies only as local review/fallback input."
    )
    def test_future_m5_baseline_precedence_orders_shared_and_device_local_layers(self):
        # Arrange
        # Future baseline, cohort, device override, and preserved raw inputs will be defined later.

        # Act
        # Future precedence resolution will be invoked here.

        # Assert
        # Resolution order must be baseline defaults -> cohort adjustments -> device overrides -> device-local preserved raw only for local review/fallback.
        pass

    @unittest.skip(
        "Blocked future-contract scaffold only: broader M5 conflict and forbidden shared-baseline enforcement is not implemented yet; any future baseline encountering unresolved conflicts or forbidden shared data on a device must stop at per-device draft review only and may not materialize/publish through staged/live or direct router publication."
    )
    def test_future_m5_baseline_conflicts_or_forbidden_shared_data_stop_at_device_draft_review(
        self,
    ):
        # Arrange
        # Future baseline inputs for a device with unresolved conflicts or forbidden shared-baseline data will be defined later.

        # Act
        # Future baseline materialization/publication flow will be invoked here.

        # Assert
        # Processing must stop at per-device draft review only and must not continue into staged/live or direct router publication.
        pass

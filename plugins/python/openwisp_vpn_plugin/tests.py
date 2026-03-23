import json
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TransactionTestCase
from django.urls import reverse

from openwisp_controller.config.models import Config, Device, Template
from openwisp_users.models import Organization

from .constants import (
    DEFAULT_DNS_HOSTS,
    MANAGEMENT_MODE_DISABLED,
    MANAGEMENT_MODE_LIVE,
    MANAGEMENT_MODE_STAGED,
    OPENWRT_BACKEND,
    PASSWALL2_STAGING_TEMPLATE_PATH,
    PASSWALL2_TEMPLATE_NAME,
    PASSWALL2_TEMPLATE_PATH,
)
from .context import get_passwall2_context
from .forms import Passwall2ProfileAdminForm, Passwall2SocksServiceAdminForm
from .models import (
    Passwall2ImportSnapshot,
    Passwall2Node,
    Passwall2Profile,
    Passwall2SocksService,
    Passwall2Subscription,
)
from .renderers import render_passwall2_profile
from .safety import (
    evaluate_import_conflicts,
    evaluate_config_refresh,
    evaluate_management_mode_transition,
    evaluate_profile_publication_requirements,
    evaluate_template_binding,
    should_clear_deactivation_lock,
    should_lock_passwall2_sync,
)
from .services import import_passwall2_uci
from .signals import ensure_profiles_for_existing_devices
from .template_sync import (
    has_passwall2_deactivation_lock,
    sync_template_binding_for_device,
)


class Passwall2PluginTests(TransactionTestCase):
    def setUp(self):
        unique = uuid4().hex[:8]
        self.request_factory = RequestFactory()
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
            "tcp_proxy_way": self.profile.tcp_proxy_way,
            "ipv6_tproxy": "on" if self.profile.ipv6_tproxy else "",
            "prefer_nft": "on" if self.profile.prefer_nft else "",
            "notes": self.profile.notes,
            "raw_sections": "[]",
            "last_imported_uci": self.profile.last_imported_uci,
        }
        data.update(overrides)
        return data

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

    def test_device_creation_creates_profile(self):
        self.assertIsInstance(self.profile, Passwall2Profile)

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
        self.profile.prefer_nft = False
        self.profile.tcp_proxy_way = "tproxy"
        self.profile.ipv6_tproxy = True
        self.profile.auto_detection_time = "ping"
        self.profile.show_node_info = True
        self.profile.save()

        rendered = render_passwall2_profile(self.profile)

        self.assertIn("config global", rendered)
        self.assertIn("config global_forwarding", rendered)
        self.assertIn(f"\toption node '{node.uci_section_name}'", rendered)
        self.assertIn("\toption prefer_nft '0'", rendered)
        self.assertIn("\toption tcp_proxy_way 'tproxy'", rendered)
        self.assertIn("\toption ipv6_tproxy '1'", rendered)
        self.assertIn("config global_other", rendered)
        self.assertIn("\toption auto_detection_time 'ping'", rendered)
        self.assertIn("\toption show_node_info '1'", rendered)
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
        self.assertIn("config global_rules", rendered)
        self.assertIn("\toption geosite_update '1'", rendered)
        self.assertIn("config global_app", rendered)
        self.assertIn("\toption xray_file '/usr/bin/xray'", rendered)
        self.assertIn("config global_singbox", rendered)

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
        self.assertEqual(self.profile.auto_detection_time, "tcping")
        self.assertFalse(self.profile.show_node_info)
        self.assertEqual(node.uci_name, "rulenode")
        self.assertEqual(subscription.uci_name, "sub_main")
        self.assertEqual(subscription.filter_keep_list, "ru\nmoscow")
        self.assertEqual(socks_service.uci_name, "socksa")
        self.assertEqual(socks_service.port, 1081)
        self.assertEqual(socks_service.node_id, node.id)
        self.assertEqual(len(self.profile.raw_sections), 1)
        self.assertEqual(self.profile.raw_sections[0]["type"], "global_other")
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
            ["empty_value"],
        )

        rendered = render_passwall2_profile(self.profile)
        self.assertIn("config global_forwarding", rendered)
        self.assertIn("\toption prefer_nft '1'", rendered)
        self.assertIn("\toption tcp_proxy_way 'redirect'", rendered)
        self.assertIn("\toption ipv6_tproxy '0'", rendered)
        self.assertIn("config global_other", rendered)
        self.assertIn("\toption auto_detection_time 'tcping'", rendered)
        self.assertIn("\toption show_node_info '0'", rendered)
        self.assertIn("\toption empty_value ''", rendered)
        self.assertIn("config socks 'socksa'", rendered)
        self.assertIn("config nodes 'rulenode'", rendered)
        self.assertIn("config subscribe_list 'sub_main'", rendered)

        diff = self.profile.imported_config_diff
        self.assertIn("--- imported /etc/config/passwall2", diff)
        self.assertIn("+++ rendered Passwall2 draft (redacted review)", diff)
        self.assertIn("+\toption node_socks_port '1070'", diff)

    def test_import_creates_append_only_snapshots_and_redacts_sensitive_review(self):
        uci_config = """config global
	option enabled '1'
	option node 'secret-node'

config nodes 'secret-node'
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

    def test_duplicate_imported_global_forwarding_sections_are_preserved_and_blocked(
        self,
    ):
        uci_config = """config global
	option enabled '1'
	option node 'firstnode'

config global_forwarding
	option prefer_nft '1'
	option tcp_proxy_way 'redirect'

config global_forwarding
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
        self.assertTrue(self.profile.prefer_nft)
        self.assertEqual(self.profile.tcp_proxy_way, "redirect")
        self.assertEqual(len(self.profile.raw_sections), 1)
        self.assertEqual(self.profile.raw_sections[0]["type"], "global_forwarding")

        rendered = render_passwall2_profile(self.profile)
        self.assertEqual(rendered.splitlines().count("config global_forwarding"), 2)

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
        self.assertEqual(len(self.profile.raw_sections), 2)
        self.assertEqual(self.profile.raw_sections[0]["type"], "global_other")
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[0]["entries"]],
            ["packet_steering"],
        )
        self.assertEqual(self.profile.raw_sections[1]["type"], "global_other")
        self.assertEqual(
            [entry["key"] for entry in self.profile.raw_sections[1]["entries"]],
            ["auto_detection_time", "show_node_info", "tcp_ping_method"],
        )

        latest_snapshot = self.profile.latest_import_snapshot
        self.assertTrue(latest_snapshot.has_unresolved_conflicts)
        self.assertEqual(
            latest_snapshot.unresolved_conflicts[0]["code"],
            "duplicate-imported-global_other",
        )

        rendered = render_passwall2_profile(self.profile)
        self.assertEqual(rendered.splitlines().count("config global_other"), 3)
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

    def test_acknowledged_latest_conflicts_allow_staged_and_live_transition(self):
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
        profile = form.save(commit=False)
        profile.save()
        latest_snapshot = profile.latest_import_snapshot
        latest_snapshot.acknowledge_conflicts(
            actor=admin_user,
            reason=form.pending_import_conflict_acknowledgement["reason"],
        )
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
        profile.full_clean()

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
        self.assertEqual(
            latest_snapshot.unresolved_conflicts[-1]["code"],
            "selected-main-node-not-imported",
        )
        self.assertEqual(latest_snapshot.conflict_resolution_state, "unacknowledged")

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
	option node 'secret-node'

config global
	option enabled '0'
	option node 'secret-node'

config nodes 'secret-node'
	option remarks 'Secret Node'
	option type 'Xray'
	option protocol 'trojan'
	option address 'secret.example.com'
	option port '443'
	option password 'super-secret'
"""
        clean_uci = """config global
	option enabled '1'
	option node 'secret-node'

config nodes 'secret-node'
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
        staged_form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                management_mode=MANAGEMENT_MODE_STAGED,
            ),
            instance=self.profile,
        )
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        self.profile.management_mode = MANAGEMENT_MODE_LIVE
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
        self.assertIn("[redacted]", takeover_diff)

    def test_model_validation_allows_live_after_staged_transition(self):
        self.profile.management_mode = MANAGEMENT_MODE_STAGED
        self.profile.save()
        self.profile.management_mode = MANAGEMENT_MODE_LIVE

        self.profile.full_clean()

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

    def test_profile_form_exposes_managed_global_other_fields_only(self):
        self.profile.auto_detection_time = "ping"
        self.profile.show_node_info = True
        self.profile.raw_sections = [
            {
                "type": "global_other",
                "name": "",
                "entries": [
                    {"kind": "option", "key": "packet_steering", "value": "1"},
                ],
            }
        ]
        self.profile.save()

        form = Passwall2ProfileAdminForm(
            data=self._build_profile_form_data(
                auto_detection_time="ping",
                show_node_info="on",
                raw_sections=json.dumps(self.profile.raw_sections),
            ),
            instance=self.profile,
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertIn("auto_detection_time", form.fields)
        self.assertIn("show_node_info", form.fields)
        self.assertNotIn("packet_steering", form.fields)
        updated_profile = form.save(commit=False)
        self.assertEqual(updated_profile.auto_detection_time, "ping")
        self.assertTrue(updated_profile.show_node_info)
        self.assertEqual(updated_profile.raw_sections, self.profile.raw_sections)

    def test_enabled_profile_requires_main_node(self):
        self.profile.enabled = True
        with self.assertRaisesMessage(
            ValidationError,
            "Choose a primary node before enabling Passwall2.",
        ):
            self.profile.full_clean()

from collections import OrderedDict

from django.utils.translation import gettext_lazy as _

OPENWRT_BACKEND = "netjsonconfig.OpenWrt"
OPENWISP_SSH_CONNECTOR = "openwisp_controller.connection.connectors.ssh.Ssh"
PASSWALL2_TEMPLATE_NAME = "__passwall2_managed__"
PASSWALL2_TEMPLATE_PATH = "/etc/config/passwall2"
PASSWALL2_STAGING_TEMPLATE_PATH = "/etc/openwisp/passwall2.generated"
PASSWALL2_PACKAGE_MANAGER_OPKG = "opkg"
PASSWALL2_FULL_UCI_EDITOR_SOURCE = "full_uci_editor"
PASSWALL2_ROUTER_CONFIG_IMPORT_SOURCE = "router_ssh_import"
PASSWALL2_ROUTER_CONFIG_FETCH_BEGIN_MARKER = "__OPENWISP_PASSWALL2_BEGIN__"
PASSWALL2_ROUTER_CONFIG_FETCH_END_MARKER = "__OPENWISP_PASSWALL2_END__"
SUPPRESS_DEFAULT_STATIC_SECTION_MARKER = "suppress_default_static_section"
PASSWALL2_PACKAGE_STATUS_STALE_AFTER_HOURS = 24
PASSWALL2_PACKAGE_UPGRADE_TARGET_PACKAGES = (
    "luci-app-passwall2",
    "passwall2",
    "xray-core",
    "xray",
    "sing-box",
)
PASSWALL2_DEACTIVATION_LOCK_CONTEXT_KEY = (
    "openwisp_vpn_plugin.passwall2_deactivation_lock"
)

DEFAULT_DNS_HOSTS = "cloudflare-dns.com 1.1.1.1\ndns.google.com 8.8.8.8"
DEFAULT_USER_AGENT = "passwall2"
DEFAULT_AUTO_DETECTION_TIME = "tcping"

MANAGEMENT_MODE_DISABLED = "disabled"
MANAGEMENT_MODE_STAGED = "staged"
MANAGEMENT_MODE_LIVE = "live"
MANAGEMENT_MODE_CHOICES = (
    (
        MANAGEMENT_MODE_DISABLED,
        _("Draft only, do not publish to the router"),
    ),
    (
        MANAGEMENT_MODE_STAGED,
        _("Publish to a safe staging file on the router"),
    ),
    (
        MANAGEMENT_MODE_LIVE,
        _("Replace /etc/config/passwall2 on the router"),
    ),
)

ACCESS_MODE_CHOICES = (
    ("", _("Auto")),
    ("direct", _("Direct")),
    ("proxy", _("Proxy")),
)

DIRECT_DNS_PROTOCOL_CHOICES = (
    ("auto", _("Auto")),
    ("tcp", "TCP"),
    ("udp", "UDP"),
    ("doh", "DoH"),
    ("tls", "TLS (DoT)"),
    ("quic", "QUIC (DoQ)"),
    ("http3", "HTTP3 (DoH3)"),
)

REMOTE_DNS_PROTOCOL_CHOICES = tuple(
    choice for choice in DIRECT_DNS_PROTOCOL_CHOICES if choice[0] != "auto"
)

DNS_QUERY_STRATEGY_CHOICES = (
    ("UseIP", "UseIP"),
    ("UseIPv4", "UseIPv4"),
    ("UseIPv6", "UseIPv6"),
)

LOG_LEVEL_CHOICES = (
    ("debug", _("Debug")),
    ("info", _("Info")),
    ("warning", _("Warning")),
    ("error", _("Error")),
)

TCP_PROXY_WAY_CHOICES = (
    ("redirect", _("Redirect")),
    ("tproxy", _("TPROXY")),
)

SUBSCRIPTION_FILTER_MODE_CHOICES = (
    ("0", _("Disabled")),
    ("1", _("Discard List")),
    ("2", _("Keep List")),
    ("3", _("Discard First, Keep Override")),
    ("4", _("Keep First, Discard Override")),
    ("5", _("Use Global Config")),
)

WEEK_UPDATE_CHOICES = (
    (8, _("Loop Mode")),
    (7, _("Every day")),
    (1, _("Every Monday")),
    (2, _("Every Tuesday")),
    (3, _("Every Wednesday")),
    (4, _("Every Thursday")),
    (5, _("Every Friday")),
    (6, _("Every Saturday")),
    (0, _("Every Sunday")),
)

DEFAULT_STATIC_SECTIONS = (
    (
        "global_haproxy",
        OrderedDict(
            [
                ("balancing_enable", "0"),
            ]
        ),
    ),
    (
        "global_delay",
        OrderedDict(
            [
                ("start_daemon", "1"),
                ("start_delay", "60"),
            ]
        ),
    ),
    (
        "global_xray",
        OrderedDict(
            [
                ("sniffing_override_dest", "0"),
            ]
        ),
    ),
    (
        "global_other",
        OrderedDict(
            [
                ("auto_detection_time", DEFAULT_AUTO_DETECTION_TIME),
                ("show_node_info", "0"),
            ]
        ),
    ),
    (
        "global_rules",
        OrderedDict(
            [
                ("auto_update", "0"),
                ("geosite_update", "1"),
                ("geoip_update", "1"),
                ("v2ray_location_asset", "/usr/share/v2ray/"),
                (
                    "geoip_url",
                    "https://github.com/Loyalsoldier/geoip/releases/latest/download/geoip.dat",
                ),
                (
                    "geosite_url",
                    "https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geosite.dat",
                ),
            ]
        ),
    ),
    (
        "global_app",
        OrderedDict(
            [
                ("geoview_file", "/usr/bin/geoview"),
                ("xray_file", "/usr/bin/xray"),
                ("hysteria_file", "/usr/bin/hysteria"),
                ("sing_box_file", "/usr/bin/sing-box"),
            ]
        ),
    ),
    (
        "global_subscribe",
        OrderedDict(
            [
                ("filter_keyword_mode", "1"),
            ]
        ),
    ),
    ("global_singbox", OrderedDict()),
)

MANAGED_TEMPLATE_CONFIG = {
    "files": [
        {
            "path": "{{ passwall2_target_path }}",
            "mode": "0600",
            "contents": "{{ passwall2_config }}",
        }
    ]
}

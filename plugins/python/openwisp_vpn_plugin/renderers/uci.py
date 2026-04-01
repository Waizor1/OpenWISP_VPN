from collections import OrderedDict

from ..constants import (
    DEFAULT_AUTO_DETECTION_TIME,
    DEFAULT_STATIC_SECTIONS,
    DEFAULT_USER_AGENT,
    SUPPRESS_DEFAULT_STATIC_SECTION_MARKER,
)
from ..utils import split_line_values


def render_passwall2_profile(profile):
    sections = [
        _render_global_section(profile),
        _render_global_forwarding_section(profile),
        _render_global_other_section(profile),
    ]
    raw_section_types = {
        section.get("type")
        for section in (profile.raw_sections or [])
        if isinstance(section, dict) and section.get("type")
    }
    if profile.raw_sections:
        sections.extend(
            _render_raw_section(section) for section in profile.raw_sections
        )
    sections.extend(
        _render_named_section(section_type, None, options)
        for section_type, options in DEFAULT_STATIC_SECTIONS
        if section_type != "global_other" and section_type not in raw_section_types
    )
    sections.extend(
        _render_subscription(subscription)
        for subscription in profile.get_subscriptions_for_render()
    )
    sections.extend(
        _render_socks_service(service)
        for service in profile.get_socks_services_for_render()
    )
    sections.extend(_render_node(node) for node in profile.get_nodes_for_render())
    rendered_sections = [section for section in sections if section]
    return "\n\n".join(rendered_sections).strip() + "\n"


def _render_global_section(profile):
    options = OrderedDict(
        [
            ("enabled", profile.enabled),
            ("node_socks_port", 1070),
            ("localhost_proxy", profile.localhost_proxy),
            ("client_proxy", profile.client_proxy),
            ("socks_enabled", profile.socks_enabled),
            ("acl_enable", profile.acl_enable),
            (
                "node",
                profile.main_node.uci_section_name if profile.main_node_id else "",
            ),
            ("direct_dns_protocol", profile.direct_dns_protocol),
            ("direct_dns_query_strategy", profile.direct_dns_query_strategy),
            ("remote_dns_protocol", profile.remote_dns_protocol),
            ("remote_dns", profile.remote_dns),
            ("remote_dns_query_strategy", profile.remote_dns_query_strategy),
            ("dns_hosts", profile.dns_hosts),
            ("log_node", True),
            ("loglevel", profile.loglevel),
        ]
    )
    return _render_named_section("global", None, options)


def _render_global_forwarding_section(profile):
    options = OrderedDict(
        [
            ("tcp_no_redir_ports", "disable"),
            ("udp_no_redir_ports", "disable"),
            ("tcp_redir_ports", "1:65535"),
            ("udp_redir_ports", "1:65535"),
            ("accept_icmp", profile.accept_icmp),
            ("prefer_nft", True),
            ("tcp_proxy_way", "redirect"),
            ("ipv6_tproxy", False),
        ]
    )
    return _render_named_section("global_forwarding", None, options)


def _render_global_other_section(profile):
    options = OrderedDict(
        [
            (
                "auto_detection_time",
                profile.auto_detection_time or DEFAULT_AUTO_DETECTION_TIME,
            ),
            ("show_node_info", profile.show_node_info),
            ("packet_steering", profile.packet_steering),
        ]
    )
    return _render_named_section("global_other", None, options)


def _render_subscription(subscription):
    filter_keep_list = split_line_values(subscription.filter_keep_list)
    filter_discard_list = split_line_values(subscription.filter_discard_list)
    options = OrderedDict(
        [
            ("remark", subscription.name),
            ("url", subscription.url),
            ("allowInsecure", subscription.allow_insecure),
            ("filter_keyword_mode", subscription.filter_mode),
            ("filter_discard_list", filter_discard_list),
            ("filter_keep_list", filter_keep_list),
            ("boot_update", False),
            ("auto_update", subscription.auto_update),
            ("week_update", subscription.week_update),
            ("time_update", subscription.time_update),
            ("interval_update", subscription.interval_update),
            ("access_mode", subscription.access_mode),
            ("user_agent", subscription.user_agent or DEFAULT_USER_AGENT),
        ]
    )
    return _render_named_section(
        "subscribe_list",
        subscription.uci_section_name,
        options,
        extra_options=subscription.extra_options,
    )


def _render_node(node):
    options = OrderedDict(
        [
            ("remarks", node.rendered_remarks),
            ("type", node.client_type),
            ("protocol", node.protocol),
            ("address", node.address),
            ("port", node.port),
            ("group", node.group),
        ]
    )
    return _render_named_section(
        "nodes",
        node.uci_section_name,
        options,
        extra_options=node.extra_options,
    )


def _render_socks_service(service):
    options = OrderedDict(
        [
            ("enabled", service.enabled),
            ("node", service.node.uci_section_name if service.node_id else ""),
            ("port", service.port),
        ]
    )
    return _render_named_section(
        "socks",
        service.uci_section_name,
        options,
        extra_options=service.extra_options,
    )


def _render_named_section(section_type, section_name, options, extra_options=None):
    lines = [f"config {section_type}" + (f" '{section_name}'" if section_name else "")]
    for key, value in options.items():
        lines.extend(_render_option_lines(key, value))
    for key, value in (extra_options or {}).items():
        lines.extend(_render_option_lines(key, value, preserve_empty=True))
    return "\n".join(lines)


def _render_raw_section(section):
    if section.get(SUPPRESS_DEFAULT_STATIC_SECTION_MARKER):
        return ""
    lines = [
        "config {0}{1}".format(
            section["type"],
            f" '{section['name']}'" if section.get("name") else "",
        )
    ]
    for entry in section.get("entries", []):
        value = entry.get("value")
        if value is None:
            continue
        directive = entry.get("kind", "option")
        if isinstance(value, list):
            for item in value:
                if item is None:
                    continue
                lines.append(
                    f"\t{directive} {entry['key']} '{_escape_uci_value(item)}'"
                )
            continue
        lines.append(f"\t{directive} {entry['key']} '{_escape_uci_value(value)}'")
    return "\n".join(lines)


def _render_option_lines(key, value, preserve_empty=False):
    if value is None:
        return []
    if isinstance(value, list):
        lines = []
        for item in value:
            if _should_skip_option_value(item, preserve_empty=preserve_empty):
                continue
            lines.append(f"\tlist {key} '{_escape_uci_value(item)}'")
        return lines
    if _should_skip_option_value(value, preserve_empty=preserve_empty):
        return []
    return [f"\toption {key} '{_escape_uci_value(value)}'"]


def _should_skip_option_value(value, preserve_empty=False):
    return value == "" and not preserve_empty


def _escape_uci_value(value):
    if isinstance(value, bool):
        rendered = "1" if value else "0"
    else:
        rendered = str(value)
    return rendered.replace("\\", "\\\\").replace("'", "\\'")

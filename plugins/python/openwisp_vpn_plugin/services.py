from collections import defaultdict

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from .constants import MANAGEMENT_MODE_DISABLED
from .models import (
    Passwall2ImportSnapshot,
    Passwall2Node,
    Passwall2SocksService,
    Passwall2Subscription,
)
from .parsers import parse_passwall2_uci
from .safety import (
    NOTICE_LEVEL_WARNING,
    build_import_conflict_record,
    build_safety_notice,
    evaluate_import_conflicts,
)
from .utils import (
    normalize_uci_text,
    redact_uci_text,
    validate_raw_sections,
    validate_uci_options,
)

MANAGED_SECTION_TYPES = {
    "global",
    "global_forwarding",
    "global_other",
    "nodes",
    "subscribe_list",
    "socks",
}
SUPPORTED_GLOBAL_OTHER_FIELDS = {
    "auto_detection_time": ("auto_detection_time", "str"),
    "show_node_info": ("show_node_info", "bool"),
}
PROFILE_GLOBAL_FIELDS = {
    "enabled": ("enabled", "bool"),
    "localhost_proxy": ("localhost_proxy", "bool"),
    "client_proxy": ("client_proxy", "bool"),
    "socks_enabled": ("socks_enabled", "bool"),
    "acl_enable": ("acl_enable", "bool"),
    "direct_dns_protocol": ("direct_dns_protocol", "str"),
    "direct_dns_query_strategy": ("direct_dns_query_strategy", "str"),
    "remote_dns_protocol": ("remote_dns_protocol", "str"),
    "remote_dns": ("remote_dns", "str"),
    "remote_dns_query_strategy": ("remote_dns_query_strategy", "str"),
    "dns_hosts": ("dns_hosts", "str"),
    "loglevel": ("loglevel", "str"),
}
PROFILE_FORWARDING_FIELDS = {
    "tcp_proxy_way": ("tcp_proxy_way", "str"),
    "ipv6_tproxy": ("ipv6_tproxy", "bool"),
    "prefer_nft": ("prefer_nft", "bool"),
}
NODE_FIELDS = {
    "remarks": ("remarks", "str"),
    "type": ("client_type", "str"),
    "protocol": ("protocol", "str"),
    "address": ("address", "str"),
    "port": ("port", "int"),
    "group": ("group", "str"),
}
SUBSCRIPTION_FIELDS = {
    "remark": ("name", "str"),
    "url": ("url", "str"),
    "allowInsecure": ("allow_insecure", "bool"),
    "access_mode": ("access_mode", "str"),
    "user_agent": ("user_agent", "str"),
    "auto_update": ("auto_update", "bool"),
    "week_update": ("week_update", "int"),
    "time_update": ("time_update", "int"),
    "interval_update": ("interval_update", "int"),
    "filter_keyword_mode": ("filter_mode", "str"),
}
SOCKS_FIELDS = {
    "enabled": ("enabled", "bool"),
    "port": ("port", "int"),
}


def import_passwall2_uci(
    profile,
    uci_text,
    *,
    imported_by=None,
    source="manual_admin_import",
):
    normalized_uci = normalize_uci_text(uci_text)
    sections = parse_passwall2_uci(uci_text)
    grouped = defaultdict(list)
    for section in sections:
        grouped[section["type"]].append(section)
    import_safety = evaluate_import_conflicts(grouped)
    redaction = redact_uci_text(normalized_uci)
    warnings = list(import_safety["warnings"])
    operator_actions = list(import_safety["operator_actions"])
    if redaction["contains_secrets"]:
        warnings.append(
            build_safety_notice(
                level=NOTICE_LEVEL_WARNING,
                code="sensitive-import-redacted",
                message=_(
                    "Sensitive imported values were detected. Review surfaces use redacted content and the raw snapshot remains restricted to append-only history."
                ),
            )
        )
    global_section = import_safety["selected_sections"]["global"]
    forwarding_section = import_safety["selected_sections"]["global_forwarding"]
    global_other_section = import_safety["selected_sections"]["global_other"]
    nodes = grouped.get("nodes", [])
    subscriptions = grouped.get("subscribe_list", [])
    socks_services = grouped.get("socks", [])
    raw_sections = _build_raw_sections(
        sections,
        preserved_managed_sections=import_safety["preserved_managed_sections"],
        selected_global_other_section=global_other_section,
    )

    profile_updates, selected_main_node = _extract_profile_updates(
        global_section,
        forwarding_section,
        global_other_section,
    )
    imported_nodes = [
        _build_node_payload(section, index) for index, section in enumerate(nodes)
    ]
    imported_subscriptions = [
        _build_subscription_payload(section, index)
        for index, section in enumerate(subscriptions)
    ]
    imported_socks_services = [
        _build_socks_payload(section, index)
        for index, section in enumerate(socks_services)
    ]
    validate_raw_sections(raw_sections, "raw_sections")

    with transaction.atomic():
        node_reconcile = _reconcile_nodes(profile, imported_nodes)
        subscription_reconcile = _reconcile_subscriptions(
            profile, imported_subscriptions
        )
        socks_reconcile = _reconcile_socks_services(
            profile,
            imported_socks_services,
            nodes_by_uci_name=node_reconcile["objects_by_uci_name"],
        )
        for field, value in profile_updates.items():
            setattr(profile, field, value)
        profile.raw_sections = raw_sections
        profile.last_imported_uci = ""
        profile.management_mode = MANAGEMENT_MODE_DISABLED
        profile.main_node = node_reconcile["objects_by_uci_name"].get(
            selected_main_node
        )
        profile.full_clean()
        profile.save()
        reconcile_summary = _build_import_reconcile_summary(
            nodes=node_reconcile["actions"],
            subscriptions=subscription_reconcile["actions"],
            socks_services=socks_reconcile["actions"],
            profile_updates=sorted(profile_updates.keys()),
            selected_main_node=selected_main_node,
        )
        unresolved_conflicts = _build_unresolved_import_conflicts(
            import_safety=import_safety,
            reconcile_summary=reconcile_summary,
            selected_main_node=selected_main_node,
            selected_main_node_object=profile.main_node,
        )
        warnings.extend(_build_reconcile_notices(reconcile_summary))
        warnings.extend(
            _build_selection_ambiguity_notices(
                selected_main_node=selected_main_node,
                selected_main_node_object=profile.main_node,
            )
        )
        snapshot = Passwall2ImportSnapshot.objects.create(
            profile=profile,
            source=source,
            imported_by=imported_by,
            raw_uci=normalized_uci,
            redacted_uci=redaction["text"],
            contains_sensitive_values=redaction["contains_secrets"],
            secret_markers=redaction["secret_markers"],
            reconcile_summary=reconcile_summary,
            notices=warnings + operator_actions,
            has_unresolved_conflicts=bool(unresolved_conflicts),
            unresolved_conflicts=unresolved_conflicts,
            conflict_resolution_state=(
                Passwall2ImportSnapshot.CONFLICT_STATE_UNACKNOWLEDGED
                if unresolved_conflicts
                else Passwall2ImportSnapshot.CONFLICT_STATE_CLEAN
            ),
        )
    return {
        "warnings": warnings,
        "operator_actions": operator_actions,
        "reconcile_summary": reconcile_summary,
        "snapshot": snapshot,
    }


def _extract_profile_updates(
    global_section, forwarding_section, global_other_section=None
):
    updates = {}
    selected_main_node = ""
    if global_section is not None:
        options = _section_entries_to_mapping(global_section["entries"])
        for option_name, (field_name, caster) in PROFILE_GLOBAL_FIELDS.items():
            if option_name in options:
                updates[field_name] = _cast_import_value(options[option_name], caster)
        selected_main_node = options.get("node", "")
    if forwarding_section is not None:
        options = _section_entries_to_mapping(forwarding_section["entries"])
        for option_name, (field_name, caster) in PROFILE_FORWARDING_FIELDS.items():
            if option_name in options:
                updates[field_name] = _cast_import_value(options[option_name], caster)
    if global_other_section is not None:
        options = _section_entries_to_mapping(global_other_section["entries"])
        for option_name, (field_name, caster) in SUPPORTED_GLOBAL_OTHER_FIELDS.items():
            if option_name in options:
                updates[field_name] = _cast_import_value(options[option_name], caster)
    return updates, selected_main_node


def _build_node_payload(section, index):
    values = _section_entries_to_mapping(section["entries"])
    payload = {
        "name": values.get("remarks")
        or section["name"]
        or f"Imported node {index + 1}",
        "remarks": values.get("remarks", ""),
        "client_type": values.get("type", ""),
        "protocol": values.get("protocol", ""),
        "address": values.get("address", ""),
        "port": _cast_import_value(values.get("port", 0), "int") or 1,
        "group": values.get("group", ""),
        "sort_order": index,
        "enabled": True,
        "uci_name": section.get("name", ""),
        "extra_options": _extract_extra_options(values, NODE_FIELDS),
    }
    return payload


def _build_subscription_payload(section, index):
    values = _section_entries_to_mapping(section["entries"])
    payload = {
        "name": values.get("remark")
        or section["name"]
        or f"Imported subscription {index + 1}",
        "url": values.get("url", ""),
        "allow_insecure": _cast_import_value(values.get("allowInsecure", "0"), "bool"),
        "access_mode": values.get("access_mode", ""),
        "user_agent": values.get("user_agent", ""),
        "auto_update": _cast_import_value(values.get("auto_update", "0"), "bool"),
        "week_update": _cast_import_value(values.get("week_update", 7), "int"),
        "time_update": _cast_import_value(values.get("time_update", 0), "int"),
        "interval_update": _cast_import_value(values.get("interval_update", 2), "int"),
        "filter_mode": values.get("filter_keyword_mode", "5"),
        "filter_keep_list": _list_to_text(values.get("filter_keep_list", [])),
        "filter_discard_list": _list_to_text(values.get("filter_discard_list", [])),
        "sort_order": index,
        "enabled": True,
        "uci_name": section.get("name", ""),
        "extra_options": _extract_extra_options(values, SUBSCRIPTION_FIELDS),
    }
    return payload


def _build_raw_sections(
    sections,
    preserved_managed_sections=None,
    selected_global_other_section=None,
):
    preserved_ids = {id(section) for section in (preserved_managed_sections or [])}
    selected_global_other_id = id(selected_global_other_section)
    raw_sections = []
    for section in sections:
        if section["type"] == "global_other":
            if id(section) == selected_global_other_id:
                filtered_section = _filter_supported_global_other_entries(section)
                if filtered_section is not None:
                    raw_sections.append(filtered_section)
            else:
                raw_sections.append(section)
            continue
        if (
            section["type"] in MANAGED_SECTION_TYPES
            and id(section) not in preserved_ids
        ):
            continue
        raw_sections.append(section)
    return raw_sections


def _filter_supported_global_other_entries(section):
    filtered_entries = [
        entry
        for entry in section.get("entries", [])
        if entry.get("key") not in SUPPORTED_GLOBAL_OTHER_FIELDS
    ]
    if not filtered_entries:
        return None
    return {
        **section,
        "entries": filtered_entries,
    }


def _build_socks_payload(section, index):
    values = _section_entries_to_mapping(section["entries"])
    payload = {
        "name": section.get("name", "") or f"Imported socks {index + 1}",
        "enabled": _cast_import_value(values.get("enabled", "1"), "bool"),
        "port": _cast_import_value(values.get("port", 0), "int") or None,
        "sort_order": index,
        "uci_name": section.get("name", ""),
        "node_uci_name": values.get("node", ""),
        "extra_options": _extract_extra_options(
            values, SOCKS_FIELDS | {"node": ("node", "str")}
        ),
    }
    return payload


def _reconcile_nodes(profile, imported_nodes):
    return _reconcile_model_by_uci_name(
        profile=profile,
        model=Passwall2Node,
        imported_payloads=imported_nodes,
        entity_label="nodes",
    )


def _reconcile_subscriptions(profile, imported_subscriptions):
    return _reconcile_model_by_uci_name(
        profile=profile,
        model=Passwall2Subscription,
        imported_payloads=imported_subscriptions,
        entity_label="subscriptions",
    )


def _reconcile_socks_services(profile, imported_socks_services, *, nodes_by_uci_name):
    prepared_payloads = []
    for payload in imported_socks_services:
        payload = dict(payload)
        payload["node"] = nodes_by_uci_name.get(payload.pop("node_uci_name", ""))
        prepared_payloads.append(payload)
    return _reconcile_model_by_uci_name(
        profile=profile,
        model=Passwall2SocksService,
        imported_payloads=prepared_payloads,
        entity_label="socks_services",
    )


def _reconcile_model_by_uci_name(
    *,
    profile,
    model,
    imported_payloads,
    entity_label,
):
    _ensure_unique_import_identities(imported_payloads, entity_label)
    existing_objects = list(model.objects.filter(profile=profile).order_by("pk"))
    existing_by_uci_name = {
        obj.uci_name: obj for obj in existing_objects if getattr(obj, "uci_name", "")
    }
    matched_ids = set()
    actions = []
    reconciled_objects_by_uci_name = {}
    for payload in imported_payloads:
        identity = payload.get("uci_name", "")
        existing = existing_by_uci_name.get(identity) if identity else None
        if existing is None:
            instance = model(profile=profile, **payload)
            action = "created"
        else:
            action = (
                "updated"
                if _payload_changes_instance(existing, payload)
                else "unchanged"
            )
            _apply_import_payload(existing, payload)
            instance = existing
        instance.full_clean()
        instance.save()
        matched_ids.add(instance.pk)
        if identity:
            reconciled_objects_by_uci_name[identity] = instance
        actions.append(_build_reconcile_action(instance, action))
    for existing in existing_objects:
        if existing.pk in matched_ids:
            continue
        actions.append(_build_reconcile_action(existing, "preserved"))
    return {
        "actions": actions,
        "objects_by_uci_name": reconciled_objects_by_uci_name,
    }


def _ensure_unique_import_identities(imported_payloads, entity_label):
    seen = set()
    for payload in imported_payloads:
        identity = payload.get("uci_name", "")
        if not identity:
            continue
        if identity in seen:
            raise ValidationError(
                _(
                    'Duplicate imported %(entity)s section name "%(name)s" prevents safe reconcile.'
                )
                % {"entity": entity_label, "name": identity}
            )
        seen.add(identity)


def _apply_import_payload(instance, payload):
    for field, value in payload.items():
        setattr(instance, field, value)


def _payload_changes_instance(instance, payload):
    for field, value in payload.items():
        if getattr(instance, field) != value:
            return True
    return False


def _build_reconcile_action(instance, action):
    return {
        "action": action,
        "model": instance._meta.model_name,
        "uci_name": getattr(instance, "uci_name", "")
        or getattr(instance, "uci_section_name", ""),
        "label": _get_reconcile_label(instance),
    }


def _build_import_reconcile_summary(**sections):
    summary = {}
    for section_name, actions in sections.items():
        if section_name in {"profile_updates", "selected_main_node"}:
            summary[section_name] = actions
            continue
        summary[section_name] = _summarize_reconcile_actions(actions)
    return summary


def _summarize_reconcile_actions(actions):
    summary = {
        "counts": {
            "created": 0,
            "updated": 0,
            "unchanged": 0,
            "preserved": 0,
        },
        "items": {
            "created": [],
            "updated": [],
            "unchanged": [],
            "preserved": [],
        },
    }
    for action in actions:
        summary["counts"][action["action"]] += 1
        summary["items"][action["action"]].append(
            {
                "uci_name": action["uci_name"],
                "label": action["label"],
            }
        )
    return summary


def _build_reconcile_notices(reconcile_summary):
    notices = []
    for section_name in ("nodes", "subscriptions", "socks_services"):
        preserved_count = reconcile_summary[section_name]["counts"]["preserved"]
        if not preserved_count:
            continue
        notices.append(
            build_safety_notice(
                level=NOTICE_LEVEL_WARNING,
                code=f"preserved-existing-{section_name}",
                message=_(
                    "Imported config did not include %(count)s existing managed %(section)s. They were preserved in the draft and require operator review before staged or live management."
                )
                % {"count": preserved_count, "section": section_name.replace("_", " ")},
            )
        )
    return notices


def _build_selection_ambiguity_notices(
    *, selected_main_node, selected_main_node_object
):
    if not selected_main_node or selected_main_node_object is not None:
        return []
    return [
        build_safety_notice(
            level=NOTICE_LEVEL_WARNING,
            code="selected-main-node-not-imported",
            message=_(
                'Imported global section selected node "%(node)s", but that node was not reconciled into the managed draft. The latest snapshot records this for explicit admin review.'
            )
            % {"node": selected_main_node},
        )
    ]


def _build_unresolved_import_conflicts(
    *,
    import_safety,
    reconcile_summary,
    selected_main_node,
    selected_main_node_object,
):
    conflicts = list(import_safety.get("unresolved_conflicts", []))
    for section_name in ("nodes", "subscriptions", "socks_services"):
        preserved_items = reconcile_summary[section_name]["items"]["preserved"]
        if not preserved_items:
            continue
        conflicts.append(
            build_import_conflict_record(
                code=f"preserved-existing-{section_name}",
                kind="preserved-existing-managed-sections",
                section_type=section_name,
                count=len(preserved_items),
                items=preserved_items,
                message=_(
                    "Imported config did not include %(count)s existing managed %(section)s. They were preserved in the draft and require operator review before staged or live management."
                )
                % {
                    "count": len(preserved_items),
                    "section": section_name.replace("_", " "),
                },
            )
        )
    if selected_main_node and selected_main_node_object is None:
        conflicts.append(
            build_import_conflict_record(
                code="selected-main-node-not-imported",
                kind="selected-main-node-missing",
                section_type="global",
                count=1,
                items=[{"uci_name": selected_main_node, "label": selected_main_node}],
                message=_(
                    'Imported global section selected node "%(node)s", but that node was not reconciled into the managed draft.'
                )
                % {"node": selected_main_node},
            )
        )
    return conflicts


def _get_reconcile_label(instance):
    return (
        getattr(instance, "display_name", None)
        or getattr(instance, "name", None)
        or getattr(instance, "remarks", None)
        or getattr(instance, "uci_name", "")
        or str(instance.pk)
    )


def _extract_extra_options(values, managed_fields):
    managed_option_names = set(managed_fields.keys())
    extra_options = {}
    for key, value in values.items():
        if key in managed_option_names:
            continue
        extra_options[key] = value
    validate_uci_options(extra_options, "extra_options")
    return extra_options


def _section_entries_to_mapping(entries):
    data = {}
    for entry in entries:
        key = entry["key"]
        value = entry.get("value", "")
        if entry["kind"] == "list":
            data.setdefault(key, [])
            data[key].append(value)
            continue
        data[key] = value
    return data


def _cast_import_value(value, caster):
    if caster == "bool":
        if isinstance(value, list):
            value = value[-1] if value else "0"
        return str(value).strip() in {"1", "true", "yes", "on"}
    if caster == "int":
        if isinstance(value, list):
            value = value[-1] if value else 0
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            raise ValidationError(
                f'Invalid integer value "{value}" in imported config.'
            )
    if isinstance(value, list):
        return "\n".join(str(item) for item in value)
    return str(value)


def _list_to_text(value):
    if isinstance(value, list):
        return "\n".join(value)
    return str(value or "")

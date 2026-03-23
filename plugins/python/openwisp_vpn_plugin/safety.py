from django.utils.translation import gettext_lazy as _

from .constants import (
    MANAGEMENT_MODE_DISABLED,
    MANAGEMENT_MODE_LIVE,
    MANAGEMENT_MODE_STAGED,
)

MANAGED_SINGLETON_SECTION_TYPES = {"global", "global_forwarding"}
IMPORT_SINGLETON_SECTION_TYPES = MANAGED_SINGLETON_SECTION_TYPES | {"global_other"}

NOTICE_LEVEL_BLOCKED = "blocked"
NOTICE_LEVEL_WARNING = "warning"
NOTICE_LEVEL_OPERATOR_ACTION = "operator-action-required"

DUPLICATE_MANAGED_SINGLETON_MESSAGE = _(
    "Resolve duplicate imported global/global_forwarding/global_other sections "
    "before enabling staged or live management."
)
LIVE_REQUIRES_STAGED_MESSAGE = _(
    "Switch the profile to staged mode first and review the rendered "
    "draft before enabling live management."
)
LIVE_CONFIRMATION_REQUIRED_MESSAGE = _(
    "Confirm the live takeover before replacing /etc/config/passwall2 from OpenWISP."
)
IMPORT_REVIEW_REQUIRED_MESSAGE = _(
    "Review the imported-vs-rendered diff and rendered draft before enabling staged or live management."
)
UNRESOLVED_IMPORT_CONFLICTS_MESSAGE = _(
    "Acknowledge or replace the latest unacknowledged import conflicts before enabling staged or live management."
)
MAIN_NODE_DIFFERENT_PROFILE_MESSAGE = _("Select a node from the same profile.")
MAIN_NODE_REQUIRED_MESSAGE = _("Choose a primary node before enabling Passwall2.")
MAIN_NODE_DISABLED_MESSAGE = _("The selected node is disabled and cannot be used.")


def has_duplicate_managed_singletons(raw_sections):
    return any(
        isinstance(section, dict)
        and section.get("type") in MANAGED_SINGLETON_SECTION_TYPES
        for section in (raw_sections or [])
    )


def build_safety_notice(*, level, code, message, field=None):
    notice = {
        "level": level,
        "code": code,
        "message": message,
    }
    if field is not None:
        notice["field"] = field
    return notice


def build_import_conflict_record(
    *,
    code,
    kind,
    message,
    section_type=None,
    count=0,
    items=None,
):
    record = {
        "code": code,
        "kind": kind,
        "message": message,
        "count": count,
        "items": list(items or []),
    }
    if section_type is not None:
        record["section_type"] = section_type
    return record


def has_unresolved_import_conflicts(conflicts):
    return bool(conflicts)


def evaluate_management_mode_transition(
    *,
    requested_management_mode,
    raw_sections=None,
    original_management_mode=None,
    has_unresolved_import_conflicts=False,
):
    blocked_errors = []
    operator_actions = []
    if (
        requested_management_mode
        in {
            MANAGEMENT_MODE_STAGED,
            MANAGEMENT_MODE_LIVE,
        }
        and has_unresolved_import_conflicts
    ):
        blocked_errors.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="unresolved-import-conflicts",
                field="management_mode",
                message=UNRESOLVED_IMPORT_CONFLICTS_MESSAGE,
            )
        )
    elif requested_management_mode in {
        MANAGEMENT_MODE_STAGED,
        MANAGEMENT_MODE_LIVE,
    } and has_duplicate_managed_singletons(raw_sections):
        blocked_errors.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="duplicate-managed-singletons",
                field="management_mode",
                message=DUPLICATE_MANAGED_SINGLETON_MESSAGE,
            )
        )
    if (
        requested_management_mode == MANAGEMENT_MODE_LIVE
        and original_management_mode
        not in {MANAGEMENT_MODE_STAGED, MANAGEMENT_MODE_LIVE}
    ):
        blocked_errors.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="live-requires-staged",
                field="management_mode",
                message=LIVE_REQUIRES_STAGED_MESSAGE,
            )
        )
    if (
        requested_management_mode == MANAGEMENT_MODE_LIVE
        and original_management_mode == MANAGEMENT_MODE_STAGED
    ):
        operator_actions.append(
            build_safety_notice(
                level=NOTICE_LEVEL_OPERATOR_ACTION,
                code="confirm-live-takeover",
                field="confirm_live_takeover",
                message=LIVE_CONFIRMATION_REQUIRED_MESSAGE,
            )
        )
    return {
        "blocked_errors": blocked_errors,
        "operator_actions": operator_actions,
        "requires_live_confirmation": bool(operator_actions),
        "live_confirmation_message": LIVE_CONFIRMATION_REQUIRED_MESSAGE,
    }


def evaluate_profile_publication_requirements(
    *,
    profile_is_enabled,
    has_main_node,
    main_node_belongs_to_profile=True,
    main_node_is_enabled=True,
):
    blocked_errors = []
    if has_main_node and not main_node_belongs_to_profile:
        blocked_errors.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="main-node-different-profile",
                field="main_node",
                message=MAIN_NODE_DIFFERENT_PROFILE_MESSAGE,
            )
        )
    if profile_is_enabled and not has_main_node:
        blocked_errors.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="main-node-required",
                field="main_node",
                message=MAIN_NODE_REQUIRED_MESSAGE,
            )
        )
    if has_main_node and not main_node_is_enabled:
        blocked_errors.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="main-node-disabled",
                field="main_node",
                message=MAIN_NODE_DISABLED_MESSAGE,
            )
        )
    return {"blocked_errors": blocked_errors}


def evaluate_import_conflicts(grouped_sections):
    warnings = []
    selected_sections = {}
    preserved_managed_sections = []
    unresolved_conflicts = []
    for section_type in IMPORT_SINGLETON_SECTION_TYPES:
        selected_section, extra_sections = _select_primary_import_section(
            grouped_sections,
            section_type,
        )
        selected_sections[section_type] = selected_section
        preserved_managed_sections.extend(extra_sections)
        if extra_sections:
            unresolved_conflicts.append(
                build_import_conflict_record(
                    code=f"duplicate-imported-{section_type}",
                    kind="duplicate-managed-singleton",
                    section_type=section_type,
                    count=len(extra_sections),
                    message=(
                        f'Multiple "{section_type}" sections were found during import. '
                        "The first one was mapped to managed fields and the extra "
                        "sections were preserved as raw UCI."
                    ),
                )
            )
            warnings.append(
                build_safety_notice(
                    level=NOTICE_LEVEL_WARNING,
                    code=f"duplicate-imported-{section_type}",
                    message=(
                        f'Multiple "{section_type}" sections were found during import. '
                        "The first one was mapped to managed fields and the extra "
                        "sections were preserved as raw UCI."
                    ),
                )
            )
    return {
        "selected_sections": selected_sections,
        "preserved_managed_sections": preserved_managed_sections,
        "unresolved_conflicts": unresolved_conflicts,
        "warnings": warnings,
        "operator_actions": [
            build_safety_notice(
                level=NOTICE_LEVEL_OPERATOR_ACTION,
                code="review-imported-diff",
                message=IMPORT_REVIEW_REQUIRED_MESSAGE,
            )
        ],
    }


def should_clear_deactivation_lock(
    *,
    previous_management_mode,
    current_management_mode,
):
    return (
        previous_management_mode == MANAGEMENT_MODE_DISABLED
        and current_management_mode in {MANAGEMENT_MODE_STAGED, MANAGEMENT_MODE_LIVE}
    )


def should_lock_passwall2_sync(*, profile_is_management_enabled, has_template):
    return profile_is_management_enabled or has_template


def evaluate_template_binding(
    *,
    has_profile,
    profile_is_management_enabled,
    device_is_deactivated,
    config_is_deactivating,
    has_deactivation_lock,
    has_template,
    config_has_data,
    config_status,
):
    reason = _get_template_binding_reason(
        has_profile=has_profile,
        profile_is_management_enabled=profile_is_management_enabled,
        device_is_deactivated=device_is_deactivated,
        config_is_deactivating=config_is_deactivating,
        has_deactivation_lock=has_deactivation_lock,
    )
    should_attach = reason == "management-enabled"
    if should_attach and not has_template:
        template_action = "attached"
    elif not should_attach and has_template:
        template_action = "detached"
    else:
        template_action = "unchanged"
    will_have_template = should_attach or (
        has_template and template_action != "detached"
    )
    return {
        "reason": reason,
        "should_attach": should_attach,
        "template_action": template_action,
        "should_set_config_deactivated": (
            device_is_deactivated
            and not will_have_template
            and not config_has_data
            and config_status in {"modified", "deactivating"}
        ),
    }


def evaluate_config_refresh(
    *,
    has_profile,
    profile_is_management_enabled,
    device_is_deactivated,
    config_is_deactivating,
    has_deactivation_lock,
    require_managed_profile=True,
):
    if device_is_deactivated:
        return {"allowed": False, "reason": "device-deactivated"}
    if config_is_deactivating:
        return {"allowed": False, "reason": "config-deactivating"}
    if has_deactivation_lock:
        return {"allowed": False, "reason": "deactivation-lock"}
    if require_managed_profile and not has_profile:
        return {"allowed": False, "reason": "no-profile"}
    if require_managed_profile and not profile_is_management_enabled:
        return {"allowed": False, "reason": "management-disabled"}
    return {"allowed": True, "reason": "ok"}


def _get_template_binding_reason(
    *,
    has_profile,
    profile_is_management_enabled,
    device_is_deactivated,
    config_is_deactivating,
    has_deactivation_lock,
):
    if device_is_deactivated:
        return "device-deactivated"
    if config_is_deactivating:
        return "config-deactivating"
    if has_deactivation_lock:
        return "deactivation-lock"
    if not has_profile:
        return "no-profile"
    if not profile_is_management_enabled:
        return "management-disabled"
    return "management-enabled"


def _select_primary_import_section(grouped_sections, section_type):
    sections = grouped_sections.get(section_type, [])
    if not sections:
        return None, []
    return sections[0], sections[1:]

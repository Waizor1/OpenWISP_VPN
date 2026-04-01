from django.utils.translation import gettext_lazy as _

from .constants import (
    MANAGEMENT_MODE_DISABLED,
    MANAGEMENT_MODE_LIVE,
    MANAGEMENT_MODE_STAGED,
)
from .utils import make_json_safe

MANAGED_SINGLETON_SECTION_TYPES = {"global", "global_forwarding", "global_other"}
IMPORT_SINGLETON_SECTION_TYPES = MANAGED_SINGLETON_SECTION_TYPES
MANAGED_SINGLETON_FALLBACK_MARKER = "managed_singleton_fallback"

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
SENSITIVE_IMPORT_SNAPSHOT_MESSAGE = _(
    "The latest import snapshot contains sensitive imported values and is not "
    "eligible for future shared-baseline reuse."
)
UNRESOLVED_BASELINE_IMPORT_CONFLICTS_MESSAGE = _(
    "The latest import snapshot still has unresolved conflicts and is not "
    "eligible for future shared-baseline reuse."
)
DEVICE_LOCAL_RAW_CONTENT_MESSAGE = _(
    "Device-local preserved raw content exists and keeps this profile out of any "
    "future shared-baseline input set."
)
SHARED_BASELINE_AMBIGUITY_MESSAGE = _(
    "Duplicate singleton or raw-vs-managed ambiguity is still present, so this "
    "profile must fail closed for future shared-baseline reuse."
)
LEGACY_IMPORT_REVIEW_FALLBACK_WITHOUT_SNAPSHOT_MESSAGE = _(
    "Legacy imported review fallback exists without append-only snapshot evidence, "
    "so this profile must fail closed for future shared-baseline reuse."
)
BASELINE_SCOPE_MISCONFIGURED_MESSAGE = _(
    "The baseline revision scope is incomplete or invalid, so explicit-list "
    "materialization must fail closed."
)
BASELINE_TARGET_OUT_OF_SCOPE_MESSAGE = _(
    "This target device is outside the baseline revision scope and must remain unchanged."
)
BASELINE_TARGET_OUT_OF_ALLOWED_DEVICE_GROUP_MESSAGE = _(
    "This target device is outside the baseline revision device-group allow-list and must remain unchanged."
)


def has_duplicate_managed_singletons(raw_sections):
    return any(
        isinstance(section, dict)
        and section.get("type") in MANAGED_SINGLETON_SECTION_TYPES
        and not section.get(MANAGED_SINGLETON_FALLBACK_MARKER)
        for section in (raw_sections or [])
    )


def build_safety_notice(*, level, code, message, field=None, details=None):
    notice = {
        "level": level,
        "code": str(code),
        "message": make_json_safe(message),
    }
    if field is not None:
        notice["field"] = make_json_safe(field)
    if details is not None:
        notice["details"] = make_json_safe(details)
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
        "code": str(code),
        "kind": str(kind),
        "message": make_json_safe(message),
        "count": count,
        "items": make_json_safe(list(items or [])),
    }
    if section_type is not None:
        record["section_type"] = str(section_type)
    return record


def has_unresolved_import_conflicts(conflicts):
    return bool(conflicts)


def evaluate_management_mode_transition(
    *,
    requested_management_mode,
    raw_sections=None,
    original_management_mode=None,
    has_unresolved_import_conflicts=False,
    allow_acknowledged_import_conflicts=False,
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
        if not allow_acknowledged_import_conflicts:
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


def evaluate_shared_baseline_eligibility(
    *,
    latest_import_snapshot_contains_sensitive_values,
    latest_import_snapshot_has_unresolved_conflicts,
    legacy_import_review_fallback_without_snapshot=False,
    raw_sections=None,
    latest_import_unresolved_conflicts=None,
):
    blocked_reasons = []
    if legacy_import_review_fallback_without_snapshot:
        blocked_reasons.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="legacy-import-review-fallback-without-snapshot",
                message=LEGACY_IMPORT_REVIEW_FALLBACK_WITHOUT_SNAPSHOT_MESSAGE,
                details={"source": "legacy-last-imported-uci-fallback"},
            )
        )
    if latest_import_snapshot_contains_sensitive_values:
        blocked_reasons.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="sensitive-import-snapshot",
                message=SENSITIVE_IMPORT_SNAPSHOT_MESSAGE,
                details={"source": "latest-import-snapshot"},
            )
        )
    if latest_import_snapshot_has_unresolved_conflicts:
        blocked_reasons.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="unresolved-import-conflicts",
                message=UNRESOLVED_BASELINE_IMPORT_CONFLICTS_MESSAGE,
                details={
                    "source": "latest-import-snapshot",
                    "conflict_codes": _get_conflict_codes(
                        latest_import_unresolved_conflicts,
                    ),
                },
            )
        )
    if raw_sections:
        blocked_reasons.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="device-local-preserved-raw-content",
                message=DEVICE_LOCAL_RAW_CONTENT_MESSAGE,
                details={
                    "section_count": len(raw_sections),
                    "section_types": _get_raw_section_types(raw_sections),
                },
            )
        )
    ambiguity_details = _get_shared_baseline_ambiguity_details(
        raw_sections=raw_sections,
        latest_import_unresolved_conflicts=latest_import_unresolved_conflicts,
    )
    if ambiguity_details is not None:
        blocked_reasons.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="duplicate-singleton-or-raw-managed-ambiguity",
                message=SHARED_BASELINE_AMBIGUITY_MESSAGE,
                details=ambiguity_details,
            )
        )
    return {
        "is_eligible": not blocked_reasons,
        "blocked_reasons": blocked_reasons,
        "codes": [reason["code"] for reason in blocked_reasons],
    }


def evaluate_baseline_target_scope(*, baseline_revision, profile):
    blocked_reasons = []
    if baseline_revision.target_scope == baseline_revision.TARGET_SCOPE_ORGANIZATION:
        if not baseline_revision.organization_id:
            blocked_reasons.append(
                build_safety_notice(
                    level=NOTICE_LEVEL_BLOCKED,
                    code="baseline-scope-misconfigured",
                    message=BASELINE_SCOPE_MISCONFIGURED_MESSAGE,
                    details={
                        "target_scope": baseline_revision.target_scope,
                        "baseline_revision_id": baseline_revision.pk,
                    },
                )
            )
        elif profile.device.organization_id != baseline_revision.organization_id:
            blocked_reasons.append(
                build_safety_notice(
                    level=NOTICE_LEVEL_BLOCKED,
                    code="baseline-target-out-of-scope",
                    message=BASELINE_TARGET_OUT_OF_SCOPE_MESSAGE,
                    details={
                        "target_scope": baseline_revision.target_scope,
                        "baseline_organization_id": baseline_revision.organization_id,
                        "target_organization_id": profile.device.organization_id,
                    },
                )
            )
    elif baseline_revision.target_scope != baseline_revision.TARGET_SCOPE_GLOBAL:
        blocked_reasons.append(
            build_safety_notice(
                level=NOTICE_LEVEL_BLOCKED,
                code="baseline-scope-misconfigured",
                message=BASELINE_SCOPE_MISCONFIGURED_MESSAGE,
                details={
                    "target_scope": baseline_revision.target_scope,
                    "baseline_revision_id": baseline_revision.pk,
                },
            )
        )

    if baseline_revision.device_group_id:
        baseline_device_group = getattr(baseline_revision, "device_group", None)
        if (
            baseline_revision.target_scope
            == baseline_revision.TARGET_SCOPE_ORGANIZATION
            and baseline_revision.organization_id
            and baseline_device_group is not None
            and baseline_device_group.organization_id
            != baseline_revision.organization_id
        ):
            blocked_reasons.append(
                build_safety_notice(
                    level=NOTICE_LEVEL_BLOCKED,
                    code="baseline-scope-misconfigured",
                    message=BASELINE_SCOPE_MISCONFIGURED_MESSAGE,
                    details={
                        "target_scope": baseline_revision.target_scope,
                        "baseline_revision_id": baseline_revision.pk,
                        "baseline_organization_id": baseline_revision.organization_id,
                        "baseline_device_group_id": baseline_revision.device_group_id,
                        "device_group_organization_id": getattr(
                            baseline_device_group,
                            "organization_id",
                            None,
                        ),
                    },
                )
            )
        elif (
            getattr(profile.device, "group_id", None)
            != baseline_revision.device_group_id
        ):
            blocked_reasons.append(
                build_safety_notice(
                    level=NOTICE_LEVEL_BLOCKED,
                    code="baseline-target-not-in-allowed-device-group",
                    message=BASELINE_TARGET_OUT_OF_ALLOWED_DEVICE_GROUP_MESSAGE,
                    details={
                        "baseline_device_group_id": baseline_revision.device_group_id,
                        "target_device_group_id": getattr(
                            profile.device,
                            "group_id",
                            None,
                        ),
                    },
                )
            )

    return {
        "is_allowed": not blocked_reasons,
        "blocked_reasons": blocked_reasons,
        "codes": [reason["code"] for reason in blocked_reasons],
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


def _get_conflict_codes(conflicts):
    return sorted(
        {conflict.get("code") for conflict in (conflicts or []) if conflict.get("code")}
    )


def _get_raw_section_types(raw_sections):
    return sorted(
        {
            section.get("type")
            for section in (raw_sections or [])
            if isinstance(section, dict) and section.get("type")
        }
    )


def _get_shared_baseline_ambiguity_details(
    *,
    raw_sections=None,
    latest_import_unresolved_conflicts=None,
):
    managed_singleton_section_types = sorted(
        {
            section.get("type")
            for section in (raw_sections or [])
            if isinstance(section, dict)
            and section.get("type") in IMPORT_SINGLETON_SECTION_TYPES
        }
    )
    duplicate_singleton_section_types = sorted(
        {
            conflict.get("section_type")
            for conflict in (latest_import_unresolved_conflicts or [])
            if conflict.get("kind") == "duplicate-managed-singleton"
            and conflict.get("section_type")
        }
    )
    if not managed_singleton_section_types and not duplicate_singleton_section_types:
        return None
    return {
        "managed_singleton_section_types": managed_singleton_section_types,
        "duplicate_singleton_section_types": duplicate_singleton_section_types,
    }

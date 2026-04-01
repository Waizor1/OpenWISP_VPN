import hashlib
from collections import defaultdict
from uuid import uuid4

import swapper
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .constants import (
    DEFAULT_STATIC_SECTIONS,
    MANAGEMENT_MODE_DISABLED,
    MANAGEMENT_MODE_LIVE,
    MANAGEMENT_MODE_STAGED,
    OPENWISP_SSH_CONNECTOR,
    OPENWRT_BACKEND,
    PASSWALL2_PACKAGE_MANAGER_OPKG,
    PASSWALL2_PACKAGE_UPGRADE_TARGET_PACKAGES,
    PASSWALL2_ROUTER_CONFIG_FETCH_BEGIN_MARKER,
    PASSWALL2_ROUTER_CONFIG_FETCH_END_MARKER,
    PASSWALL2_ROUTER_CONFIG_IMPORT_SOURCE,
    PASSWALL2_TEMPLATE_PATH,
    SUPPRESS_DEFAULT_STATIC_SECTION_MARKER,
)
from .models import (
    Passwall2BaselineMaterializationAudit,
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
from .parsers import parse_passwall2_uci
from .safety import (
    LIVE_CONFIRMATION_REQUIRED_MESSAGE,
    MANAGED_SINGLETON_FALLBACK_MARKER,
    NOTICE_LEVEL_BLOCKED,
    NOTICE_LEVEL_WARNING,
    build_import_conflict_record,
    build_safety_notice,
    evaluate_baseline_target_scope,
    evaluate_config_refresh,
    evaluate_import_conflicts,
    evaluate_management_mode_transition,
    evaluate_profile_publication_requirements,
)
from .template_sync import (
    has_passwall2_deactivation_lock,
    is_config_deactivating_or_deactivated,
)
from .utils import (
    make_json_safe,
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
    "packet_steering": ("packet_steering", "bool"),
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
PROFILE_GLOBAL_FILTER_KEYS = set(PROFILE_GLOBAL_FIELDS.keys()) | {"node"}
SUPPORTED_GLOBAL_FORWARDING_FIELDS = {
    "accept_icmp": ("accept_icmp", "bool"),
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
    "filter_keep_list": ("filter_keep_list", "list"),
    "filter_discard_list": ("filter_discard_list", "list"),
}
SOCKS_FIELDS = {
    "enabled": ("enabled", "bool"),
    "port": ("port", "int"),
}
BASELINE_MATERIALIZED_FIELDS = [
    "auto_detection_time",
    "show_node_info",
    "packet_steering",
    "accept_icmp",
]
ConnectionCommand = swapper.load_model("connection", "Command")
DeviceConnection = swapper.load_model("connection", "DeviceConnection")


def create_passwall2_profile_request(
    profile,
    request_type,
    *,
    requested_by=None,
    confirm_live_takeover=False,
):
    with transaction.atomic():
        profile = _lock_profile_for_update(profile)
        _lock_profile_publish_inputs(profile)
        profile_state_snapshot = _build_profile_request_state_snapshot(profile)
        gate_outcome_snapshot = _build_profile_request_gate_outcome_snapshot(
            profile=profile,
            request_type=request_type,
        )
        gate_outcome_snapshot = _merge_request_gate_outcome_with_lifecycle(
            gate_outcome_snapshot,
            _build_apply_lifecycle_gate_outcome(
                profile,
                requested_management_mode=request_type,
            ),
        )
        gate_outcome_snapshot = _enforce_live_request_confirmation(
            gate_outcome_snapshot,
            confirm_live_takeover=confirm_live_takeover,
        )
        request_record = Passwall2ProfileRequest.objects.create(
            profile=profile,
            request_type=request_type,
            status=(
                Passwall2ProfileRequest.STATUS_BLOCKED
                if gate_outcome_snapshot["is_blocked"]
                else Passwall2ProfileRequest.STATUS_ACCEPTED
            ),
            requested_by=requested_by,
            profile_state_snapshot=profile_state_snapshot,
            gate_outcome_snapshot=gate_outcome_snapshot,
        )
    return {
        "request": request_record,
        "profile_state_snapshot": profile_state_snapshot,
        "gate_outcome_snapshot": gate_outcome_snapshot,
    }


def create_passwall2_profile_apply_job(request_record, *, created_by=None):
    request_record = _require_saved_request_record(request_record)
    _validate_apply_job_request_record(request_record)
    apply_job, created = Passwall2ProfileApplyJob.objects.get_or_create(
        request=request_record,
        defaults={
            "status": Passwall2ProfileApplyJob.STATUS_PENDING,
            "created_by": created_by,
            "status_message": _(
                "Accepted staged request is queued for device-level apply."
            ),
            "status_context": _build_apply_job_status_context(
                request_record.profile,
                request_record=request_record,
            ),
        },
    )
    return {
        "apply_job": apply_job,
        "created": created,
    }


def execute_passwall2_profile_apply_job(apply_job, *, executed_by=None):
    with transaction.atomic():
        apply_job = _lock_apply_job_for_update(apply_job)
        apply_job = Passwall2ProfileApplyJob.objects.select_related(
            "request__profile"
        ).get(pk=apply_job.pk)
        if apply_job.status not in {
            Passwall2ProfileApplyJob.STATUS_PENDING,
            Passwall2ProfileApplyJob.STATUS_BLOCKED,
        }:
            raise ValidationError(
                _("Only pending or blocked staged apply jobs can be executed.")
            )

        request_record = apply_job.request
        _validate_apply_job_request_record(request_record)

        started_at = timezone.now()
        apply_job.status = Passwall2ProfileApplyJob.STATUS_RUNNING
        apply_job.started_at = started_at
        apply_job.completed_at = None
        apply_job.executed_by = executed_by
        apply_job.status_message = _(
            "Re-checking staged publication safety before applying the request."
        )
        apply_job.status_context = _build_apply_job_status_context(
            request_record.profile,
            request_record=request_record,
        )
        apply_job.save()

        profile = request_record.profile
        profile = type(profile).objects.select_for_update().get(pk=profile.pk)
        _lock_profile_publish_inputs(profile)
        current_profile_state = _build_profile_request_state_snapshot(profile)
        if not _profile_matches_request_snapshot(
            request_record,
            current_profile_state=current_profile_state,
        ):
            return _finalize_blocked_apply_job(
                apply_job,
                profile=profile,
                gate_outcome_snapshot=_build_request_state_drift_gate_outcome(),
            )

        current_gate_outcome = _build_profile_request_gate_outcome_snapshot(
            profile=profile,
            request_type=MANAGEMENT_MODE_STAGED,
        )
        if current_gate_outcome["is_blocked"]:
            return _finalize_blocked_apply_job(
                apply_job,
                profile=profile,
                gate_outcome_snapshot=current_gate_outcome,
            )

        lifecycle_gate_outcome = _build_apply_lifecycle_gate_outcome(profile)
        if lifecycle_gate_outcome["is_blocked"]:
            return _finalize_blocked_apply_job(
                apply_job,
                profile=profile,
                gate_outcome_snapshot=current_gate_outcome,
                lifecycle_gate_outcome=lifecycle_gate_outcome,
            )

        recovery_record_payload = build_passwall2_profile_recovery_record_payload(
            profile=profile,
            request_record=request_record,
            apply_job=apply_job,
            actor=executed_by,
        )
        profile.management_mode = MANAGEMENT_MODE_STAGED
        try:
            profile.full_clean()
            profile.save()
        except ValidationError as error:
            return _finalize_blocked_apply_job(
                apply_job,
                profile=profile,
                gate_outcome_snapshot=current_gate_outcome,
                lifecycle_gate_outcome=lifecycle_gate_outcome,
                validation_error=error,
            )
        recovery_record = Passwall2ProfileRecoveryRecord(**recovery_record_payload)
        recovery_record.save()

        apply_job.status = Passwall2ProfileApplyJob.STATUS_APPLIED
        apply_job.completed_at = timezone.now()
        apply_job.status_message = _(
            "Applied through the existing device-level staged publication path."
        )
        apply_job.status_context = _build_apply_job_status_context(
            profile,
            request_record=request_record,
            gate_outcome_snapshot=current_gate_outcome,
            lifecycle_gate_outcome=lifecycle_gate_outcome,
        )
        apply_job.save()
    return {
        "apply_job": apply_job,
        "request": request_record,
        "profile": profile,
        "recovery_record": recovery_record,
    }


def create_and_execute_passwall2_profile_apply_job(
    profile,
    *,
    requested_by=None,
    created_by=None,
    executed_by=None,
):
    request_result = create_passwall2_profile_request(
        profile,
        MANAGEMENT_MODE_STAGED,
        requested_by=requested_by,
    )
    request_record = request_result["request"]
    if request_record.status != Passwall2ProfileRequest.STATUS_ACCEPTED:
        return {
            **request_result,
            "apply_job": None,
        }

    apply_job_result = create_passwall2_profile_apply_job(
        request_record,
        created_by=created_by or requested_by,
    )
    execution_result = execute_passwall2_profile_apply_job(
        apply_job_result["apply_job"],
        executed_by=executed_by or created_by or requested_by,
    )
    return {
        **request_result,
        **apply_job_result,
        **execution_result,
    }


def create_passwall2_router_config_import_operation(profile, *, requested_by=None):
    profile = _require_saved_profile_instance(profile)
    command_text = _build_passwall2_router_config_import_command(
        PASSWALL2_TEMPLATE_PATH
    )

    with transaction.atomic():
        profile = _lock_profile_for_update(profile)
        active_operation = (
            Passwall2RouterConfigImportOperation.objects.select_related("command")
            .filter(profile=profile, command__status="in-progress")
            .order_by("-created", "-pk")
            .first()
        )
        if active_operation is not None:
            raise ValidationError(
                _(
                    "A live router Passwall2 import is already in progress for this device profile."
                )
            )

        device_connection = _get_passwall2_router_ssh_device_connection(profile.device)
        command = ConnectionCommand.objects.create(
            device=profile.device,
            connection=device_connection,
            type="custom",
            input={"command": command_text},
        )
        operation = Passwall2RouterConfigImportOperation.objects.create(
            profile=profile,
            command=command,
            requested_by=requested_by,
            source_path=PASSWALL2_TEMPLATE_PATH,
            command_text=command_text,
        )
    return {
        "operation": operation,
        "command": command,
        "device_connection": device_connection,
    }


def process_passwall2_router_config_import_operation(operation):
    with transaction.atomic():
        operation = _lock_router_config_import_operation(operation)
        if operation.status != Passwall2RouterConfigImportOperation.STATUS_PENDING:
            return {
                "operation": operation,
                "processed": False,
                "snapshot": operation.import_snapshot,
            }
        if operation.command_status == "in-progress":
            return {
                "operation": operation,
                "processed": False,
                "snapshot": None,
            }
        if operation.command_status != "success":
            operation.status = Passwall2RouterConfigImportOperation.STATUS_FAILED
            operation.status_message = _(
                "Router config fetch command failed. Review the linked command output for details."
            )
            operation.processed_at = timezone.now()
            operation.save(
                update_fields=(
                    "status",
                    "status_message",
                    "processed_at",
                )
            )
            return {
                "operation": operation,
                "processed": True,
                "snapshot": None,
            }

        try:
            uci_text = _extract_passwall2_router_config_from_command_output(
                operation.command_output
            )
            import_result = import_passwall2_uci(
                operation.profile,
                uci_text,
                imported_by=operation.requested_by,
                source=PASSWALL2_ROUTER_CONFIG_IMPORT_SOURCE,
                preserve_default_static_absence=True,
            )
        except ValidationError as error:
            operation.status = Passwall2RouterConfigImportOperation.STATUS_FAILED
            operation.status_message = _format_validation_error_messages(error)
            operation.processed_at = timezone.now()
            operation.save(
                update_fields=(
                    "status",
                    "status_message",
                    "processed_at",
                )
            )
            return {
                "operation": operation,
                "processed": True,
                "snapshot": None,
            }

        operation.status = Passwall2RouterConfigImportOperation.STATUS_IMPORTED
        operation.status_message = _(
            "Fetched the live router Passwall2 config and imported it into draft mode."
        )
        operation.import_snapshot = import_result["snapshot"]
        operation.warnings = import_result["warnings"]
        operation.operator_actions = import_result["operator_actions"]
        operation.processed_at = timezone.now()
        operation.save(
            update_fields=(
                "status",
                "status_message",
                "import_snapshot",
                "warnings",
                "operator_actions",
                "processed_at",
            )
        )
        return {
            "operation": operation,
            "processed": True,
            "snapshot": operation.import_snapshot,
            "warnings": list(operation.warnings),
            "operator_actions": list(operation.operator_actions),
        }


def create_passwall2_package_upgrade_operation(profile, *, requested_by=None):
    profile = _require_saved_profile_instance(profile)
    target_packages = list(PASSWALL2_PACKAGE_UPGRADE_TARGET_PACKAGES)
    command_text = _build_passwall2_package_upgrade_command(target_packages)

    with transaction.atomic():
        profile = _lock_profile_for_update(profile)
        active_operation = (
            Passwall2PackageUpgradeOperation.objects.select_related("command")
            .filter(profile=profile, command__status="in-progress")
            .order_by("-created", "-pk")
            .first()
        )
        if active_operation is not None:
            raise ValidationError(
                _(
                    "A router package upgrade is already in progress for this device profile."
                )
            )

        device_connection = _get_passwall2_router_ssh_device_connection(profile.device)
        command = ConnectionCommand.objects.create(
            device=profile.device,
            connection=device_connection,
            type="custom",
            input={"command": command_text},
        )
        operation = Passwall2PackageUpgradeOperation.objects.create(
            profile=profile,
            command=command,
            requested_by=requested_by,
            package_manager=PASSWALL2_PACKAGE_MANAGER_OPKG,
            target_packages=target_packages,
            command_text=command_text,
        )
    return {
        "operation": operation,
        "command": command,
        "device_connection": device_connection,
    }


def create_passwall2_package_status_snapshot(profile, *, requested_by=None):
    profile = _require_saved_profile_instance(profile)
    target_packages = list(PASSWALL2_PACKAGE_UPGRADE_TARGET_PACKAGES)
    command_text = _build_passwall2_package_status_command(target_packages)

    with transaction.atomic():
        profile = _lock_profile_for_update(profile)
        active_snapshot = (
            Passwall2PackageStatusSnapshot.objects.select_related("command")
            .filter(profile=profile, command__status="in-progress")
            .order_by("-created", "-pk")
            .first()
        )
        if active_snapshot is not None:
            raise ValidationError(
                _(
                    "A router package status refresh is already in progress for this device profile."
                )
            )

        device_connection = _get_passwall2_router_ssh_device_connection(profile.device)
        command = ConnectionCommand.objects.create(
            device=profile.device,
            connection=device_connection,
            type="custom",
            input={"command": command_text},
        )
        snapshot = Passwall2PackageStatusSnapshot.objects.create(
            profile=profile,
            command=command,
            requested_by=requested_by,
            package_manager=PASSWALL2_PACKAGE_MANAGER_OPKG,
            target_packages=target_packages,
            command_text=command_text,
        )
    return {
        "snapshot": snapshot,
        "command": command,
        "device_connection": device_connection,
    }


def create_passwall2_package_batch_job(
    profiles,
    *,
    operation_type,
    requested_by=None,
):
    explicit_profiles = _normalize_explicit_package_profiles(profiles)
    if operation_type not in {
        Passwall2PackageBatchJob.OPERATION_TYPE_STATUS_REFRESH,
        Passwall2PackageBatchJob.OPERATION_TYPE_UPGRADE,
    }:
        raise ValidationError(
            _("Unsupported package batch operation type: %(operation)s")
            % {"operation": operation_type}
        )
    batch_job = Passwall2PackageBatchJob.objects.create(
        operation_type=operation_type,
        requested_by=requested_by,
        status=Passwall2PackageBatchJob.STATUS_QUEUED,
        status_message=_("Preparing explicit package batch request."),
    )

    results = []
    queued_count = 0
    blocked_count = 0
    error_count = 0
    for position, profile in enumerate(explicit_profiles, start=1):
        try:
            if operation_type == Passwall2PackageBatchJob.OPERATION_TYPE_STATUS_REFRESH:
                operation_result = create_passwall2_package_status_snapshot(
                    profile,
                    requested_by=requested_by,
                )
                result = Passwall2PackageBatchResult.objects.create(
                    batch_job=batch_job,
                    profile=profile,
                    position=position,
                    status=Passwall2PackageBatchResult.STATUS_QUEUED,
                    status_message=_(
                        "Queued package status refresh through the existing per-device SSH workflow."
                    ),
                    status_context=_build_package_batch_result_status_context(
                        profile,
                        linked_record=operation_result["snapshot"],
                    ),
                    status_snapshot=operation_result["snapshot"],
                )
            elif operation_type == Passwall2PackageBatchJob.OPERATION_TYPE_UPGRADE:
                eligibility_snapshot = (
                    _require_latest_upgradable_package_status_snapshot(profile)
                )
                operation_result = create_passwall2_package_upgrade_operation(
                    profile,
                    requested_by=requested_by,
                )
                result = Passwall2PackageBatchResult.objects.create(
                    batch_job=batch_job,
                    profile=profile,
                    position=position,
                    status=Passwall2PackageBatchResult.STATUS_QUEUED,
                    status_message=_(
                        "Queued package upgrade through the existing per-device SSH workflow."
                    ),
                    status_context=_build_package_batch_result_status_context(
                        profile,
                        linked_record=operation_result["operation"],
                        eligibility_snapshot=eligibility_snapshot,
                    ),
                    upgrade_operation=operation_result["operation"],
                )
        except ValidationError as error:
            blocked_count += 1
            result = Passwall2PackageBatchResult.objects.create(
                batch_job=batch_job,
                profile=profile,
                position=position,
                status=Passwall2PackageBatchResult.STATUS_BLOCKED,
                status_message=_format_validation_error_messages(error),
                status_context=_build_package_batch_result_status_context(
                    profile,
                    validation_error=error,
                ),
            )
        except Exception as error:
            error_count += 1
            result = Passwall2PackageBatchResult.objects.create(
                batch_job=batch_job,
                profile=profile,
                position=position,
                status=Passwall2PackageBatchResult.STATUS_ERROR,
                status_message=str(error),
                status_context=_build_package_batch_result_status_context(
                    profile,
                    error=error,
                ),
            )
        else:
            queued_count += 1
        results.append(result)

    batch_job.status = _determine_package_batch_job_status(
        queued_count=queued_count,
        blocked_count=blocked_count,
        error_count=error_count,
    )
    batch_job.status_message = _build_package_batch_job_status_message(
        operation_type,
        queued_count=queued_count,
        blocked_count=blocked_count,
        error_count=error_count,
    )
    batch_job.status_context = _build_package_batch_job_status_context(
        batch_job,
        explicit_profiles,
        results,
        queued_count=queued_count,
        blocked_count=blocked_count,
        error_count=error_count,
    )
    batch_job.save(
        update_fields=(
            "status",
            "status_message",
            "status_context",
            "modified",
        )
    )
    return {
        "batch_job": batch_job,
        "results": results,
    }


def create_passwall2_profile_rollout_job(apply_jobs, *, created_by=None):
    explicit_apply_jobs = _normalize_explicit_rollout_apply_jobs(apply_jobs)

    with transaction.atomic():
        rollout_job = Passwall2ProfileRolloutJob.objects.create(
            created_by=created_by,
            status=Passwall2ProfileRolloutJob.STATUS_PENDING,
            status_message=_(
                "Created from an explicit caller-supplied list of staged apply jobs."
            ),
        )
        results = []
        for position, apply_job in enumerate(explicit_apply_jobs, start=1):
            result = Passwall2ProfileRolloutResult.objects.create(
                rollout_job=rollout_job,
                apply_job=apply_job,
                position=position,
                status=Passwall2ProfileRolloutResult.STATUS_PENDING,
                status_message=_(
                    "Queued explicit staged apply job for rollout execution."
                ),
                status_context=_build_rollout_result_status_context(apply_job),
            )
            results.append(result)
        rollout_job.status_context = _build_rollout_job_status_context(rollout_job)
        rollout_job.save()
    return {
        "rollout_job": rollout_job,
        "results": results,
    }


def halt_passwall2_profile_rollout_job(rollout_job, *, halted_by=None):
    with transaction.atomic():
        rollout_job = _lock_rollout_job_for_update(rollout_job)
        if rollout_job.status == Passwall2ProfileRolloutJob.STATUS_COMPLETED:
            raise ValidationError(_("Completed rollout jobs cannot be halted."))
        rollout_job.halt_requested = True
        rollout_job.halted_by = halted_by
        if rollout_job.status != Passwall2ProfileRolloutJob.STATUS_RUNNING:
            rollout_job.status = Passwall2ProfileRolloutJob.STATUS_HALTED
            rollout_job.completed_at = timezone.now()
        rollout_job.status_message = _(
            "Rollout halt requested. Resume will continue from the first unapplied staged job."
        )
        rollout_job.status_context = _build_rollout_job_status_context(rollout_job)
        rollout_job.save()
    return {"rollout_job": rollout_job}


def resume_passwall2_profile_rollout_job(rollout_job, *, executed_by=None):
    with transaction.atomic():
        rollout_job = _lock_rollout_job_for_update(rollout_job)
        if rollout_job.status == Passwall2ProfileRolloutJob.STATUS_COMPLETED:
            raise ValidationError(_("Completed rollout jobs cannot be resumed."))
        if (
            rollout_job.status == Passwall2ProfileRolloutJob.STATUS_RUNNING
            and _rollout_job_has_active_execution(rollout_job)
        ):
            raise ValidationError(_("Running rollout jobs cannot be resumed."))
        _normalize_interrupted_rollout_results_for_resume(rollout_job)
        resumed_at = timezone.now()
        resumed_by = executed_by or rollout_job.executed_by
        execution_token = uuid4().hex
        rollout_job.halt_requested = False
        rollout_job.status = Passwall2ProfileRolloutJob.STATUS_RUNNING
        rollout_job.started_at = rollout_job.started_at or resumed_at
        rollout_job.completed_at = None
        rollout_job.executed_by = resumed_by
        rollout_job.status_message = _(
            "Resuming explicit staged rollout from the first unapplied device job."
        )
        rollout_job.status_context = _build_rollout_job_status_context(
            rollout_job,
            execution_token=execution_token,
        )
        rollout_job.save()
    return execute_passwall2_profile_rollout_job(
        rollout_job,
        executed_by=rollout_job.executed_by,
        _execution_token=execution_token,
    )


def execute_passwall2_profile_rollout_job(
    rollout_job,
    *,
    executed_by=None,
    _execution_token=None,
):
    with transaction.atomic():
        rollout_job = _lock_rollout_job_for_update(rollout_job)
        current_execution_token = _get_rollout_job_execution_token(rollout_job)
        if rollout_job.status == Passwall2ProfileRolloutJob.STATUS_RUNNING:
            if not _execution_token or current_execution_token != _execution_token:
                raise ValidationError(
                    _("Running rollout jobs cannot be executed again.")
                )
        if (
            rollout_job.status == Passwall2ProfileRolloutJob.STATUS_HALTED
            and rollout_job.halt_requested
        ):
            raise ValidationError(
                _("Halted rollout jobs must be resumed before execution continues.")
            )
        if rollout_job.halt_requested:
            raise ValidationError(
                _(
                    "Rollout halt was requested. Clear it through resume before executing."
                )
            )
        if rollout_job.status == Passwall2ProfileRolloutJob.STATUS_COMPLETED:
            raise ValidationError(_("Completed rollout jobs cannot be executed again."))

        started_at = rollout_job.started_at or timezone.now()
        execution_token = _execution_token or current_execution_token or uuid4().hex
        rollout_job.status = Passwall2ProfileRolloutJob.STATUS_RUNNING
        rollout_job.started_at = started_at
        rollout_job.completed_at = None
        rollout_job.executed_by = executed_by
        rollout_job.status_message = _(
            "Executing explicit staged apply jobs sequentially through the device-level apply path."
        )
        rollout_job.status_context = _build_rollout_job_status_context(
            rollout_job,
            execution_token=execution_token,
        )
        rollout_job.save()

    for rollout_result in _get_rollout_results_for_execution(rollout_job):
        rollout_job.refresh_from_db()
        if (
            execution_token
            and _get_rollout_job_execution_token(rollout_job) != execution_token
        ):
            return {
                "rollout_job": rollout_job,
                "results": list(rollout_job.results.order_by("position", "pk")),
            }
        if rollout_job.halt_requested:
            return _finalize_halted_rollout_job(rollout_job)

        _mark_rollout_result_running(rollout_result)
        try:
            execute_result = execute_passwall2_profile_apply_job(
                rollout_result.apply_job,
                executed_by=executed_by,
            )
        except ValidationError as error:
            rollout_result = _finalize_rollout_result_error(
                rollout_result,
                error=error,
            )
            rollout_job = _finalize_rollout_job_failure(
                rollout_job,
                status=Passwall2ProfileRolloutJob.STATUS_ERROR,
                status_message=_(
                    "Rollout stopped on an apply-job execution error before any later device jobs were attempted."
                ),
                rollout_result=rollout_result,
            )
            return {
                "rollout_job": rollout_job,
                "results": list(rollout_job.results.order_by("position", "pk")),
                "error": error,
            }
        except Exception as error:
            rollout_result = _finalize_rollout_result_error(
                rollout_result,
                error=error,
            )
            rollout_job = _finalize_rollout_job_failure(
                rollout_job,
                status=Passwall2ProfileRolloutJob.STATUS_ERROR,
                status_message=_(
                    "Rollout stopped on an unexpected error before any later device jobs were attempted."
                ),
                rollout_result=rollout_result,
            )
            return {
                "rollout_job": rollout_job,
                "results": list(rollout_job.results.order_by("position", "pk")),
                "error": error,
            }

        rollout_result = _finalize_rollout_result_from_apply_execution(
            rollout_result,
            execute_result=execute_result,
        )
        if rollout_result.status == Passwall2ProfileRolloutResult.STATUS_BLOCKED:
            rollout_job = _finalize_rollout_job_failure(
                rollout_job,
                status=Passwall2ProfileRolloutJob.STATUS_BLOCKED,
                status_message=_(
                    "Rollout stopped on the first blocked staged apply result. Resume retries that device first, then continues."
                ),
                rollout_result=rollout_result,
            )
            return {
                "rollout_job": rollout_job,
                "results": list(rollout_job.results.order_by("position", "pk")),
            }
        if rollout_result.status == Passwall2ProfileRolloutResult.STATUS_ERROR:
            rollout_job = _finalize_rollout_job_failure(
                rollout_job,
                status=Passwall2ProfileRolloutJob.STATUS_ERROR,
                status_message=_(
                    "Rollout stopped because the device-level apply path returned an unexpected status."
                ),
                rollout_result=rollout_result,
            )
            return {
                "rollout_job": rollout_job,
                "results": list(rollout_job.results.order_by("position", "pk")),
            }

    return _finalize_completed_rollout_job(rollout_job)


def import_passwall2_uci(
    profile,
    uci_text,
    *,
    imported_by=None,
    source="manual_admin_import",
    preserve_default_static_absence=False,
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
        selected_global_section=global_section,
        selected_forwarding_section=forwarding_section,
        selected_global_other_section=global_other_section,
    )
    if preserve_default_static_absence:
        raw_sections.extend(_build_suppressed_default_static_sections(sections))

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
        profile = _lock_profile_for_update(profile)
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
        selected_main_node_object = node_reconcile["objects_by_uci_name"].get(
            selected_main_node
        )
        profile.main_node = selected_main_node_object
        if selected_main_node and selected_main_node_object is None:
            profile.enabled = False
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
            selected_main_node_object=selected_main_node_object,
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


def materialize_baseline_revision_to_profile_draft(
    baseline_revision,
    profile,
    *,
    attempted_by=None,
):
    blocked_evaluation = None
    management_mode_before = MANAGEMENT_MODE_DISABLED
    with transaction.atomic():
        profile = _lock_profile_for_update(profile)
        evaluation = _evaluate_baseline_materialization_attempt(
            baseline_revision=baseline_revision,
            profile=profile,
        )
        management_mode_before = profile.management_mode
        if evaluation["status"] == "blocked":
            blocked_evaluation = evaluation
        else:
            _apply_baseline_materialization(
                baseline_revision=baseline_revision, profile=profile
            )
            result = _build_materialized_baseline_result(
                baseline_revision=baseline_revision,
                profile=profile,
            )
            record_baseline_materialization_attempt(
                result=result,
                management_mode_before=management_mode_before,
                attempted_by=attempted_by,
            )
    if blocked_evaluation is not None:
        record_baseline_materialization_attempt(
            result=blocked_evaluation,
            management_mode_before=management_mode_before,
            attempted_by=attempted_by,
        )
        _raise_single_profile_materialization_error(blocked_evaluation)

    return {
        "profile": result["profile"],
        "baseline_revision": result["baseline_revision"],
        "materialized_fields": result["materialized_fields"],
        "management_mode": result["management_mode"],
    }


def materialize_baseline_revision_to_profiles_draft(
    baseline_revision,
    profiles,
    *,
    attempted_by=None,
):
    results = []

    for profile in _normalize_explicit_baseline_profiles(profiles):
        with transaction.atomic():
            profile = _lock_profile_for_update(profile)
            evaluation = _evaluate_baseline_materialization_attempt(
                baseline_revision=baseline_revision,
                profile=profile,
            )
            management_mode_before = profile.management_mode
            if evaluation["status"] == "blocked":
                record_baseline_materialization_attempt(
                    result=evaluation,
                    management_mode_before=management_mode_before,
                    attempted_by=attempted_by,
                )
                results.append(evaluation)
                continue
            _apply_baseline_materialization(
                baseline_revision=baseline_revision,
                profile=profile,
            )
            materialization = _build_materialized_baseline_result(
                baseline_revision=baseline_revision,
                profile=profile,
            )
            record_baseline_materialization_attempt(
                result=materialization,
                management_mode_before=management_mode_before,
                attempted_by=attempted_by,
            )
        results.append(materialization)

    return {
        "baseline_revision": baseline_revision,
        "results": results,
    }


def record_baseline_materialization_attempt(
    *, result, management_mode_before, attempted_by=None
):
    audit_entry = Passwall2BaselineMaterializationAudit(
        profile=result["profile"],
        baseline_revision=result["baseline_revision"],
        attempted_by=attempted_by,
        status=result.get(
            "status", Passwall2BaselineMaterializationAudit.STATUS_MATERIALIZED
        ),
        baseline_payload=_build_baseline_payload(result["baseline_revision"]),
        materialized_fields=list(result.get("materialized_fields", [])),
        blocked_codes=list(result.get("codes", [])),
        management_mode_before=management_mode_before,
        management_mode_after=result["management_mode"],
    )
    audit_entry.save()
    return audit_entry


def _lock_profile_for_update(profile):
    profile = _require_saved_profile_instance(profile)
    return Passwall2Profile.objects.select_for_update().get(pk=profile.pk)


def _require_saved_profile_instance(profile):
    if not isinstance(profile, Passwall2Profile) or not profile.pk:
        raise ValidationError(
            _("This workflow requires an existing Passwall2 device profile instance.")
        )
    return profile


def _lock_router_config_import_operation(operation):
    if (
        not isinstance(operation, Passwall2RouterConfigImportOperation)
        or not operation.pk
    ):
        raise ValidationError(
            _("This workflow requires an existing router config import operation.")
        )
    return (
        Passwall2RouterConfigImportOperation.objects.select_related(
            "profile",
            "command",
        )
        .select_for_update()
        .get(pk=operation.pk)
    )


def _format_validation_error_messages(error):
    if hasattr(error, "message_dict"):
        formatted = []
        for field_name, messages_list in error.message_dict.items():
            for message in messages_list:
                formatted.append(f"{field_name}: {message}")
        if formatted:
            return " ".join(formatted)
    if getattr(error, "messages", None):
        return " ".join(error.messages)
    return str(error)


def _build_passwall2_router_config_import_command(source_path):
    if not (source_path or "").strip():
        raise ValidationError(_("Choose a router config path before importing."))
    return "\n".join(
        [
            f"SOURCE_PATH='{source_path}'",
            f"BEGIN_MARKER='{PASSWALL2_ROUTER_CONFIG_FETCH_BEGIN_MARKER}'",
            f"END_MARKER='{PASSWALL2_ROUTER_CONFIG_FETCH_END_MARKER}'",
            'if [ ! -r "$SOURCE_PATH" ]; then',
            '    echo "Passwall2 config is not readable at $SOURCE_PATH."',
            "    exit 1",
            "fi",
            "printf '%s\\n' \"$BEGIN_MARKER\"",
            'cat "$SOURCE_PATH"',
            "cat_rc=$?",
            "printf '\\n%s\\n' \"$END_MARKER\"",
            'exit "$cat_rc"',
        ]
    )


def _extract_passwall2_router_config_from_command_output(command_output):
    lines = (command_output or "").splitlines()
    try:
        begin_index = lines.index(PASSWALL2_ROUTER_CONFIG_FETCH_BEGIN_MARKER)
        end_index = lines.index(
            PASSWALL2_ROUTER_CONFIG_FETCH_END_MARKER,
            begin_index + 1,
        )
    except ValueError as error:
        raise ValidationError(
            _(
                "The router command output did not contain the expected Passwall2 config markers."
            )
        ) from error
    content_start = begin_index + 1
    content_stop = end_index
    uci_text = "\n".join(lines[content_start:content_stop]).strip()
    if not uci_text:
        raise ValidationError(
            _("The router command did not return any Passwall2 config content.")
        )
    return uci_text


def _build_passwall2_package_upgrade_command(target_packages):
    if not target_packages:
        raise ValidationError(_("Select at least one package target before upgrading."))
    package_list = " ".join(target_packages)
    return "\n".join(
        [
            "if ! command -v opkg >/dev/null 2>&1; then",
            '    echo "opkg is not available on this router."',
            "    exit 1",
            "fi",
            f"TARGET_PACKAGES='{package_list}'",
            'echo "Passwall2 package upgrade requested via OpenWISP."',
            'echo "Target packages: $TARGET_PACKAGES"',
            'installed_db="$(opkg list-installed 2>/dev/null || true)"',
            'installed_packages=""',
            "for pkg in $TARGET_PACKAGES; do",
            '    if printf \'%s\\n\' "$installed_db" | grep -q "^$pkg - "; then',
            '        installed_packages="$installed_packages $pkg"',
            "    fi",
            "done",
            'installed_packages="${installed_packages# }"',
            'if [ -z "$installed_packages" ]; then',
            '    echo "No installed target packages were detected. Nothing to upgrade."',
            "    exit 0",
            "fi",
            'echo "Installed target packages: $installed_packages"',
            'echo "Versions before upgrade:"',
            "for pkg in $installed_packages; do",
            '    printf \'%s\\n\' "$installed_db" | grep "^$pkg - " || true',
            "done",
            'echo "Refreshing opkg indexes..."',
            "opkg update",
            "update_rc=$?",
            'if [ "$update_rc" -ne 0 ]; then',
            '    echo "opkg update failed with exit code: $update_rc"',
            '    exit "$update_rc"',
            "fi",
            'echo "Running opkg upgrade for: $installed_packages"',
            "opkg upgrade $installed_packages",
            "upgrade_rc=$?",
            'installed_db_after="$(opkg list-installed 2>/dev/null || true)"',
            'echo "Upgrade exit code: $upgrade_rc"',
            'echo "Versions after upgrade:"',
            "for pkg in $installed_packages; do",
            '    printf \'%s\\n\' "$installed_db_after" | grep "^$pkg - " || true',
            "done",
            'exit "$upgrade_rc"',
        ]
    )


def _build_passwall2_package_status_command(target_packages):
    if not target_packages:
        raise ValidationError(
            _("Select at least one package target before refreshing status.")
        )
    package_list = " ".join(target_packages)
    return "\n".join(
        [
            "if ! command -v opkg >/dev/null 2>&1; then",
            '    echo "opkg is not available on this router."',
            "    exit 1",
            "fi",
            f"TARGET_PACKAGES='{package_list}'",
            'echo "Passwall2 package status requested via OpenWISP."',
            'echo "Refreshing opkg indexes..."',
            "opkg update",
            "update_rc=$?",
            'if [ "$update_rc" -ne 0 ]; then',
            '    echo "opkg update failed with exit code: $update_rc"',
            '    exit "$update_rc"',
            "fi",
            'installed_db="$(opkg list-installed 2>/dev/null || true)"',
            'upgradable_db="$(opkg list-upgradable 2>/dev/null || true)"',
            "for pkg in $TARGET_PACKAGES; do",
            '    installed_line="$(printf \'%s\\n\' "$installed_db" | grep "^$pkg - " || true)"',
            '    if [ -n "$installed_line" ]; then',
            '        installed_version="$(printf \'%s\\n\' "$installed_line" | awk -F " - " \'NR==1 {print $2}\')"',
            '        echo "INSTALLED|$pkg|$installed_version"',
            "    else",
            '        echo "INSTALLED|$pkg|missing"',
            "    fi",
            '    upgradable_line="$(printf \'%s\\n\' "$upgradable_db" | grep "^$pkg - " || true)"',
            '    if [ -n "$upgradable_line" ]; then',
            '        current_version="$(printf \'%s\\n\' "$upgradable_line" | awk -F " - " \'NR==1 {print $2}\')"',
            '        new_version="$(printf \'%s\\n\' "$upgradable_line" | awk -F " - " \'NR==1 {print $3}\')"',
            '        echo "UPGRADABLE|$pkg|$current_version|$new_version"',
            "    else",
            '        echo "UPGRADABLE|$pkg|none|none"',
            "    fi",
            "done",
        ]
    )


def _get_passwall2_router_ssh_device_connection(device):
    candidates = list(
        DeviceConnection.objects.select_related("credentials")
        .filter(
            device=device,
            enabled=True,
            credentials__connector=OPENWISP_SSH_CONNECTOR,
        )
        .order_by("created", "pk")
    )
    if not candidates:
        raise ValidationError(
            _(
                "Configure an enabled SSH device connection before requesting router package or live-config actions."
            )
        )

    working_candidate = next(
        (candidate for candidate in candidates if candidate.is_working is True),
        None,
    )
    device_connection = working_candidate or candidates[0]
    if not device_connection.get_addresses():
        raise ValidationError(
            _(
                "The selected SSH device connection has no management IP or fallback last IP to reach the router."
            )
        )
    return device_connection


def _require_saved_request_record(request_record):
    if not isinstance(request_record, Passwall2ProfileRequest) or not request_record.pk:
        raise ValidationError(
            _("This workflow requires an existing Passwall2 request record instance.")
        )
    return request_record


def _require_saved_apply_job_instance(apply_job):
    if not isinstance(apply_job, Passwall2ProfileApplyJob) or not apply_job.pk:
        raise ValidationError(
            _("This workflow requires an existing Passwall2 staged apply job instance.")
        )
    return apply_job


def _lock_apply_job_for_update(apply_job):
    apply_job = _require_saved_apply_job_instance(apply_job)
    return Passwall2ProfileApplyJob.objects.select_for_update().get(pk=apply_job.pk)


def _lock_rollout_job_for_update(rollout_job):
    rollout_job = _require_saved_rollout_job_instance(rollout_job)
    return Passwall2ProfileRolloutJob.objects.select_for_update().get(pk=rollout_job.pk)


def _require_saved_rollout_job_instance(rollout_job):
    if not isinstance(rollout_job, Passwall2ProfileRolloutJob) or not rollout_job.pk:
        raise ValidationError(
            _("This workflow requires an existing Passwall2 rollout job instance.")
        )
    return rollout_job


def _normalize_explicit_baseline_profiles(profiles):
    normalized = []
    seen_ids = set()
    for profile in list(profiles):
        if not isinstance(profile, Passwall2Profile) or not profile.pk:
            raise ValidationError(
                _(
                    "Baseline draft materialization requires saved Passwall2 device profiles."
                )
            )
        if profile.pk in seen_ids:
            raise ValidationError(
                _(
                    "Baseline draft materialization cannot include the same device profile more than once."
                )
            )
        seen_ids.add(profile.pk)
        normalized.append(profile)
    return normalized


def record_passwall2_profile_recovery_record(
    *,
    profile,
    request_record=None,
    apply_job=None,
    actor=None,
):
    payload = build_passwall2_profile_recovery_record_payload(
        profile=profile,
        request_record=request_record,
        apply_job=apply_job,
        actor=actor,
    )
    recovery_record = Passwall2ProfileRecoveryRecord(**payload)
    recovery_record.save()
    return recovery_record


def build_passwall2_profile_recovery_record_payload(
    *,
    profile,
    request_record=None,
    apply_job=None,
    actor=None,
):
    profile = _require_saved_profile_instance(profile)
    if request_record is not None:
        request_record = _require_saved_request_record(request_record)
    if apply_job is not None:
        apply_job = _require_saved_apply_job_instance(apply_job)
    latest_snapshot = profile.latest_import_snapshot
    rendered_config_hash_before = _build_profile_rendered_config_sha256(profile)
    if request_record is not None:
        rendered_config_hash_before = (
            request_record.profile_state_snapshot.get("rendered_config_sha256")
            or rendered_config_hash_before
        )

    return {
        "profile": profile,
        "request": request_record,
        "apply_job": apply_job,
        "actor": actor,
        "management_mode_before": profile.management_mode,
        "target_path_before": profile.target_path,
        "rendered_config_hash_before": rendered_config_hash_before,
        "known_good_source_reference": _build_recovery_known_good_source_reference(
            latest_snapshot=latest_snapshot,
            request_record=request_record,
        ),
        "latest_import_snapshot": latest_snapshot,
        "recovery_source_summary": _build_recovery_source_summary(
            latest_snapshot=latest_snapshot,
            request_record=request_record,
        ),
    }


def _apply_baseline_materialization(*, baseline_revision, profile):
    profile.auto_detection_time = baseline_revision.auto_detection_time
    profile.show_node_info = baseline_revision.show_node_info
    profile.packet_steering = baseline_revision.packet_steering
    profile.accept_icmp = baseline_revision.accept_icmp
    profile.management_mode = MANAGEMENT_MODE_DISABLED
    profile.full_clean()
    profile.save()


def _build_profile_request_state_snapshot(profile):
    latest_snapshot = profile.latest_import_snapshot
    return make_json_safe(
        {
            "enabled": profile.enabled,
            "has_blocking_import_conflicts": profile.has_blocking_import_conflicts,
            "has_unresolved_import_conflicts": profile.has_unresolved_import_conflicts,
            "latest_import_conflict_resolution_state": (
                latest_snapshot.conflict_resolution_state if latest_snapshot else ""
            ),
            "latest_import_snapshot_id": latest_snapshot.pk
            if latest_snapshot
            else None,
            "main_node_id": profile.main_node_id,
            "main_node_is_enabled": bool(
                not profile.main_node_id
                or not profile.main_node
                or profile.main_node.enabled
            ),
            "management_mode": profile.management_mode,
            "publish_target": profile.target_path,
            "publishes_to_live_path": profile.publishes_to_live_path,
            "raw_section_types": sorted(
                {
                    section.get("type")
                    for section in (profile.raw_sections or [])
                    if isinstance(section, dict) and section.get("type")
                }
            ),
            "rendered_config_sha256": _build_profile_rendered_config_sha256(profile),
        }
    )


def _build_profile_request_gate_outcome_snapshot(*, profile, request_type):
    transition = evaluate_management_mode_transition(
        requested_management_mode=request_type,
        raw_sections=profile.raw_sections,
        original_management_mode=profile.management_mode,
        has_unresolved_import_conflicts=profile.has_blocking_import_conflicts,
        allow_acknowledged_import_conflicts=profile.has_acknowledged_import_conflicts,
    )
    publication = evaluate_profile_publication_requirements(
        profile_is_enabled=profile.enabled,
        has_main_node=bool(profile.main_node_id),
        main_node_belongs_to_profile=(
            not profile.main_node_id
            or not profile.main_node
            or profile.main_node.profile_id == profile.pk
        ),
        main_node_is_enabled=(
            not profile.main_node_id
            or not profile.main_node
            or profile.main_node.enabled
        ),
    )
    blocked_errors = list(transition["blocked_errors"]) + list(
        publication["blocked_errors"]
    )
    return make_json_safe(
        {
            "blocked_errors": blocked_errors,
            "codes": [error["code"] for error in blocked_errors],
            "config_refresh": {},
            "is_blocked": bool(blocked_errors),
            "lifecycle_gate_outcome": {},
            "operator_actions": list(transition["operator_actions"]),
            "profile_publication": publication,
            "requested_management_mode": request_type,
            "transition": transition,
        }
    )


def _validate_apply_job_request_record(request_record):
    if request_record.request_type != Passwall2ProfileRequest.REQUEST_TYPE_STAGED:
        raise ValidationError(
            _("Apply jobs currently support accepted staged requests only.")
        )
    if request_record.status != Passwall2ProfileRequest.STATUS_ACCEPTED:
        raise ValidationError(_("Apply jobs require an accepted request record."))
    if request_record.gate_outcome_snapshot.get("is_blocked"):
        raise ValidationError(
            _(
                "Apply jobs cannot execute requests whose stored gate outcome is blocked."
            )
        )


def _normalize_explicit_rollout_apply_jobs(apply_jobs):
    explicit_apply_jobs = list(apply_jobs)
    if not explicit_apply_jobs:
        raise ValidationError(
            _("Rollout jobs require an explicit non-empty list of staged apply jobs.")
        )

    normalized = []
    seen_ids = set()
    seen_profile_ids = set()
    for apply_job in explicit_apply_jobs:
        if not isinstance(apply_job, Passwall2ProfileApplyJob):
            raise ValidationError(
                _(
                    "Rollout jobs only accept explicit Passwall2ProfileApplyJob instances."
                )
            )
        if not apply_job.pk:
            raise ValidationError(
                _("Rollout jobs require saved staged apply job instances.")
            )
        apply_job = Passwall2ProfileApplyJob.objects.select_related(
            "request__profile"
        ).get(pk=apply_job.pk)
        if apply_job.pk in seen_ids:
            raise ValidationError(
                _(
                    "Rollout jobs cannot include the same staged apply job more than once."
                )
            )
        _validate_rollout_apply_job(apply_job)
        profile_id = apply_job.request.profile_id
        if profile_id in seen_profile_ids:
            raise ValidationError(
                _("Rollout jobs cannot include the same device profile more than once.")
            )
        seen_ids.add(apply_job.pk)
        seen_profile_ids.add(profile_id)
        normalized.append(apply_job)
    return normalized


def _normalize_explicit_package_profiles(profiles):
    explicit_profiles = list(profiles)
    if not explicit_profiles:
        raise ValidationError(
            _(
                "Package batch jobs require an explicit non-empty list of device profiles."
            )
        )

    normalized = []
    seen_ids = set()
    for profile in explicit_profiles:
        if not isinstance(profile, Passwall2Profile):
            raise ValidationError(
                _("Package batch jobs only accept explicit Passwall2Profile instances.")
            )
        if not profile.pk:
            raise ValidationError(
                _("Package batch jobs require saved Passwall2 device profiles.")
            )
        profile = Passwall2Profile.objects.select_related("device").get(pk=profile.pk)
        if profile.pk in seen_ids:
            raise ValidationError(
                _(
                    "Package batch jobs cannot include the same device profile more than once."
                )
            )
        seen_ids.add(profile.pk)
        normalized.append(profile)
    return normalized


def _require_latest_upgradable_package_status_snapshot(profile):
    profile = _require_saved_profile_instance(profile)
    latest_snapshot = profile.latest_package_status_snapshot
    if latest_snapshot is None:
        raise ValidationError(
            _(
                "Refresh router package status first for this device profile before queueing a fleet package upgrade."
            )
        )
    if latest_snapshot.command_status == "in-progress":
        raise ValidationError(
            _(
                "Latest router package status refresh is still running for this device profile."
            )
        )
    if latest_snapshot.command_status != "success":
        raise ValidationError(
            _(
                "Latest router package status refresh did not complete successfully for this device profile."
            )
        )
    if latest_snapshot.is_stale:
        raise ValidationError(
            _(
                "Latest router package status is stale for this device profile. Refresh it again before queueing a fleet package upgrade."
            )
        )
    if not latest_snapshot.has_upgradable_packages:
        raise ValidationError(
            _(
                "Latest router package status does not report supported package updates for this device profile."
            )
        )
    return latest_snapshot


def _determine_package_batch_job_status(*, queued_count, blocked_count, error_count):
    if error_count and not queued_count:
        return Passwall2PackageBatchJob.STATUS_ERROR
    if error_count or (queued_count and blocked_count):
        return Passwall2PackageBatchJob.STATUS_PARTIAL
    if queued_count:
        return Passwall2PackageBatchJob.STATUS_QUEUED
    return Passwall2PackageBatchJob.STATUS_BLOCKED


def _build_package_batch_job_status_message(
    operation_type,
    *,
    queued_count,
    blocked_count,
    error_count,
):
    operation_label = dict(Passwall2PackageBatchJob.OPERATION_TYPE_CHOICES).get(
        operation_type,
        operation_type,
    )
    return _(
        "%(operation)s summary: %(queued)s queued, %(blocked)s blocked, %(errors)s errors."
    ) % {
        "operation": operation_label,
        "queued": queued_count,
        "blocked": blocked_count,
        "errors": error_count,
    }


def _build_package_batch_job_status_context(
    batch_job,
    explicit_profiles,
    results,
    *,
    queued_count,
    blocked_count,
    error_count,
):
    return make_json_safe(
        {
            "operation_type": batch_job.operation_type,
            "requested_by_id": batch_job.requested_by_id,
            "requested_profile_count": len(explicit_profiles),
            "requested_profile_ids": [profile.pk for profile in explicit_profiles],
            "result_ids": [result.pk for result in results],
            "queued_count": queued_count,
            "blocked_count": blocked_count,
            "error_count": error_count,
        }
    )


def _build_package_batch_result_status_context(
    profile,
    *,
    linked_record=None,
    eligibility_snapshot=None,
    validation_error=None,
    error=None,
):
    linked_command_id = None
    linked_command_status = ""
    linked_record_id = None
    linked_record_type = ""
    if linked_record is not None:
        linked_command_id = linked_record.command_id
        linked_command_status = linked_record.command_status
        linked_record_id = linked_record.pk
        linked_record_type = linked_record._meta.model_name
    return make_json_safe(
        {
            "profile_id": profile.pk,
            "device_id": profile.device_id,
            "device_name": profile.device.name,
            "linked_record_id": linked_record_id,
            "linked_record_type": linked_record_type,
            "linked_command_id": linked_command_id,
            "linked_command_status": linked_command_status,
            "eligibility_snapshot_id": (
                eligibility_snapshot.pk if eligibility_snapshot is not None else None
            ),
            "validation_error": (
                _format_validation_error_messages(validation_error)
                if validation_error is not None
                else ""
            ),
            "error": str(error) if error is not None else "",
        }
    )


def _validate_rollout_apply_job(apply_job):
    _validate_apply_job_request_record(apply_job.request)
    if apply_job.status not in {
        Passwall2ProfileApplyJob.STATUS_PENDING,
        Passwall2ProfileApplyJob.STATUS_BLOCKED,
    }:
        raise ValidationError(
            _("Rollout jobs may reference only pending or blocked staged apply jobs.")
        )
    if Passwall2ProfileRolloutResult.objects.filter(apply_job=apply_job).exists():
        raise ValidationError(
            _("Each staged apply job may belong to only one rollout result.")
        )


def _get_rollout_results_for_execution(rollout_job):
    return list(
        rollout_job.results.select_related("apply_job__request__profile")
        .filter(
            status__in=(
                Passwall2ProfileRolloutResult.STATUS_PENDING,
                Passwall2ProfileRolloutResult.STATUS_BLOCKED,
                Passwall2ProfileRolloutResult.STATUS_ERROR,
            )
        )
        .order_by("position", "pk")
    )


def _build_rollout_result_status_context(apply_job, *, error=None, execute_result=None):
    profile = apply_job.request.profile
    context = {
        "apply_job_id": apply_job.pk,
        "apply_job_status": apply_job.status,
        "device_id": profile.device_id,
        "profile_id": profile.pk,
        "request_id": apply_job.request_id,
    }
    if execute_result is not None:
        context["apply_job_status_context"] = apply_job.status_context
    if error is not None:
        context["error"] = _build_safe_rollout_error_context(error)
    return make_json_safe(context)


def _build_safe_rollout_error_context(error):
    if isinstance(error, ValidationError):
        return make_json_safe(
            getattr(error, "message_dict", None)
            or getattr(error, "messages", None)
            or str(error)
        )
    return make_json_safe(
        {
            "code": "unexpected-rollout-execution-error",
            "error_type": type(error).__name__,
        }
    )


def _build_rollout_job_status_context(
    rollout_job,
    *,
    rollout_result=None,
    execution_token=None,
):
    status_counts = {
        Passwall2ProfileRolloutResult.STATUS_PENDING: 0,
        Passwall2ProfileRolloutResult.STATUS_RUNNING: 0,
        Passwall2ProfileRolloutResult.STATUS_APPLIED: 0,
        Passwall2ProfileRolloutResult.STATUS_BLOCKED: 0,
        Passwall2ProfileRolloutResult.STATUS_ERROR: 0,
    }
    next_result = None
    for result in rollout_job.results.order_by("position", "pk"):
        status_counts[result.status] = status_counts.get(result.status, 0) + 1
        if (
            next_result is None
            and result.status != Passwall2ProfileRolloutResult.STATUS_APPLIED
        ):
            next_result = result

    context = {
        "halt_requested": rollout_job.halt_requested,
        "result_counts": status_counts,
        "total_results": rollout_job.results.count(),
    }
    if next_result is not None:
        context["next_result"] = {
            "apply_job_id": next_result.apply_job_id,
            "position": next_result.position,
            "status": next_result.status,
        }
    if rollout_result is not None:
        context["last_result"] = {
            "apply_job_id": rollout_result.apply_job_id,
            "position": rollout_result.position,
            "status": rollout_result.status,
        }
    if (
        execution_token is None
        and rollout_job.status == Passwall2ProfileRolloutJob.STATUS_RUNNING
    ):
        execution_token = _get_rollout_job_execution_token(rollout_job)
    if execution_token:
        context["execution_token"] = execution_token
    return make_json_safe(context)


def _get_rollout_job_execution_token(rollout_job):
    status_context = getattr(rollout_job, "status_context", None) or {}
    if not isinstance(status_context, dict):
        return None
    token = status_context.get("execution_token")
    return token if isinstance(token, str) and token else None


def _normalize_interrupted_rollout_results_for_resume(rollout_job):
    interrupted_at = timezone.now()
    stale_results = list(
        rollout_job.results.select_related("apply_job__request__profile")
        .select_for_update()
        .filter(status=Passwall2ProfileRolloutResult.STATUS_RUNNING)
        .order_by("position", "pk")
    )
    for rollout_result in stale_results:
        apply_job = rollout_result.apply_job
        if apply_job.status == Passwall2ProfileApplyJob.STATUS_RUNNING:
            apply_job.status = Passwall2ProfileApplyJob.STATUS_BLOCKED
            apply_job.completed_at = interrupted_at
            apply_job.status_message = _(
                "Previous rollout execution ended before this staged apply completed. Resume retries this device first."
            )
            apply_job.status_context = _build_apply_job_status_context(
                apply_job.request.profile,
                request_record=apply_job.request,
            )
            apply_job.save()
        else:
            apply_job.refresh_from_db()

        if apply_job.status == Passwall2ProfileApplyJob.STATUS_APPLIED:
            rollout_result.status = Passwall2ProfileRolloutResult.STATUS_APPLIED
            rollout_result.status_message = _(
                "Recovered a previously interrupted rollout result from the applied device job state."
            )
        elif apply_job.status == Passwall2ProfileApplyJob.STATUS_BLOCKED:
            rollout_result.status = Passwall2ProfileRolloutResult.STATUS_BLOCKED
            rollout_result.status_message = _(
                "Recovered a previously interrupted rollout result and will retry this blocked device first on resume."
            )
        else:
            rollout_result.status = Passwall2ProfileRolloutResult.STATUS_ERROR
            rollout_result.status_message = _(
                "Recovered a previously interrupted rollout result with an unexpected apply-job state."
            )
        rollout_result.completed_at = interrupted_at
        rollout_result.status_context = _build_rollout_result_status_context(apply_job)
        rollout_result.save()


def _rollout_job_has_active_execution(rollout_job):
    running_result_exists = rollout_job.results.filter(
        status=Passwall2ProfileRolloutResult.STATUS_RUNNING
    ).exists()
    if running_result_exists:
        return True
    apply_job_ids = list(rollout_job.results.values_list("apply_job_id", flat=True))
    if not apply_job_ids:
        return False
    return Passwall2ProfileApplyJob.objects.filter(
        pk__in=apply_job_ids,
        status=Passwall2ProfileApplyJob.STATUS_RUNNING,
    ).exists()


def _mark_rollout_result_running(rollout_result):
    with transaction.atomic():
        rollout_result = Passwall2ProfileRolloutResult.objects.select_for_update().get(
            pk=rollout_result.pk
        )
        rollout_result.status = Passwall2ProfileRolloutResult.STATUS_RUNNING
        rollout_result.started_at = timezone.now()
        rollout_result.completed_at = None
        rollout_result.status_message = _(
            "Executing the explicit staged apply job through the existing device-level path."
        )
        rollout_result.status_context = _build_rollout_result_status_context(
            rollout_result.apply_job
        )
        rollout_result.save()
    return rollout_result


def _finalize_rollout_result_from_apply_execution(rollout_result, *, execute_result):
    with transaction.atomic():
        rollout_result = Passwall2ProfileRolloutResult.objects.select_for_update().get(
            pk=rollout_result.pk
        )
        apply_job = Passwall2ProfileApplyJob.objects.get(pk=rollout_result.apply_job_id)
        rollout_result.apply_job = apply_job
        rollout_result.completed_at = timezone.now()
        if apply_job.status == Passwall2ProfileApplyJob.STATUS_APPLIED:
            rollout_result.status = Passwall2ProfileRolloutResult.STATUS_APPLIED
            rollout_result.status_message = _(
                "Applied through the existing device-level staged publication path."
            )
        elif apply_job.status == Passwall2ProfileApplyJob.STATUS_BLOCKED:
            rollout_result.status = Passwall2ProfileRolloutResult.STATUS_BLOCKED
            rollout_result.status_message = _(
                "Blocked by the device-level staged apply path; later jobs were not started."
            )
        else:
            rollout_result.status = Passwall2ProfileRolloutResult.STATUS_ERROR
            rollout_result.status_message = _(
                "Unexpected apply-job status was returned by the device-level staged path."
            )
        rollout_result.status_context = _build_rollout_result_status_context(
            apply_job,
            execute_result=execute_result,
        )
        rollout_result.save()
    return rollout_result


def _finalize_rollout_result_error(rollout_result, *, error):
    with transaction.atomic():
        rollout_result = Passwall2ProfileRolloutResult.objects.select_for_update().get(
            pk=rollout_result.pk
        )
        apply_job = Passwall2ProfileApplyJob.objects.get(pk=rollout_result.apply_job_id)
        if apply_job.status == Passwall2ProfileApplyJob.STATUS_RUNNING:
            apply_job.status = Passwall2ProfileApplyJob.STATUS_BLOCKED
            apply_job.completed_at = timezone.now()
            apply_job.status_message = _(
                "Previous rollout execution ended before this staged apply completed. Resume retries this device first."
            )
            apply_job.status_context = _build_apply_job_status_context(
                apply_job.request.profile,
                request_record=apply_job.request,
            )
            apply_job.save()
            apply_job.refresh_from_db()
        rollout_result.completed_at = timezone.now()
        rollout_result.status = Passwall2ProfileRolloutResult.STATUS_ERROR
        rollout_result.status_message = _(
            "Rollout recorded an apply-job execution error before later device jobs were attempted."
        )
        rollout_result.status_context = _build_rollout_result_status_context(
            apply_job,
            error=error,
        )
        rollout_result.save()
    return rollout_result


def _finalize_halted_rollout_job(rollout_job):
    with transaction.atomic():
        rollout_job = Passwall2ProfileRolloutJob.objects.select_for_update().get(
            pk=rollout_job.pk
        )
        rollout_job.status = Passwall2ProfileRolloutJob.STATUS_HALTED
        rollout_job.completed_at = timezone.now()
        rollout_job.status_message = _(
            "Rollout halted before starting the next pending staged apply job."
        )
        rollout_job.status_context = _build_rollout_job_status_context(rollout_job)
        rollout_job.save()
    return {
        "rollout_job": rollout_job,
        "results": list(rollout_job.results.order_by("position", "pk")),
    }


def _finalize_rollout_job_failure(
    rollout_job,
    *,
    status,
    status_message,
    rollout_result,
):
    with transaction.atomic():
        rollout_job = Passwall2ProfileRolloutJob.objects.select_for_update().get(
            pk=rollout_job.pk
        )
        rollout_job.status = status
        rollout_job.halt_requested = False
        rollout_job.completed_at = timezone.now()
        rollout_job.status_message = status_message
        rollout_job.status_context = _build_rollout_job_status_context(
            rollout_job,
            rollout_result=rollout_result,
        )
        rollout_job.save()
    return rollout_job


def _finalize_completed_rollout_job(rollout_job):
    with transaction.atomic():
        rollout_job = Passwall2ProfileRolloutJob.objects.select_for_update().get(
            pk=rollout_job.pk
        )
        rollout_job.status = Passwall2ProfileRolloutJob.STATUS_COMPLETED
        rollout_job.halt_requested = False
        rollout_job.completed_at = timezone.now()
        rollout_job.status_message = _(
            "All explicit staged apply jobs completed through the existing device-level apply path."
        )
        rollout_job.status_context = _build_rollout_job_status_context(rollout_job)
        rollout_job.save()
    return {
        "rollout_job": rollout_job,
        "results": list(rollout_job.results.order_by("position", "pk")),
    }


def _profile_matches_request_snapshot(request_record, *, current_profile_state):
    return make_json_safe(
        request_record.profile_state_snapshot or {}
    ) == make_json_safe(current_profile_state or {})


def _build_profile_rendered_config_sha256(profile):
    return hashlib.sha256(profile.rendered_config.encode("utf-8")).hexdigest()


def _lock_profile_publish_inputs(profile):
    list(profile.import_snapshots.select_for_update().values_list("pk", flat=True))
    list(profile.nodes.select_for_update().values_list("pk", flat=True))
    list(profile.subscriptions.select_for_update().values_list("pk", flat=True))
    list(profile.socks_services.select_for_update().values_list("pk", flat=True))


def _build_request_state_drift_gate_outcome():
    blocked_error = build_safety_notice(
        level=NOTICE_LEVEL_BLOCKED,
        code="request-state-drift",
        message=_(
            "The device profile changed after request acceptance, so staged apply is blocked until a new request is recorded."
        ),
    )
    return make_json_safe(
        {
            "blocked_errors": [blocked_error],
            "codes": [blocked_error["code"]],
            "config_refresh": {},
            "is_blocked": True,
            "lifecycle_gate_outcome": {},
            "operator_actions": [],
            "profile_publication": {"blocked_errors": []},
            "requested_management_mode": MANAGEMENT_MODE_STAGED,
            "transition": {
                "blocked_errors": [blocked_error],
                "operator_actions": [],
            },
        }
    )


def _merge_request_gate_outcome_with_lifecycle(
    gate_outcome_snapshot,
    lifecycle_gate_outcome,
):
    merged_blocked_errors = list(gate_outcome_snapshot.get("blocked_errors", []))
    merged_codes = list(gate_outcome_snapshot.get("codes", []))
    for blocked_error in lifecycle_gate_outcome.get("blocked_errors", []):
        if blocked_error not in merged_blocked_errors:
            merged_blocked_errors.append(blocked_error)
    for code in lifecycle_gate_outcome.get("codes", []):
        if code not in merged_codes:
            merged_codes.append(code)
    return make_json_safe(
        {
            **gate_outcome_snapshot,
            "blocked_errors": merged_blocked_errors,
            "codes": merged_codes,
            "is_blocked": bool(
                gate_outcome_snapshot.get("is_blocked")
                or lifecycle_gate_outcome.get("is_blocked")
            ),
            "config_refresh": lifecycle_gate_outcome.get("config_refresh", {}),
            "lifecycle_gate_outcome": lifecycle_gate_outcome,
        }
    )


def _enforce_live_request_confirmation(
    gate_outcome_snapshot,
    *,
    confirm_live_takeover,
):
    if gate_outcome_snapshot.get("requested_management_mode") != MANAGEMENT_MODE_LIVE:
        return gate_outcome_snapshot
    operator_actions = list(gate_outcome_snapshot.get("operator_actions", []))
    transition = dict(gate_outcome_snapshot.get("transition", {}))
    transition_operator_actions = list(transition.get("operator_actions", []))
    has_confirmation_action = any(
        action.get("code") == "confirm-live-takeover"
        for action in transition_operator_actions
    )
    if not has_confirmation_action:
        return gate_outcome_snapshot
    if confirm_live_takeover:
        operator_actions = [
            action
            for action in operator_actions
            if action.get("code") != "confirm-live-takeover"
        ]
        transition["operator_actions"] = [
            action
            for action in transition_operator_actions
            if action.get("code") != "confirm-live-takeover"
        ]
        return make_json_safe(
            {
                **gate_outcome_snapshot,
                "operator_actions": operator_actions,
                "transition": transition,
            }
        )

    blocked_errors = list(gate_outcome_snapshot.get("blocked_errors", []))
    confirmation_error = build_safety_notice(
        level=NOTICE_LEVEL_BLOCKED,
        code="confirm-live-takeover",
        field="confirm_live_takeover",
        message=LIVE_CONFIRMATION_REQUIRED_MESSAGE,
    )
    if not any(
        error.get("code") == confirmation_error["code"] for error in blocked_errors
    ):
        blocked_errors.append(confirmation_error)
    return make_json_safe(
        {
            **gate_outcome_snapshot,
            "blocked_errors": blocked_errors,
            "codes": [error["code"] for error in blocked_errors],
            "is_blocked": True,
            "operator_actions": operator_actions,
            "transition": transition,
        }
    )


def _build_apply_lifecycle_gate_outcome(
    profile,
    *,
    requested_management_mode=MANAGEMENT_MODE_STAGED,
):
    device = _lock_profile_device_for_update(profile)
    config = _get_locked_device_config(device)
    if config is None:
        blocked_error = build_safety_notice(
            level=NOTICE_LEVEL_BLOCKED,
            code="no-config",
            message=_build_apply_lifecycle_block_message("no-config"),
        )
        return make_json_safe(
            {
                "blocked_errors": [blocked_error],
                "codes": [blocked_error["code"]],
                "is_blocked": True,
                "operator_actions": [],
                "profile_publication": {"blocked_errors": []},
                "requested_management_mode": requested_management_mode,
                "transition": {
                    "blocked_errors": [blocked_error],
                    "operator_actions": [],
                },
                "config_refresh": {"allowed": False, "reason": "no-config"},
            }
        )
    if config.backend != OPENWRT_BACKEND:
        blocked_error = build_safety_notice(
            level=NOTICE_LEVEL_BLOCKED,
            code="unsupported-backend",
            message=_build_apply_lifecycle_block_message("unsupported-backend"),
        )
        return make_json_safe(
            {
                "blocked_errors": [blocked_error],
                "codes": [blocked_error["code"]],
                "is_blocked": True,
                "operator_actions": [],
                "profile_publication": {"blocked_errors": []},
                "requested_management_mode": requested_management_mode,
                "transition": {
                    "blocked_errors": [blocked_error],
                    "operator_actions": [],
                },
                "config_refresh": {"allowed": False, "reason": "unsupported-backend"},
            }
        )
    decision = evaluate_config_refresh(
        has_profile=True,
        profile_is_management_enabled=profile.is_management_enabled,
        device_is_deactivated=(
            hasattr(device, "is_deactivated") and device.is_deactivated()
        ),
        config_is_deactivating=(
            is_config_deactivating_or_deactivated(config)
            if config is not None
            else False
        ),
        has_deactivation_lock=(
            has_passwall2_deactivation_lock(config) if config is not None else False
        ),
        require_managed_profile=False,
    )
    if decision["allowed"]:
        return make_json_safe(
            {
                "blocked_errors": [],
                "codes": [],
                "is_blocked": False,
                "operator_actions": [],
                "profile_publication": {"blocked_errors": []},
                "requested_management_mode": requested_management_mode,
                "transition": {"blocked_errors": [], "operator_actions": []},
                "config_refresh": decision,
            }
        )

    blocked_error = build_safety_notice(
        level=NOTICE_LEVEL_BLOCKED,
        code=decision["reason"],
        message=_build_apply_lifecycle_block_message(decision["reason"]),
    )
    return make_json_safe(
        {
            "blocked_errors": [blocked_error],
            "codes": [blocked_error["code"]],
            "is_blocked": True,
            "operator_actions": [],
            "profile_publication": {"blocked_errors": []},
            "requested_management_mode": requested_management_mode,
            "transition": {
                "blocked_errors": [blocked_error],
                "operator_actions": [],
            },
            "config_refresh": decision,
        }
    )


def _build_apply_lifecycle_block_message(reason):
    messages_by_reason = {
        "device-deactivated": _(
            "The device is deactivated, so the current Passwall2 publication workflow cannot trigger publication side effects."
        ),
        "config-deactivating": _(
            "The device configuration is deactivating, so the current Passwall2 publication workflow cannot trigger publication side effects."
        ),
        "deactivation-lock": _(
            "The device configuration is locked for Passwall2 deactivation, so the current Passwall2 publication workflow cannot trigger publication side effects."
        ),
        "no-config": _(
            "The device has no OpenWISP config row yet, so the current Passwall2 publication workflow cannot use the existing publication path."
        ),
        "unsupported-backend": _(
            "The device config backend is not OpenWrt, so the current Passwall2 publication workflow cannot use the existing Passwall2 publication path."
        ),
        "no-profile": _(
            "A managed Passwall2 profile is required before this Passwall2 publication workflow can proceed."
        ),
        "management-disabled": _(
            "The Passwall2 profile is not management-enabled for config refresh in the current publication workflow."
        ),
    }
    return messages_by_reason.get(
        reason,
        _(
            "Current lifecycle safety rules block staged apply from triggering publication side effects."
        ),
    )


def _lock_profile_device_for_update(profile):
    return type(profile.device).objects.select_for_update().get(pk=profile.device_id)


def _get_locked_device_config(device):
    try:
        config = device.config
    except ObjectDoesNotExist:
        return None
    return type(config).objects.select_for_update().get(pk=config.pk)


def _build_apply_job_status_context(
    profile,
    *,
    request_record,
    gate_outcome_snapshot=None,
    lifecycle_gate_outcome=None,
    validation_error=None,
):
    context = {
        "request_id": request_record.pk,
        "request_status": request_record.status,
        "request_type": request_record.request_type,
        "current_profile_state": _build_profile_request_state_snapshot(profile),
        "current_gate_outcome": gate_outcome_snapshot
        or _build_profile_request_gate_outcome_snapshot(
            profile=profile,
            request_type=request_record.request_type,
        ),
    }
    if lifecycle_gate_outcome is not None:
        context["lifecycle_gate_outcome"] = lifecycle_gate_outcome
    if validation_error is not None:
        context["validation_error"] = make_json_safe(
            getattr(validation_error, "message_dict", None)
            or getattr(validation_error, "messages", None)
            or str(validation_error)
        )
    return make_json_safe(context)


def _build_recovery_known_good_source_reference(*, latest_snapshot, request_record):
    if latest_snapshot is not None:
        return f"import_snapshot:{latest_snapshot.pk}"
    if request_record is not None:
        return f"request:{request_record.pk}"
    return ""


def _build_recovery_source_summary(*, latest_snapshot, request_record):
    summary_parts = []
    if request_record is not None:
        summary_parts.append(
            _(
                "Accepted staged request %(request_id)s captured the pre-apply profile state."
            )
            % {"request_id": request_record.pk}
        )
    if latest_snapshot is not None:
        sensitivity_note = _("restricted raw history exists")
        if not latest_snapshot.contains_sensitive_values:
            sensitivity_note = _("restricted review snapshot exists")
        summary_parts.append(
            _(
                "Latest import snapshot %(snapshot_id)s is referenced for operator recovery review only; %(sensitivity_note)s and raw imported content is not duplicated here."
            )
            % {
                "snapshot_id": latest_snapshot.pk,
                "sensitivity_note": sensitivity_note,
            }
        )
    if not summary_parts:
        summary_parts.append(
            _(
                "Recovery provenance stores only pre-apply metadata and rendered-config hash; no raw secret-bearing history is duplicated."
            )
        )
    return " ".join(summary_parts)


def _finalize_blocked_apply_job(
    apply_job,
    *,
    profile,
    gate_outcome_snapshot,
    lifecycle_gate_outcome=None,
    validation_error=None,
):
    apply_job.status = Passwall2ProfileApplyJob.STATUS_BLOCKED
    apply_job.completed_at = timezone.now()
    apply_job.status_message = _(
        "Current device state blocks staged apply, so no publish side effects were triggered."
    )
    apply_job.status_context = _build_apply_job_status_context(
        profile,
        request_record=apply_job.request,
        gate_outcome_snapshot=gate_outcome_snapshot,
        lifecycle_gate_outcome=lifecycle_gate_outcome,
        validation_error=validation_error,
    )
    apply_job.save()
    return {
        "apply_job": apply_job,
        "request": apply_job.request,
        "profile": profile,
    }


def _build_baseline_payload(baseline_revision):
    return {
        "auto_detection_time": baseline_revision.auto_detection_time,
        "show_node_info": baseline_revision.show_node_info,
        "packet_steering": baseline_revision.packet_steering,
        "accept_icmp": baseline_revision.accept_icmp,
    }


def _build_materialized_baseline_result(*, baseline_revision, profile):
    return {
        "profile": profile,
        "baseline_revision": baseline_revision,
        "status": "materialized",
        "materialized_fields": list(BASELINE_MATERIALIZED_FIELDS),
        "management_mode": profile.management_mode,
        "blocked_reasons": [],
        "codes": [],
    }


def _build_blocked_baseline_result(
    *,
    baseline_revision,
    profile,
    blocked_reasons,
    codes,
    failure_source,
):
    return {
        "profile": profile,
        "baseline_revision": baseline_revision,
        "status": "blocked",
        "materialized_fields": [],
        "management_mode": profile.management_mode,
        "blocked_reasons": blocked_reasons,
        "codes": codes,
        "failure_source": failure_source,
    }


def _evaluate_baseline_materialization_attempt(*, baseline_revision, profile):
    scope_decision = evaluate_baseline_target_scope(
        baseline_revision=baseline_revision,
        profile=profile,
    )
    if not scope_decision["is_allowed"]:
        return _build_blocked_baseline_result(
            baseline_revision=baseline_revision,
            profile=profile,
            blocked_reasons=list(scope_decision["blocked_reasons"]),
            codes=list(scope_decision["codes"]),
            failure_source="scope",
        )

    eligibility = profile.shared_baseline_eligibility
    if not eligibility["is_eligible"]:
        return _build_blocked_baseline_result(
            baseline_revision=baseline_revision,
            profile=profile,
            blocked_reasons=list(eligibility["blocked_reasons"]),
            codes=list(eligibility["codes"]),
            failure_source="eligibility",
        )

    return {
        "profile": profile,
        "baseline_revision": baseline_revision,
        "status": "materialized",
        "materialized_fields": list(BASELINE_MATERIALIZED_FIELDS),
        "management_mode": profile.management_mode,
        "blocked_reasons": [],
        "codes": [],
        "failure_source": "",
    }


def _raise_single_profile_materialization_error(result):
    if result["failure_source"] == "scope":
        raise ValidationError(
            {
                "__all__": [
                    _(
                        "This device profile is outside the baseline revision scope for draft materialization."
                    )
                ]
            }
        )
    raise ValidationError(
        {
            "__all__": [
                _(
                    "This device profile is not eligible for shared-baseline draft materialization."
                )
            ]
        }
    )


def _extract_profile_updates(
    global_section, forwarding_section, global_other_section=None
):
    managed_field_names = {
        field_name for field_name, _ in PROFILE_GLOBAL_FIELDS.values()
    }
    managed_field_names.update(
        field_name for field_name, _ in SUPPORTED_GLOBAL_FORWARDING_FIELDS.values()
    )
    managed_field_names.update(
        field_name for field_name, _ in SUPPORTED_GLOBAL_OTHER_FIELDS.values()
    )
    updates = {
        field_name: _get_profile_field_default(field_name)
        for field_name in managed_field_names
    }
    selected_main_node = ""
    if global_section is not None:
        options = _section_entries_to_mapping(global_section["entries"])
        for option_name, (field_name, caster) in PROFILE_GLOBAL_FIELDS.items():
            if option_name in options:
                updates[field_name] = _cast_import_value(options[option_name], caster)
        selected_main_node = options.get("node", "")
    if forwarding_section is not None:
        options = _section_entries_to_mapping(forwarding_section["entries"])
        for option_name, (
            field_name,
            caster,
        ) in SUPPORTED_GLOBAL_FORWARDING_FIELDS.items():
            if option_name in options:
                updates[field_name] = _cast_import_value(options[option_name], caster)
    if global_other_section is not None:
        options = _section_entries_to_mapping(global_other_section["entries"])
        for option_name, (field_name, caster) in SUPPORTED_GLOBAL_OTHER_FIELDS.items():
            if option_name in options:
                updates[field_name] = _cast_import_value(options[option_name], caster)
    return updates, selected_main_node


def _get_profile_field_default(field_name):
    field = Passwall2Profile._meta.get_field(field_name)
    return field.get_default()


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
        "port": _cast_import_value(values.get("port", 0), "int"),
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
    selected_global_section=None,
    selected_forwarding_section=None,
    selected_global_other_section=None,
):
    preserved_ids = {id(section) for section in (preserved_managed_sections or [])}
    selected_global_id = id(selected_global_section)
    selected_forwarding_id = id(selected_forwarding_section)
    selected_global_other_id = id(selected_global_other_section)
    raw_sections = []
    for section in sections:
        if section["type"] == "global":
            if id(section) == selected_global_id:
                filtered_section = _filter_supported_section_entries(
                    section,
                    PROFILE_GLOBAL_FILTER_KEYS,
                )
                if filtered_section is not None:
                    raw_sections.append(filtered_section)
            else:
                raw_sections.append(section)
            continue
        if section["type"] == "global_forwarding":
            if id(section) == selected_forwarding_id:
                filtered_section = _filter_supported_section_entries(
                    section,
                    SUPPORTED_GLOBAL_FORWARDING_FIELDS,
                )
                if filtered_section is not None:
                    raw_sections.append(filtered_section)
            else:
                raw_sections.append(section)
            continue
        if section["type"] == "global_other":
            if id(section) == selected_global_other_id:
                filtered_section = _filter_supported_section_entries(
                    section,
                    SUPPORTED_GLOBAL_OTHER_FIELDS,
                )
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


def _filter_supported_section_entries(section, supported_fields):
    filtered_entries = [
        entry
        for entry in section.get("entries", [])
        if entry.get("key") not in supported_fields
    ]
    if not filtered_entries:
        return None
    return {
        **section,
        "entries": filtered_entries,
        MANAGED_SINGLETON_FALLBACK_MARKER: True,
    }


def _build_suppressed_default_static_sections(sections):
    present_section_types = {
        section.get("type")
        for section in sections
        if isinstance(section, dict) and section.get("type")
    }
    suppressed_sections = []
    for section_type, _options in DEFAULT_STATIC_SECTIONS:
        if section_type == "global_other" or section_type in present_section_types:
            continue
        suppressed_sections.append(
            {
                "type": section_type,
                "name": "",
                "entries": [],
                SUPPRESS_DEFAULT_STATIC_SECTION_MARKER: True,
            }
        )
    return suppressed_sections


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
    existing_objects = list(
        model.objects.select_for_update().filter(profile=profile).order_by("pk")
    )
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
        normalized = str(value).strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off", ""}:
            return False
        raise ValidationError(f'Invalid boolean value "{value}" in imported config.')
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

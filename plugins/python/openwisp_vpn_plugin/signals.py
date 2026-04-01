from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models.signals import post_delete, post_migrate, post_save, pre_save
from django.dispatch import receiver
from openwisp_controller.config.signals import config_deactivating
from swapper import load_model

from .constants import OPENWRT_BACKEND
from .models import (
    Passwall2Node,
    Passwall2Profile,
    Passwall2SocksService,
    Passwall2Subscription,
)
from .safety import (
    evaluate_config_refresh,
    should_clear_deactivation_lock,
    should_lock_passwall2_sync,
)
from .template_sync import (
    ensure_passwall2_template,
    has_passwall2_deactivation_lock,
    is_config_deactivating_or_deactivated,
    set_passwall2_deactivation_lock,
    sync_template_binding_for_all_configs,
    sync_template_binding_for_device,
)

Config = load_model("config", "Config")
Device = load_model("config", "Device")
ConnectionCommand = load_model("connection", "Command")


def _get_device_config(device_id):
    try:
        device = Device.objects.get(pk=device_id)
    except Device.DoesNotExist:
        return None
    try:
        return device.config
    except ObjectDoesNotExist:
        return None


def _get_passwall2_profile(device):
    try:
        return device.passwall2_profile
    except ObjectDoesNotExist:
        return None


def ensure_profiles_for_existing_devices():
    device_ids = Device.objects.filter(passwall2_profile__isnull=True).values_list(
        "pk",
        flat=True,
    )
    created_profiles = 0
    for device_id in device_ids.iterator():
        _, created = Passwall2Profile.objects.get_or_create(device_id=device_id)
        created_profiles += int(created)
    return created_profiles


def _sync_template_binding_for_device_id(device_id):
    try:
        device = Device.objects.get(pk=device_id)
    except Device.DoesNotExist:
        return "no-device"
    return sync_template_binding_for_device(device)


def _mark_device_config_modified(device_id, require_managed_profile=True):
    config = _get_device_config(device_id)
    if config is None or config.backend != OPENWRT_BACKEND:
        return
    device = config.device
    profile = _get_passwall2_profile(device)
    decision = evaluate_config_refresh(
        has_profile=profile is not None,
        profile_is_management_enabled=(
            profile.is_management_enabled if profile is not None else False
        ),
        device_is_deactivated=(
            hasattr(device, "is_deactivated") and device.is_deactivated()
        ),
        config_is_deactivating=is_config_deactivating_or_deactivated(config),
        has_deactivation_lock=has_passwall2_deactivation_lock(config),
        require_managed_profile=require_managed_profile,
    )
    if not decision["allowed"]:
        return
    config.set_status_modified()


def _schedule_config_refresh(device_id, require_managed_profile=True):
    transaction.on_commit(
        lambda: _mark_device_config_modified(
            device_id,
            require_managed_profile=require_managed_profile,
        )
    )


@receiver(post_save, sender=Device)
def ensure_profile_for_device(sender, instance, created, **kwargs):
    if not created:
        return
    Passwall2Profile.objects.get_or_create(device=instance)


@receiver(post_save, sender=Config)
def ensure_template_for_openwrt_config(sender, instance, **kwargs):
    transaction.on_commit(
        lambda: _sync_template_binding_for_device_id(instance.device_id)
    )


@receiver(config_deactivating, sender=Config)
def lock_passwall2_sync_for_deactivating_config(sender, instance, **kwargs):
    if instance.backend != OPENWRT_BACKEND:
        return
    profile = _get_passwall2_profile(instance.device)
    template = ensure_passwall2_template()
    if not should_lock_passwall2_sync(
        profile_is_management_enabled=(
            profile.is_management_enabled if profile is not None else False
        ),
        has_template=instance.templates.filter(pk=template.pk).exists(),
    ):
        return
    set_passwall2_deactivation_lock(instance, locked=True)


@receiver(post_migrate)
def bootstrap_passwall2_template(sender, **kwargs):
    if sender.name != "openwisp_vpn_plugin":
        return
    ensure_profiles_for_existing_devices()
    ensure_passwall2_template()
    sync_template_binding_for_all_configs()


@receiver(pre_save, sender=Passwall2Profile)
def cache_previous_management_mode(sender, instance, **kwargs):
    if not instance.pk:
        instance._previous_management_mode = None
        return
    previous_mode = (
        Passwall2Profile.objects.filter(pk=instance.pk)
        .values_list("management_mode", flat=True)
        .first()
    )
    instance._previous_management_mode = previous_mode


@receiver(post_save, sender=Passwall2Profile)
def refresh_config_after_profile_save(sender, instance, **kwargs):
    config = _get_device_config(instance.device_id)
    if config is not None and should_clear_deactivation_lock(
        previous_management_mode=getattr(instance, "_previous_management_mode", None),
        current_management_mode=instance.management_mode,
    ):
        set_passwall2_deactivation_lock(config, locked=False)
    action = _sync_template_binding_for_device_id(instance.device_id)
    if action in {"attached", "detached"}:
        _schedule_config_refresh(
            instance.device_id,
            require_managed_profile=False,
        )
    elif instance.is_management_enabled:
        _schedule_config_refresh(instance.device_id)


@receiver(post_delete, sender=Passwall2Profile)
def refresh_config_after_profile_delete(sender, instance, **kwargs):
    def on_commit():
        action = _sync_template_binding_for_device_id(instance.device_id)
        if action in {"attached", "detached"}:
            _mark_device_config_modified(
                instance.device_id,
                require_managed_profile=False,
            )

    transaction.on_commit(on_commit)


@receiver(post_save, sender=Passwall2Node)
def refresh_config_after_node_save(sender, instance, **kwargs):
    if instance.profile.is_management_enabled:
        _schedule_config_refresh(instance.profile.device_id)


@receiver(post_delete, sender=Passwall2Node)
def refresh_config_after_node_delete(sender, instance, **kwargs):
    if instance.profile.is_management_enabled:
        _schedule_config_refresh(instance.profile.device_id)


@receiver(post_save, sender=Passwall2Subscription)
def refresh_config_after_subscription_save(sender, instance, **kwargs):
    if instance.profile.is_management_enabled:
        _schedule_config_refresh(instance.profile.device_id)


@receiver(post_delete, sender=Passwall2Subscription)
def refresh_config_after_subscription_delete(sender, instance, **kwargs):
    if instance.profile.is_management_enabled:
        _schedule_config_refresh(instance.profile.device_id)


@receiver(post_save, sender=Passwall2SocksService)
def refresh_config_after_socks_service_save(sender, instance, **kwargs):
    if instance.profile.is_management_enabled:
        _schedule_config_refresh(instance.profile.device_id)


@receiver(post_delete, sender=Passwall2SocksService)
def refresh_config_after_socks_service_delete(sender, instance, **kwargs):
    if instance.profile.is_management_enabled:
        _schedule_config_refresh(instance.profile.device_id)


@receiver(post_save, sender=ConnectionCommand)
def process_router_config_import_command(sender, instance, **kwargs):
    if instance.status == "in-progress":
        return
    try:
        operation = instance.passwall2_router_config_import_operation
    except ObjectDoesNotExist:
        return

    from .services import process_passwall2_router_config_import_operation

    transaction.on_commit(
        lambda: process_passwall2_router_config_import_operation(operation)
    )

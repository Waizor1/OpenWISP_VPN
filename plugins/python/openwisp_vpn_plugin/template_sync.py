from django.core.exceptions import ObjectDoesNotExist
from swapper import load_model

from .constants import (
    MANAGED_TEMPLATE_CONFIG,
    OPENWRT_BACKEND,
    PASSWALL2_DEACTIVATION_LOCK_CONTEXT_KEY,
    PASSWALL2_TEMPLATE_NAME,
)
from .safety import evaluate_template_binding

Config = load_model("config", "Config")
Template = load_model("config", "Template")


def is_config_deactivating_or_deactivated(config):
    # A finished "deactivated" config may be recovered explicitly once the
    # Passwall2 lock is cleared again; only the active deactivation phase
    # should block template re-attachment or config refresh.
    checker = getattr(config, "is_deactivating", None)
    if callable(checker):
        return checker()
    return getattr(config, "status", "") == "deactivating"


def has_passwall2_deactivation_lock(config):
    context = getattr(config, "context", None)
    if not isinstance(context, dict):
        return False
    return bool(context.get(PASSWALL2_DEACTIVATION_LOCK_CONTEXT_KEY))


def set_passwall2_deactivation_lock(config, locked=True):
    context = dict(getattr(config, "context", None) or {})
    if locked:
        if context.get(PASSWALL2_DEACTIVATION_LOCK_CONTEXT_KEY):
            return False
        context[PASSWALL2_DEACTIVATION_LOCK_CONTEXT_KEY] = True
    else:
        if PASSWALL2_DEACTIVATION_LOCK_CONTEXT_KEY not in context:
            return False
        context.pop(PASSWALL2_DEACTIVATION_LOCK_CONTEXT_KEY, None)
    Config.objects.filter(pk=config.pk).update(context=context)
    config.context = context
    return True


def _get_current_config_for_device(device):
    try:
        return Config.objects.select_related("device").get(device_id=device.pk)
    except Config.DoesNotExist:
        return None


def ensure_passwall2_template():
    template, created = Template.objects.get_or_create(
        name=PASSWALL2_TEMPLATE_NAME,
        organization=None,
        backend=OPENWRT_BACKEND,
        defaults={
            "config": MANAGED_TEMPLATE_CONFIG,
            "default": False,
            "required": False,
        },
    )
    updated = created
    if template.config != MANAGED_TEMPLATE_CONFIG:
        template.config = MANAGED_TEMPLATE_CONFIG
        updated = True
    if template.default:
        template.default = False
        updated = True
    if template.required:
        template.required = False
        updated = True
    if updated:
        template.full_clean()
        template.save()
    return template


def attach_template_to_config(config, template=None):
    if config.backend != OPENWRT_BACKEND:
        return None
    template = template or ensure_passwall2_template()
    if not config.templates.filter(pk=template.pk).exists():
        config.templates.add(template)
    return template


def detach_template_from_config(config, template=None):
    if config.backend != OPENWRT_BACKEND:
        return None
    template = template or ensure_passwall2_template()
    if config.templates.filter(pk=template.pk).exists():
        config.templates.remove(template)
    return template


def sync_template_binding_for_device(device, template=None):
    config = _get_current_config_for_device(device)
    if config is None:
        return "no-config"
    device = config.device
    if config.backend != OPENWRT_BACKEND:
        cleaned = False
        template = template or ensure_passwall2_template()
        if config.templates.filter(pk=template.pk).exists():
            config.templates.remove(template)
            cleaned = True
        if has_passwall2_deactivation_lock(config):
            cleaned = set_passwall2_deactivation_lock(config, locked=False) or cleaned
        return "detached" if cleaned else "unsupported-backend"
    template = template or ensure_passwall2_template()
    try:
        profile = device.passwall2_profile
    except ObjectDoesNotExist:
        profile = None
    decision = evaluate_template_binding(
        has_profile=profile is not None,
        profile_is_management_enabled=(
            profile.is_management_enabled if profile is not None else False
        ),
        device_is_deactivated=(
            hasattr(device, "is_deactivated") and device.is_deactivated()
        ),
        config_is_deactivating=is_config_deactivating_or_deactivated(config),
        has_deactivation_lock=has_passwall2_deactivation_lock(config),
        has_template=config.templates.filter(pk=template.pk).exists(),
        config_has_data=bool(config.config),
        config_status=getattr(config, "status", ""),
    )
    if decision["template_action"] == "attached":
        attach_template_to_config(config, template=template)
        return "attached"
    if decision["template_action"] == "detached":
        detach_template_from_config(config, template=template)
    if decision["should_set_config_deactivated"]:
        config.set_status_deactivated()
        return "deactivated"
    return decision["template_action"]


def sync_template_binding_for_all_configs():
    template = ensure_passwall2_template()
    for config in Config.objects.select_related("device"):
        sync_template_binding_for_device(config.device, template=template)
    return template

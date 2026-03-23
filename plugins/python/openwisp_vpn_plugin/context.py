from .constants import PASSWALL2_STAGING_TEMPLATE_PATH
from .models import Passwall2Profile
from .renderers import render_passwall2_profile


def get_passwall2_context(config):
    profile = (
        Passwall2Profile.objects.filter(device=config.device)
        .select_related('main_node', 'device')
        .first()
    )
    if profile is None:
        profile = Passwall2Profile(device=config.device)
    if profile.is_management_enabled:
        rendered_config = render_passwall2_profile(profile)
        target_path = profile.target_path
    else:
        rendered_config = '# Passwall2 draft is not published by OpenWISP.\n'
        target_path = PASSWALL2_STAGING_TEMPLATE_PATH
    return {
        'passwall2_config': rendered_config,
        'passwall2_target_path': target_path,
    }

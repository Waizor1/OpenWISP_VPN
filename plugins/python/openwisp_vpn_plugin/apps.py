from django.apps import AppConfig


class OpenwispVpnPluginConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'openwisp_vpn_plugin'
    verbose_name = 'OpenWISP VPN Plugin'

    def ready(self):
        from openwisp_controller.config.models import Config

        from . import signals  # noqa: F401
        from .context import get_passwall2_context

        Config.register_context_function(get_passwall2_context)

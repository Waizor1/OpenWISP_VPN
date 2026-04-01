from django.core.management.base import BaseCommand
from openwisp_vpn_plugin.monitoring_compat import cleanup_legacy_monitoring_state


class Command(BaseCommand):
    help = (
        "Remove monitoring metrics and charts with unsupported legacy configurations."
    )

    def handle(self, *args, **options):
        result = cleanup_legacy_monitoring_state()
        self.stdout.write(
            self.style.SUCCESS(
                "Removed "
                f"{result['invalid_metric_count']} invalid metric(s) and "
                f"{result['invalid_chart_count']} invalid chart(s)."
            )
        )

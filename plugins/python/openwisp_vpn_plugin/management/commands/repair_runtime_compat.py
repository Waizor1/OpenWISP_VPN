from django.core.management.base import BaseCommand
from openwisp_vpn_plugin.runtime_compat import repair_runtime_compatibility


class Command(BaseCommand):
    help = "Repair legacy runtime incompatibilities in persisted OpenWISP state."

    def handle(self, *args, **options):
        result = repair_runtime_compatibility()
        self.stdout.write(
            self.style.SUCCESS(
                "Runtime compatibility repaired: "
                f"dropped_status_column={result['dropped_status_column']}, "
                f"removed_invalid_metrics={result['invalid_metric_count']}, "
                f"removed_invalid_charts={result['invalid_chart_count']}."
            )
        )

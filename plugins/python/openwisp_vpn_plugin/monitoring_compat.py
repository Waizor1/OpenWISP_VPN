from django.apps import apps
from django.db import transaction
from openwisp_monitoring.monitoring.base.models import (
    get_chart_configuration,
    get_metric_configuration,
)


def cleanup_legacy_monitoring_state():
    Metric = apps.get_model("monitoring", "Metric")
    Chart = apps.get_model("monitoring", "Chart")
    valid_metric_configurations = set(get_metric_configuration().keys())
    valid_chart_configurations = set(get_chart_configuration().keys())
    invalid_metric_queryset = Metric.objects.exclude(
        configuration__in=valid_metric_configurations
    )
    invalid_chart_queryset = Chart.objects.exclude(
        configuration__in=valid_chart_configurations
    )
    invalid_metric_count = invalid_metric_queryset.count()
    invalid_chart_count = invalid_chart_queryset.count()
    if not invalid_metric_count and not invalid_chart_count:
        return {
            "invalid_metric_count": 0,
            "invalid_chart_count": 0,
        }
    with transaction.atomic():
        if invalid_chart_count:
            invalid_chart_queryset.delete()
        if invalid_metric_count:
            invalid_metric_queryset.delete()
    return {
        "invalid_metric_count": invalid_metric_count,
        "invalid_chart_count": invalid_chart_count,
    }

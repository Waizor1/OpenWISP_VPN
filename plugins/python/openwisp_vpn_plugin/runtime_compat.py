from django.apps import apps
from django.db import connection

from .monitoring_compat import cleanup_legacy_monitoring_state


def repair_legacy_radbatch_status_column():
    radius_batch_model = apps.get_model("openwisp_radius", "RadiusBatch")
    table_name = radius_batch_model._meta.db_table
    model_columns = {field.column for field in radius_batch_model._meta.local_fields}
    with connection.cursor() as cursor:
        columns = connection.introspection.get_table_description(cursor, table_name)
    status_column_present = any(column.name == "status" for column in columns)
    if not status_column_present or "status" in model_columns:
        return {"dropped_status_column": False}
    quoted_table_name = connection.ops.quote_name(table_name)
    with connection.cursor() as cursor:
        cursor.execute(f'ALTER TABLE {quoted_table_name} DROP COLUMN "status"')
    return {"dropped_status_column": True}


def repair_runtime_compatibility():
    radbatch_result = repair_legacy_radbatch_status_column()
    monitoring_result = cleanup_legacy_monitoring_state()
    return {
        **radbatch_result,
        **monitoring_result,
    }

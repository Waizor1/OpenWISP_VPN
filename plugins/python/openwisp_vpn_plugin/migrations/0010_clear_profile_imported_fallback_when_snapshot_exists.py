from django.db import migrations


def clear_profile_imported_fallback_when_snapshot_exists(apps, schema_editor):
    Profile = apps.get_model("openwisp_vpn_plugin", "Passwall2Profile")
    Snapshot = apps.get_model("openwisp_vpn_plugin", "Passwall2ImportSnapshot")
    profile_ids_with_snapshots = Snapshot.objects.values_list("profile_id", flat=True)
    Profile.objects.filter(
        pk__in=profile_ids_with_snapshots,
    ).exclude(
        last_imported_uci=""
    ).update(last_imported_uci="")


class Migration(migrations.Migration):
    dependencies = [
        (
            "openwisp_vpn_plugin",
            "0009_passwall2importsnapshot_conflict_acknowledgement",
        ),
    ]

    operations = [
        migrations.RunPython(
            clear_profile_imported_fallback_when_snapshot_exists,
            migrations.RunPython.noop,
        ),
    ]

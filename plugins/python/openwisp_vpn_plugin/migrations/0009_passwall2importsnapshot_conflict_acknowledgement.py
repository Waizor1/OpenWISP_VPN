from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def set_initial_conflict_resolution_state(apps, schema_editor):
    Snapshot = apps.get_model("openwisp_vpn_plugin", "Passwall2ImportSnapshot")
    Snapshot.objects.filter(has_unresolved_conflicts=True).update(
        conflict_resolution_state="unacknowledged"
    )


class Migration(migrations.Migration):
    dependencies = [
        ("openwisp_vpn_plugin", "0008_passwall2importsnapshot_unresolved_conflicts"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="passwall2importsnapshot",
            name="conflict_acknowledged_at",
            field=models.DateTimeField(
                blank=True,
                help_text="When the latest stored unresolved import conflicts were acknowledged.",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="passwall2importsnapshot",
            name="conflict_acknowledged_by",
            field=models.ForeignKey(
                blank=True,
                help_text="Admin user who acknowledged the latest stored unresolved import conflicts.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="passwall2importsnapshot",
            name="conflict_acknowledgement_reason",
            field=models.TextField(
                blank=True,
                help_text="Required admin reason describing why the latest unresolved import conflicts were accepted for the current narrow workflow.",
            ),
        ),
        migrations.AddField(
            model_name="passwall2importsnapshot",
            name="conflict_resolution_state",
            field=models.CharField(
                choices=[
                    ("clean", "No unresolved conflicts"),
                    ("unacknowledged", "Unacknowledged conflicts"),
                    ("acknowledged", "Acknowledged conflicts"),
                ],
                default="clean",
                help_text="Explicit latest-snapshot conflict state used by admin review and staged/live gating.",
                max_length=32,
            ),
        ),
        migrations.RunPython(
            set_initial_conflict_resolution_state,
            migrations.RunPython.noop,
        ),
    ]

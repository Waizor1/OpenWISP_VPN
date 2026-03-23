# Generated manually for Passwall2 unresolved import conflict state.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("openwisp_vpn_plugin", "0007_passwall2importsnapshot"),
    ]

    operations = [
        migrations.AddField(
            model_name="passwall2importsnapshot",
            name="has_unresolved_conflicts",
            field=models.BooleanField(
                default=False,
                help_text="Indicates whether the latest stored import still has unresolved conflicts that block staged/live management.",
            ),
        ),
        migrations.AddField(
            model_name="passwall2importsnapshot",
            name="unresolved_conflicts",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text="Machine-readable unresolved import conflicts captured for review-safe admin visibility and staged/live safety gating.",
            ),
        ),
    ]

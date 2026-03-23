# Generated manually for Passwall2 import snapshot history.

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("openwisp_vpn_plugin", "0006_passwall2socksservice"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Passwall2ImportSnapshot",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "source",
                    models.CharField(
                        default="manual_admin_import",
                        help_text="How this imported router snapshot was captured.",
                        max_length=32,
                    ),
                ),
                (
                    "raw_uci",
                    models.TextField(
                        help_text="Sensitive imported router state retained as append-only history. Do not expose this outside the protected admin workflow."
                    ),
                ),
                (
                    "redacted_uci",
                    models.TextField(
                        blank=True,
                        help_text="Redacted imported UCI used for review-safe diffs and previews.",
                    ),
                ),
                (
                    "contains_sensitive_values",
                    models.BooleanField(
                        default=False,
                        help_text="Indicates whether redaction detected sensitive imported values.",
                    ),
                ),
                (
                    "secret_markers",
                    models.JSONField(
                        blank=True,
                        default=list,
                        help_text="Detected secret classes from the imported UCI.",
                    ),
                ),
                (
                    "reconcile_summary",
                    models.JSONField(
                        blank=True,
                        default=dict,
                        help_text="Reviewable summary of reconcile actions taken during import.",
                    ),
                ),
                (
                    "notices",
                    models.JSONField(
                        blank=True,
                        default=list,
                        help_text="Structured safety notices raised during import and reconcile.",
                    ),
                ),
                ("created", models.DateTimeField(auto_now_add=True)),
                (
                    "imported_by",
                    models.ForeignKey(
                        blank=True,
                        help_text="User who triggered the import, when available.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "profile",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="import_snapshots",
                        to="openwisp_vpn_plugin.passwall2profile",
                    ),
                ),
            ],
            options={
                "verbose_name": "Passwall2 import snapshot",
                "verbose_name_plural": "Passwall2 import snapshots",
                "ordering": ("-created", "-pk"),
            },
        ),
    ]

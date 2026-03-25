from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("openwisp_vpn_plugin", "0016_passwall2baselinerevision_scope"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Passwall2BaselineMaterializationAudit",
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
                ("created", models.DateTimeField(auto_now_add=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("blocked", "Blocked"),
                            ("materialized", "Materialized"),
                        ],
                        max_length=16,
                    ),
                ),
                (
                    "baseline_payload",
                    models.JSONField(
                        blank=True,
                        default=dict,
                        help_text="Snapshot of the narrow four-field baseline payload used for this attempt.",
                    ),
                ),
                (
                    "materialized_fields",
                    models.JSONField(
                        blank=True,
                        default=list,
                        help_text="Baseline fields written into the device draft during this attempt.",
                    ),
                ),
                (
                    "blocked_codes",
                    models.JSONField(
                        blank=True,
                        default=list,
                        help_text="Machine-readable block codes recorded for blocked attempts.",
                    ),
                ),
                (
                    "management_mode_before",
                    models.CharField(
                        choices=[
                            ("disabled", "Draft only, do not publish to the router"),
                            ("staged", "Publish to a safe staging file on the router"),
                            ("live", "Replace /etc/config/passwall2 on the router"),
                        ],
                        help_text="Profile management mode before the baseline draft attempt.",
                        max_length=16,
                    ),
                ),
                (
                    "management_mode_after",
                    models.CharField(
                        choices=[
                            ("disabled", "Draft only, do not publish to the router"),
                            ("staged", "Publish to a safe staging file on the router"),
                            ("live", "Replace /etc/config/passwall2 on the router"),
                        ],
                        help_text="Profile management mode after the baseline draft attempt.",
                        max_length=16,
                    ),
                ),
                (
                    "attempted_by",
                    models.ForeignKey(
                        blank=True,
                        help_text="User who triggered the baseline draft attempt, when available.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "baseline_revision",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="materialization_audits",
                        to="openwisp_vpn_plugin.passwall2baselinerevision",
                    ),
                ),
                (
                    "profile",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="baseline_materialization_audits",
                        to="openwisp_vpn_plugin.passwall2profile",
                    ),
                ),
            ],
            options={
                "verbose_name": "Passwall2 baseline materialization audit",
                "verbose_name_plural": "Passwall2 baseline materialization audits",
                "ordering": ("-created", "-pk"),
            },
        ),
    ]

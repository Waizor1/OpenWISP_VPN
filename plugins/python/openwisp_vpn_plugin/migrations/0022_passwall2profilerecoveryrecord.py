import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("openwisp_vpn_plugin", "0021_passwall2profilerolloutjob_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Passwall2ProfileRecoveryRecord",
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
                    "management_mode_before",
                    models.CharField(
                        choices=[
                            ("disabled", "Disabled (draft only)"),
                            ("staged", "Staged"),
                            ("live", "Live"),
                        ],
                        help_text="Profile management mode before staged apply succeeded.",
                        max_length=16,
                    ),
                ),
                (
                    "target_path_before",
                    models.CharField(
                        blank=True,
                        help_text="Rendered target path implied by the pre-apply management mode.",
                        max_length=255,
                    ),
                ),
                (
                    "rendered_config_hash_before",
                    models.CharField(
                        blank=True,
                        help_text="SHA-256 of the rendered config captured before staged apply, without storing raw rendered history.",
                        max_length=64,
                    ),
                ),
                (
                    "known_good_source_reference",
                    models.CharField(
                        blank=True,
                        help_text="Optional reference to a known-good recovery source without exposing raw secret-bearing content.",
                        max_length=255,
                    ),
                ),
                (
                    "recovery_source_summary",
                    models.TextField(
                        blank=True,
                        help_text="Minimal operator-facing recovery provenance summary without raw imported secrets.",
                    ),
                ),
                (
                    "actor",
                    models.ForeignKey(
                        blank=True,
                        help_text="User who triggered the successful staged apply, when available.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "apply_job",
                    models.OneToOneField(
                        blank=True,
                        help_text="Per-device staged apply job linked to this append-only recovery provenance record.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="recovery_record",
                        to="openwisp_vpn_plugin.passwall2profileapplyjob",
                    ),
                ),
                (
                    "latest_import_snapshot",
                    models.ForeignKey(
                        blank=True,
                        help_text="Latest import snapshot available at apply time, when restricted history exists.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="recovery_records",
                        to="openwisp_vpn_plugin.passwall2importsnapshot",
                    ),
                ),
                (
                    "profile",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="recovery_records",
                        to="openwisp_vpn_plugin.passwall2profile",
                    ),
                ),
                (
                    "request",
                    models.OneToOneField(
                        blank=True,
                        help_text="Accepted staged request linked to this append-only recovery provenance record.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="recovery_record",
                        to="openwisp_vpn_plugin.passwall2profilerequest",
                    ),
                ),
            ],
            options={
                "verbose_name": "Passwall2 profile recovery record",
                "verbose_name_plural": "Passwall2 profile recovery records",
                "ordering": ("-created", "-pk"),
            },
        ),
    ]
